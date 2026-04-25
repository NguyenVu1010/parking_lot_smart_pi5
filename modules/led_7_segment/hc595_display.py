"""74HC595 daisy-chained shift register LED driver (static, no multiplex).

Topology (UHMXE-595-2 va tuong tu):
    N module noi tiep, moi module 1+ digit. Moi digit co 1x 74HC595 rieng
    trong chuoi shift register. Static display - moi chip drive 8 segment
    cua 1 digit, luon sang, khong multiplex.

Connector 5 chan moi module: VCC, GND, DATA, CLK, LOAD.
Khi daisy-chain: module 1 DATA noi Pi, module 1 Q7' noi DATA module 2,
CLK va LOAD shared.

Common cathode (default) vs common anode:
    - CC: segment byte bit=1 -> Q HIGH -> segment sang
    - CA: segment byte bit=1 -> Q HIGH -> segment TAT. Driver tu invert
      byte (~b & 0xFF) khi common_anode=True de sua.

Design principles:
    - Public methods KHONG raise - tra bool + log.
    - Thread-safe voi RLock + timeout 1s.
    - Idempotent cleanup, context manager, __del__ safe.
    - Input coercion: None/NaN/Inf/str/bool xu ly gracefully.
    - Graceful degradation: stub mode neu gpiozero/pin factory unavailable.
    - Auto-degrade sau N lan GPIO failure lien tiep.
"""

import logging
import threading
import time
from contextlib import contextmanager
from typing import Iterable, Optional

from modules.led_7_segment.base import BaseLEDDisplay
from modules.led_7_segment.segments import (
    BLANK, DASH, ERR_PATTERN,
    _coerce_int, _encode_number, _encode_hex, _segment_for_char,
)

logger = logging.getLogger(__name__)

try:
    from gpiozero import OutputDevice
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
    OutputDevice = None
    GPIOPinInUse = Exception
    GPIODeviceClosed = Exception
    _GPIOZERO_AVAILABLE = False
    logger.warning(
        "gpiozero is not available. "
        "HC595Display will run in stub mode."
    )


MAX_PIN = 255
MAX_DIGITS = 16
LOCK_TIMEOUT_S = 1.0
DEFAULT_MAX_CONSECUTIVE_FAILURES = 10


