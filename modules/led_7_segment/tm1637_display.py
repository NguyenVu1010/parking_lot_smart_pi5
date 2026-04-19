"""TM1637 4-digit 7-segment LED driver (robust, thread-safe).

Design principles:
    - Public methods NEVER raise - tra bool (True=ok) va log.
    - Thread-safe: RLock voi bounded timeout (khong deadlock).
    - Idempotent cleanup: an toan goi tu __del__/signal/finally/double.
    - Context manager: `with TM1637Display(...) as d: ...`.
    - Input coercion: None, NaN, Inf, float, str, bool xu ly gracefully.
    - Graceful degradation: stub mode khi gpiozero/pin factory unavailable.
    - Auto-degrade sau N lan GPIO failure lien tiep.
    - Retry transient write failures.

Giao thuc TM1637 (2-wire, KHONG chuan I2C):
    START -> 1 byte command -> (skip ACK) -> ...data bytes... -> STOP
    Commands:
        0x40 = write data, auto-increment address
        0xC0 | addr = set starting address (addr = 0..5)
        0x88 | brightness = display ON, brightness 0..7
        0x80 = display OFF
    Bit order: LSB first.
"""

import logging
import math
import threading
import time
from contextlib import contextmanager
from typing import Iterable, Optional

from modules.led_7_segment.base import BaseLEDDisplay

logger = logging.getLogger(__name__)

try:
    from gpiozero import DigitalOutputDevice
    try:
        from gpiozero.exc import GPIOPinInUse
    except ImportError:
        GPIOPinInUse = Exception
    try:
        from gpiozero.exc import GPIODeviceClosed
    except ImportError:
        GPIODeviceClosed = Exception
    _GPIOZERO_AVAILABLE = True
except ImportError:
    DigitalOutputDevice = None
    GPIOPinInUse = Exception
    GPIODeviceClosed = Exception
    _GPIOZERO_AVAILABLE = False
    logger.warning(
        "gpiozero is not available. "
        "TM1637 will run in stub mode (methods become no-ops)."
    )


# ---------- Segment encodings ----------
# Bit map: a=0x01, b=0x02, c=0x04, d=0x08, e=0x10, f=0x20, g=0x40, dp=0x80

SEGMENTS_DIGIT = {
    0: 0x3F, 1: 0x06, 2: 0x5B, 3: 0x4F, 4: 0x66,
    5: 0x6D, 6: 0x7D, 7: 0x07, 8: 0x7F, 9: 0x6F,
}

SEGMENTS_LETTER = {
    'A': 0x77, 'b': 0x7C, 'C': 0x39, 'c': 0x58, 'd': 0x5E,
    'E': 0x79, 'F': 0x71, 'G': 0x3D, 'H': 0x76, 'h': 0x74,
    'I': 0x06, 'J': 0x1E, 'L': 0x38, 'n': 0x54, 'O': 0x3F,
    'o': 0x5C, 'P': 0x73, 'q': 0x67, 'r': 0x50, 'S': 0x6D,
    't': 0x78, 'U': 0x3E, 'u': 0x1C, 'y': 0x6E, 'Z': 0x5B,
}

SEGMENTS_SYMBOL = {
    ' ': 0x00, '-': 0x40, '_': 0x08, '=': 0x48,
    '.': 0x80, '[': 0x39, ']': 0x0F, '?': 0x53,
}

BLANK = 0x00
DASH = 0x40
ERR_PATTERN = [0x79, 0x50, 0x50, 0x00]  # "Err "

# ---------- Commands ----------
CMD_DATA_AUTO = 0x40
CMD_DATA_FIXED = 0x44
CMD_ADDR_BASE = 0xC0
CMD_DISPLAY_ON = 0x88
CMD_DISPLAY_OFF = 0x80

# ---------- Tunables ----------
DEFAULT_BIT_DELAY_US = 5.0
LOCK_TIMEOUT_S = 1.0
MAX_DIGITS = 8
MAX_PIN = 255
MIN_BRIGHTNESS = 0
MAX_BRIGHTNESS = 7
DEFAULT_MAX_CONSECUTIVE_FAILURES = 10


# ---------- Helpers ----------

def _coerce_int(value) -> Optional[int]:
    """Convert value to int safely. Returns None on failure or NaN/Inf."""
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return int(value)
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return None


def _segment_for_char(ch: str) -> int:
    """Return segment byte for 1 character. Unknown char -> BLANK."""
    if not ch:
        return BLANK
    if len(ch) > 1:
        ch = ch[0]
    if ch.isdigit():
        return SEGMENTS_DIGIT[int(ch)]
    if ch in SEGMENTS_SYMBOL:
        return SEGMENTS_SYMBOL[ch]
    if ch in SEGMENTS_LETTER:
        return SEGMENTS_LETTER[ch]
    if ch.lower() in SEGMENTS_LETTER:
        return SEGMENTS_LETTER[ch.lower()]
    if ch.upper() in SEGMENTS_LETTER:
        return SEGMENTS_LETTER[ch.upper()]
    return BLANK


def _encode_number(n: Optional[int], width: int,
                   leading_zeros: bool = False) -> list[int]:
    """Right-align integer into segment bytes. Overflow/None -> all dashes."""
    if width <= 0:
        return []
    if n is None:
        return [DASH] * width

    neg = n < 0
    s = str(abs(int(n)))
    total_len = len(s) + (1 if neg else 0)
    if total_len > width:
        return [DASH] * width

    if neg:
        if leading_zeros:
            text = "-" + s.rjust(width - 1, "0")
        else:
            text = ("-" + s).rjust(width, " ")
    else:
        text = s.rjust(width, "0" if leading_zeros else " ")
    return [_segment_for_char(ch) for ch in text]


# ---------- Single-module driver ----------