class HC595Display(BaseLEDDisplay):
    """74HC595 daisy-chain shift-register driver, static display.

    Parameters
    ----------
    data_pin : int
        GPIO noi DATA cua module dau chuoi.
    clock_pin : int
        GPIO noi CLK (shared qua ca chuoi).
    load_pin : int
        GPIO noi LOAD / STCP / latch (shared qua ca chuoi).
    num_digits : int
        Tong so digit tren toan chuoi. Vi du: 1 module x 2 digit = 2.
    common_anode : bool
        True neu LED common anode (invert segment byte). Default True vi module
        UHMXE-595-2 va pho bien nhat la CA. Dat False khi dung module CC.
    reverse_order : bool
        True neu hien thi bi dao thu tu trai-phai sau khi dau noi.
        Default False (natural: digit 0 la left-most).
    retry_count : int
        Retry shift + load khi loi GPIO. Default 2.
    max_consecutive_failures : int
        Auto-degrade sau N loi lien tiep. Default 10.

    Notes
    -----
    Public methods KHONG raise. Init validation (pin type/range, trung pin,
    num_digits) co the raise TypeError/ValueError.
    """

    def __init__(
        self,
        data_pin: int = 5,
        clock_pin: int = 6,
        load_pin: int = 13,
        num_digits: int = 2,
        common_anode: bool = True,
        reverse_order: bool = False,
        retry_count: int = 2,
        max_consecutive_failures: int = DEFAULT_MAX_CONSECUTIVE_FAILURES,
    ) -> None:
        self._validate_init(
            data_pin, clock_pin, load_pin, num_digits,
            retry_count, max_consecutive_failures,
        )

        self.data_pin = int(data_pin)
        self.clock_pin = int(clock_pin)
        self.load_pin = int(load_pin)
        self.num_digits = int(num_digits)
        self.common_anode = bool(common_anode)
        self.reverse_order = bool(reverse_order)
        self.retry_count = int(retry_count)
        self._max_fail = int(max_consecutive_failures)

        self._digits = [BLANK] * self.num_digits
        self._lock = threading.RLock()

        self._data = None
        self._clock = None
        self._load = None
        self._available = False
        self._closed = False
        self._fail_count = 0

        self._try_init_gpio()
        if self._available:
            self._push_buffer_to_hardware()

    @staticmethod
    def _validate_init(data_pin, clock_pin, load_pin, num_digits,
                       retry_count, max_consecutive_failures):
        def _check_pin(name, val):
            if isinstance(val, bool) or not isinstance(val, int):
                raise TypeError(
                    f"{name} phai la int (khong bool), got {type(val).__name__}")
            if val < 0 or val > MAX_PIN:
                raise ValueError(f"{name}={val} out of range [0, {MAX_PIN}]")

        _check_pin("data_pin", data_pin)
        _check_pin("clock_pin", clock_pin)
        _check_pin("load_pin", load_pin)

        if len({data_pin, clock_pin, load_pin}) != 3:
            raise ValueError(
                f"data_pin / clock_pin / load_pin phai khac nhau: "
                f"{data_pin}, {clock_pin}, {load_pin}")

        if (not isinstance(num_digits, int) or isinstance(num_digits, bool)
                or num_digits < 1 or num_digits > MAX_DIGITS):
            raise ValueError(
                f"num_digits phai la int [1, {MAX_DIGITS}], got {num_digits!r}")

        if not isinstance(retry_count, int) or retry_count < 0:
            raise ValueError(f"retry_count phai int >= 0, got {retry_count!r}")
        if (not isinstance(max_consecutive_failures, int)
                or max_consecutive_failures < 1):
            raise ValueError(
                f"max_consecutive_failures phai int >= 1, "
                f"got {max_consecutive_failures!r}")

    def _try_init_gpio(self) -> None:
        if not _GPIOZERO_AVAILABLE:
            logger.warning("HC595Display stub: gpiozero unavailable.")
            return
        try:
            self._data = OutputDevice(self.data_pin, initial_value=False)
            self._clock = OutputDevice(self.clock_pin, initial_value=False)
            self._load = OutputDevice(self.load_pin, initial_value=False)
        except GPIOPinInUse as e:
            logger.error("HC595Display pin in use: %s", e)
            self._safe_close_devices()
            return
        except Exception as e:
            logger.error("HC595Display init failed: %s", e)
            self._safe_close_devices()
            return

        self._available = True
        logger.info(
            "HC595Display init: DATA=%d CLK=%d LOAD=%d num_digits=%d "
            "common_anode=%s reverse_order=%s",
            self.data_pin, self.clock_pin, self.load_pin, self.num_digits,
            self.common_anode, self.reverse_order)

    def _safe_close_devices(self) -> None:
        for attr in ("_data", "_clock", "_load"):
            dev = getattr(self, attr, None)
            if dev is not None:
                try:
                    dev.close()
                except Exception as e:
                    logger.debug("HC595 close %s: %s", attr, e)
                setattr(self, attr, None)

    def _shift_byte(self, data: int) -> None:
        """Shift 1 byte MSB first qua chuoi daisy. KHONG pulse LOAD."""
        data &= 0xFF
        if self.common_anode:
            data = (~data) & 0xFF
        for i in range(7, -1, -1):
            if data & (1 << i):
                self._data.on()
            else:
                self._data.off()
            self._clock.on()
            self._clock.off()

    def _pulse_load(self) -> None:
        """Chot data tu shift register sang output register."""
        self._load.on()
        self._load.off()

    def _push_buffer_to_hardware(self) -> None:
        """Shift toan bo buffer `_digits` + pulse LOAD.

        Buffer theo thu tu display (index 0 = leftmost). Shift order dao:
        byte cuoi cung shifted = chip gan Pi nhat = digit display dau tien
        (neu khong `reverse_order`).
        """
        if self.reverse_order:
            shift_order = list(self._digits)
        else:
            shift_order = list(reversed(self._digits))
        for byte in shift_order:
            self._shift_byte(byte)
        self._pulse_load()

    @contextmanager
    def _timed_lock(self):
        got = self._lock.acquire(timeout=LOCK_TIMEOUT_S)
        if not got:
            logger.warning(
                "HC595Display lock timeout (%.1fs) - op skipped.",
                LOCK_TIMEOUT_S)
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
                logger.error("HC595 device closed mid-op: %s", e)
                self._available = False
                return False
            except Exception as e:
                last_exc = e
                if attempt < self.retry_count:
                    time.sleep(0.001 * (attempt + 1))
                    continue
        self._fail_count += 1
        logger.warning(
            "HC595 write failed (%d consecutive, attempts=%d): %s",
            self._fail_count, self.retry_count + 1, last_exc)
        if self._fail_count >= self._max_fail:
            logger.error(
                "HC595 exceeded %d consecutive failures - auto-degrade.",
                self._max_fail)
            self._available = False
        return False

    # ----- Public API -----

    def is_available(self) -> bool:
        return bool(self._available) and not self._closed

    def write_segments(self, segments: Iterable[int], pos: int = 0) -> bool:
        """Ghi segment bytes vao buffer + push xuong hardware."""
        if self._closed:
            return False
        try:
            seg_list = [int(b) & 0xFF for b in segments]
        except (TypeError, ValueError) as e:
            logger.warning("HC595 invalid segments: %s", e)
            return False
        if not seg_list:
            return True

        pos_int = _coerce_int(pos)
        if pos_int is None:
            logger.warning("HC595 invalid pos: %r", pos)
            return False
        pos_int = max(0, min(self.num_digits - 1, pos_int))
        seg_list = seg_list[: self.num_digits - pos_int]

        with self._timed_lock() as got:
            if not got:
                return False
            for i, s in enumerate(seg_list):
                self._digits[pos_int + i] = s
            if not self._available:
                logger.debug("HC595 stub write: segs=%s pos=%d",
                             seg_list, pos_int)
                return False
            return self._run_with_retry(self._push_buffer_to_hardware)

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
        segs = _encode_hex(n_int, self.num_digits,
                           uppercase=bool(uppercase),
                           leading_zeros=bool(leading_zeros))
        return self.write_segments(segs, pos=0)

    def show_text(self, text) -> bool:
        if self._closed:
            return False
        if text is None:
            text = ""
        try:
            text = str(text)
        except Exception as e:
            logger.warning("HC595 show_text str() failed: %s", e)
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

    def clear(self) -> bool:
        return self.write_segments([BLANK] * self.num_digits)

    def cleanup(self) -> None:
        """Idempotent. Clear + close GPIO."""
        if self._closed:
            return
        self._closed = True

        try:
            with self._timed_lock() as got:
                if got and self._available and self._data is not None:
                    for i in range(self.num_digits):
                        self._digits[i] = BLANK
                    try:
                        self._push_buffer_to_hardware()
                    except Exception as e:
                        logger.debug("HC595 cleanup final blank: %s", e)
        except Exception as e:
            logger.debug("HC595 cleanup lock: %s", e)

        self._safe_close_devices()
        self._available = False
        logger.info("HC595Display cleanup complete.")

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
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # 1 module x 2 digit = 2 (common anode la pho bien nhat)
    with HC595Display(num_digits=2, common_anode=True) as display:
        try:
            for i in (0, 5, 42, 99, -9, 100, None):
                print(f"show_number({i!r})")
                display.show_number(i)
                time.sleep(1)
            display.show_text("OK")
            time.sleep(1)
        except KeyboardInterrupt:
            print("\nInterrupted.")