class TM1637Display(BaseLEDDisplay):
    """Driver cho MOT module TM1637 (thuong 4 digit).

    Public methods return bool (True=success). KHONG raise tu method public.
    Safe to call after cleanup() - subsequent calls become no-ops.

    Attributes:
        clk_pin: GPIO pin noi CLK.
        dio_pin: GPIO pin noi DIO.
        brightness: Do sang hien tai (0..7).
        num_digits: So digit vat ly (1..8).
    """

    def __init__(self, clk_pin: int, dio_pin: int,
                 brightness: int = 3, num_digits: int = 4,
                 bit_delay_us: float = DEFAULT_BIT_DELAY_US,
                 retry_count: int = 2,
                 max_consecutive_failures: int = DEFAULT_MAX_CONSECUTIVE_FAILURES
                 ) -> None:
        self._validate_init(clk_pin, dio_pin, num_digits, bit_delay_us,
                            retry_count, max_consecutive_failures)

        self.clk_pin = int(clk_pin)
        self.dio_pin = int(dio_pin)
        self.num_digits = int(num_digits)
        self.brightness = self._clamp_brightness(brightness)
        self.bit_delay = max(1e-6, float(bit_delay_us) * 1e-6)
        self.retry_count = max(0, int(retry_count))
        self._max_fail = max(1, int(max_consecutive_failures))

        self._clk = None
        self._dio = None
        self._lock = threading.RLock()
        self._closed = False
        self._available = False
        self._fail_count = 0

        self._try_init_gpio()

    # ----- Validation -----

    @staticmethod
    def _validate_init(clk_pin, dio_pin, num_digits, bit_delay_us,
                       retry_count, max_consecutive_failures):
        for name, pin in (("clk_pin", clk_pin), ("dio_pin", dio_pin)):
            if not isinstance(pin, int) or isinstance(pin, bool):
                raise TypeError(f"{name} must be int, got {type(pin).__name__}")
            if pin < 0 or pin > MAX_PIN:
                raise ValueError(f"{name}={pin} out of range [0, {MAX_PIN}]")
        if clk_pin == dio_pin:
            raise ValueError(f"clk_pin and dio_pin must differ (both={clk_pin})")
        if not isinstance(num_digits, int) or num_digits < 1 or num_digits > MAX_DIGITS:
            raise ValueError(
                f"num_digits must be int in [1, {MAX_DIGITS}], got {num_digits!r}")
        try:
            if float(bit_delay_us) <= 0:
                raise ValueError(f"bit_delay_us must be > 0, got {bit_delay_us}")
        except (TypeError, ValueError):
            raise ValueError(f"bit_delay_us must be a positive number, got {bit_delay_us!r}")
        if not isinstance(retry_count, int) or retry_count < 0:
            raise ValueError(f"retry_count must be non-negative int, got {retry_count!r}")
        if not isinstance(max_consecutive_failures, int) or max_consecutive_failures < 1:
            raise ValueError(
                f"max_consecutive_failures must be positive int, got {max_consecutive_failures!r}")

    @staticmethod
    def _clamp_brightness(b) -> int:
        b_int = _coerce_int(b)
        if b_int is None:
            logger.warning("TM1637 brightness %r not numeric - using default 3", b)
            return 3
        return max(MIN_BRIGHTNESS, min(MAX_BRIGHTNESS, b_int))

    # ----- GPIO setup / teardown -----

    def _try_init_gpio(self) -> None:
        if not _GPIOZERO_AVAILABLE:
            logger.warning(
                "TM1637(CLK=%d, DIO=%d) stub mode: gpiozero not importable.",
                self.clk_pin, self.dio_pin)
            return

        try:
            self._clk = DigitalOutputDevice(self.clk_pin, initial_value=True)
        except GPIOPinInUse as e:
            logger.error("TM1637 CLK pin %d already in use: %s", self.clk_pin, e)
            return
        except Exception as e:
            logger.error("TM1637 CLK pin %d init failed: %s", self.clk_pin, e)
            return

        try:
            self._dio = DigitalOutputDevice(self.dio_pin, initial_value=True)
        except GPIOPinInUse as e:
            logger.error("TM1637 DIO pin %d already in use: %s", self.dio_pin, e)
            self._safe_close_devices()
            return
        except Exception as e:
            logger.error("TM1637 DIO pin %d init failed: %s", self.dio_pin, e)
            self._safe_close_devices()
            return

        self._available = True

        try:
            self._apply_brightness_raw()
            self._write_all_raw([BLANK] * self.num_digits)
            logger.info(
                "TM1637 initialized: CLK=%d, DIO=%d, digits=%d, brightness=%d, "
                "bit_delay=%.1fus, retry=%d",
                self.clk_pin, self.dio_pin, self.num_digits, self.brightness,
                self.bit_delay * 1e6, self.retry_count)
        except Exception as e:
            logger.warning("TM1637 initial setup failed (will retry on next write): %s", e)

    def _safe_close_devices(self) -> None:
        for attr in ("_clk", "_dio"):
            dev = getattr(self, attr, None)
            if dev is None:
                continue
            try:
                dev.close()
            except Exception as e:
                logger.debug("TM1637 close %s: %s", attr, e)
            setattr(self, attr, None)

    # ----- Low-level protocol (caller holds lock, device available) -----

    def _sleep(self) -> None:
        time.sleep(self.bit_delay)

    def _start(self) -> None:
        self._clk.on(); self._dio.on(); self._sleep()
        self._dio.off(); self._sleep()
        self._clk.off(); self._sleep()

    def _stop(self) -> None:
        self._clk.off(); self._dio.off(); self._sleep()
        self._clk.on(); self._sleep()
        self._dio.on(); self._sleep()

    def _write_byte(self, byte: int) -> None:
        byte &= 0xFF
        for _ in range(8):
            self._clk.off()
            if byte & 0x01:
                self._dio.on()
            else:
                self._dio.off()
            self._sleep()
            self._clk.on(); self._sleep()
            byte >>= 1
        # Skip ACK read. Pulse CLK once.
        self._clk.off(); self._dio.on(); self._sleep()
        self._clk.on(); self._sleep()
        self._clk.off(); self._sleep()

    def _apply_brightness_raw(self) -> None:
        self._start()
        self._write_byte(CMD_DISPLAY_ON | (self.brightness & 0x07))
        self._stop()

    def _write_all_raw(self, segments: list[int], pos: int = 0) -> None:
        self._start(); self._write_byte(CMD_DATA_AUTO); self._stop()
        self._start(); self._write_byte(CMD_ADDR_BASE | (pos & 0x07))
        for b in segments:
            self._write_byte(b & 0xFF)
        self._stop()
        self._apply_brightness_raw()

    # ----- Execution wrappers -----

    @contextmanager
    def _timed_lock(self):
        acquired = self._lock.acquire(timeout=LOCK_TIMEOUT_S)
        if not acquired:
            logger.warning(
                "TM1637(CLK=%d, DIO=%d) lock timeout (%.1fs) - operation skipped.",
                self.clk_pin, self.dio_pin, LOCK_TIMEOUT_S)
            yield False
            return
        try:
            yield True
        finally:
            try:
                self._lock.release()
            except RuntimeError:
                pass

    def _run_with_retry(self, func, *args, **kwargs) -> bool:
        if self._closed or not self._available:
            return False

        last_exc = None
        for attempt in range(self.retry_count + 1):
            try:
                func(*args, **kwargs)
                self._fail_count = 0
                return True
            except GPIODeviceClosed as e:
                logger.error(
                    "TM1637(CLK=%d, DIO=%d) device closed mid-op: %s",
                    self.clk_pin, self.dio_pin, e)
                self._available = False
                return False
            except Exception as e:
                last_exc = e
                if attempt < self.retry_count:
                    time.sleep(0.001 * (attempt + 1))
                    continue

        self._fail_count += 1
        logger.warning(
            "TM1637(CLK=%d, DIO=%d) write failed (%d consecutive, attempts=%d): %s",
            self.clk_pin, self.dio_pin, self._fail_count,
            self.retry_count + 1, last_exc)
        if self._fail_count >= self._max_fail:
            logger.error(
                "TM1637(CLK=%d, DIO=%d) exceeded %d consecutive failures - "
                "marking unavailable.",
                self.clk_pin, self.dio_pin, self._max_fail)
            self._available = False
        return False

    # ----- Public API -----

    def is_available(self) -> bool:
        return bool(self._available) and not self._closed

    def write_segments(self, segments: Iterable[int], pos: int = 0) -> bool:
        if self._closed:
            logger.debug("TM1637 write_segments on closed instance - ignored.")
            return False

        try:
            seg_list = list(segments)
        except TypeError:
            logger.warning("TM1637 segments must be iterable, got %r", segments)
            return False

        try:
            seg_list = [int(b) & 0xFF for b in seg_list]
        except (TypeError, ValueError) as e:
            logger.warning("TM1637 invalid segment byte: %s", e)
            return False

        if not seg_list:
            return True

        pos_int = _coerce_int(pos)
        if pos_int is None:
            logger.warning("TM1637 invalid pos: %r", pos)
            return False
        pos_int = max(0, min(self.num_digits - 1, pos_int))
        seg_list = seg_list[: self.num_digits - pos_int]

        if not self._available:
            logger.debug("TM1637 stub write: segs=%s pos=%d", seg_list, pos_int)
            return False

        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(self._write_all_raw, seg_list, pos_int)

    def show_number(self, n, leading_zeros: bool = False) -> bool:
        if self._closed:
            return False
        n_int = _coerce_int(n)
        segs = _encode_number(n_int, self.num_digits, bool(leading_zeros))
        return self.write_segments(segs, pos=0)

    def show_hex(self, n, uppercase: bool = True,
                 leading_zeros: bool = False) -> bool:
        if self._closed:
            return False
        n_int = _coerce_int(n)
        if n_int is None:
            return self.show_dashes()
        neg = n_int < 0
        hex_str = format(abs(n_int), "X" if uppercase else "x")
        if len(hex_str) + (1 if neg else 0) > self.num_digits:
            return self.show_dashes()
        if neg:
            if leading_zeros:
                text = "-" + hex_str.rjust(self.num_digits - 1, "0")
            else:
                text = ("-" + hex_str).rjust(self.num_digits, " ")
        else:
            text = hex_str.rjust(self.num_digits,
                                 "0" if leading_zeros else " ")
        return self.write_segments([_segment_for_char(c) for c in text])

    def show_text(self, text) -> bool:
        if self._closed:
            return False
        if text is None:
            text = ""
        try:
            text = str(text)
        except Exception as e:
            logger.warning("TM1637 show_text: cannot str(): %s", e)
            return False
        text = text[: self.num_digits].ljust(self.num_digits)
        return self.write_segments([_segment_for_char(c) for c in text])

    def show_dashes(self) -> bool:
        return self.write_segments([DASH] * self.num_digits)

    def show_error(self) -> bool:
        pattern = list(ERR_PATTERN)[: self.num_digits]
        while len(pattern) < self.num_digits:
            pattern.append(BLANK)
        return self.write_segments(pattern)

    def show_time(self, hours, minutes, colon: bool = True) -> bool:
        if self._closed:
            return False
        if self.num_digits < 4:
            logger.warning(
                "TM1637 show_time needs >=4 digits (have %d)", self.num_digits)
            return False
        h, m = _coerce_int(hours), _coerce_int(minutes)
        if h is None or m is None or not (0 <= h < 100) or not (0 <= m < 100):
            return self.show_dashes()
        text = str(h).rjust(2, "0") + str(m).rjust(2, "0")
        segs = [_segment_for_char(c) for c in text]
        if colon:
            segs[1] |= 0x80
        while len(segs) < self.num_digits:
            segs.append(BLANK)
        return self.write_segments(segs[: self.num_digits])

    def set_brightness(self, brightness: int) -> bool:
        if self._closed:
            return False
        self.brightness = self._clamp_brightness(brightness)
        if not self._available:
            return False
        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(self._apply_brightness_raw)

    def clear(self) -> bool:
        return self.write_segments([BLANK] * self.num_digits)

    def display_off(self) -> bool:
        if self._closed or not self._available:
            return False

        def _run():
            self._start()
            self._write_byte(CMD_DISPLAY_OFF)
            self._stop()

        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(_run)

    def cleanup(self) -> None:
        if self._closed:
            return
        self._closed = True

        try:
            with self._timed_lock() as got:
                if got and self._available and self._clk and self._dio:
                    try:
                        self._write_all_raw([BLANK] * self.num_digits)
                    except Exception as e:
                        logger.debug("TM1637 cleanup clear failed: %s", e)
                    try:
                        self._start()
                        self._write_byte(CMD_DISPLAY_OFF)
                        self._stop()
                    except Exception as e:
                        logger.debug("TM1637 cleanup off failed: %s", e)
        except Exception as e:
            logger.debug("TM1637 cleanup lock section failed: %s", e)

        self._safe_close_devices()
        self._available = False
        logger.info(
            "TM1637(CLK=%d, DIO=%d) cleanup complete.",
            self.clk_pin, self.dio_pin)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.cleanup()
        return False

    def __del__(self):
        try:
            self.cleanup()
        except Exception:
            pass


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    with TM1637Display(clk_pin=23, dio_pin=24, brightness=3) as disp:
        try:
            for i in range(20):
                disp.show_number(i)
                time.sleep(0.3)
            disp.show_text("HELO")
            time.sleep(1)
            disp.clear()
        except KeyboardInterrupt:
            print("\nInterrupted.")
