"""HD44780 character LCD driven qua PCF8574 I2C backpack.

Module LCD pho bien 16x2 / 20x4 voi mo-dun I2C PCF8574 an phia sau (1602 IIC).
Giao tiep I2C 2 day (SDA + SCL) + VCC + GND.

Wiring:
    Pi 5         LCD I2C backpack
    -----        ---------------
    5V        -> VCC    (LCD can 5V cho contrast tot)
    GND       -> GND
    GPIO 2    -> SDA    (Pi 5 I2C-1 SDA, pin 3)
    GPIO 3    -> SCL    (Pi 5 I2C-1 SCL, pin 5)

I2C address pho bien: 0x27 hoac 0x3F. Dung `I2CLCD.scan()` de tim.

Mapping PCF8574 -> HD44780 (4-bit mode):
    P0 = RS  (0=command, 1=data)
    P1 = RW  (luon 0 = write)
    P2 = E   (rising+falling edge chot data)
    P3 = Backlight (1=on)
    P4..P7 = D4..D7 (4-bit data bus)

API chinh:
    lcd = I2CLCD(address=0x27, cols=16, rows=2)
    lcd.show("Hello World")              # auto wrap neu > cols
    lcd.show("Line 1\\nLine 2")
    lcd.show_line(0, "Top row")
    lcd.show_line(1, "Bottom")
    lcd.show_centered("Title", row=0)
    lcd.clear()
    lcd.backlight(False)
    lcd.cursor(on=True, blink=True)
    lcd.set_cursor(col=5, row=1)
    lcd.write("Raw text at cursor")
    lcd.create_char(0, [0x1F, 0x11, 0x11, 0x11, 0x11, 0x11, 0x1F, 0x00])  # custom glyph
    lcd.cleanup()

Design principles:
    - Public methods KHONG raise - tra bool/None va log.
    - Thread-safe: RLock voi bounded timeout (khong deadlock).
    - Idempotent cleanup, context manager, __del__ safe.
    - Input coercion: None/int/float/bytes/object -> str; khong raise.
    - Stub mode khi smbus2/smbus khong co -> no-op, khong crash.
    - Auto-degrade sau N lan I2C failure lien tiep.
    - Retry transient I2C errors.
"""

import logging
import threading
import time
from contextlib import contextmanager
from typing import Iterable, Optional

from modules.lcd_display.base import BaseLCDDisplay

logger = logging.getLogger(__name__)

# ---------- Import smbus ----------

_SMBUS_AVAILABLE = False
SMBus = None
try:
    from smbus2 import SMBus
    _SMBUS_AVAILABLE = True
except ImportError:
    try:
        from smbus import SMBus
        _SMBUS_AVAILABLE = True
    except ImportError:
        logger.warning(
            "smbus/smbus2 khong co. I2CLCD chay stub mode. "
            "Cai: pip install smbus2 (hoac apt install python3-smbus)"
        )

# ---------- HD44780 commands ----------
CMD_CLEAR = 0x01
CMD_HOME = 0x02
CMD_ENTRY_MODE = 0x04         # | 0x02 increment, | 0x01 shift
CMD_DISPLAY_CTRL = 0x08       # | 0x04 display, | 0x02 cursor, | 0x01 blink
CMD_CURSOR_SHIFT = 0x10       # | 0x08 display shift, | 0x04 right
CMD_FUNCTION_SET = 0x20       # | 0x10 8-bit, | 0x08 2 lines, | 0x04 5x10 font
CMD_SET_CGRAM = 0x40
CMD_SET_DDRAM = 0x80

# Entry mode flags
ENTRY_INC = 0x02
ENTRY_SHIFT = 0x01

# Display control flags
DISP_ON = 0x04
CURSOR_ON = 0x02
BLINK_ON = 0x01

# Function set flags
FUNC_8BIT = 0x10
FUNC_2LINES = 0x08
FUNC_5x10 = 0x04

# ---------- PCF8574 bit mapping ----------
PIN_RS = 0x01
PIN_RW = 0x02
PIN_EN = 0x04
PIN_BL = 0x08

# ---------- Tunables ----------
DEFAULT_I2C_BUS = 1
DEFAULT_ADDRESS = 0x27
DEFAULT_COLS = 16
DEFAULT_ROWS = 2
LOCK_TIMEOUT_S = 1.0
MAX_CONSECUTIVE_FAILURES = 10
MAX_ROWS = 4
MAX_COLS = 40

# DDRAM row offsets for common geometries
ROW_OFFSETS = {
    (8, 1): [0x00],
    (16, 1): [0x00],
    (16, 2): [0x00, 0x40],
    (16, 4): [0x00, 0x40, 0x10, 0x50],
    (20, 2): [0x00, 0x40],
    (20, 4): [0x00, 0x40, 0x14, 0x54],
    (40, 2): [0x00, 0x40],
}


class I2CLCD(BaseLCDDisplay):
    """HD44780 LCD qua PCF8574 I2C backpack.

    Parameters
    ----------
    address : int
        I2C address (0x27 hoac 0x3F pho bien). Default 0x27.
    bus : int
        I2C bus number (Pi 5 thuong la 1). Default 1.
    cols : int
        So cot cua LCD (8/16/20/40). Default 16.
    rows : int
        So hang cua LCD (1/2/4). Default 2.
    backlight : bool
        Bat backlight sau init. Default True.
    retry_count : int
        Retry I2C transient errors. Default 2.
    max_consecutive_failures : int
        Auto-degrade sau N loi lien tiep. Default 10.

    Notes
    -----
    Public methods KHONG raise. Init validation (address, cols/rows, bus)
    co the raise TypeError/ValueError.
    """

    def __init__(
        self,
        address: int = DEFAULT_ADDRESS,
        bus: int = DEFAULT_I2C_BUS,
        cols: int = DEFAULT_COLS,
        rows: int = DEFAULT_ROWS,
        backlight: bool = True,
        retry_count: int = 2,
        max_consecutive_failures: int = MAX_CONSECUTIVE_FAILURES,
    ) -> None:
        self._validate_init(address, bus, cols, rows,
                            retry_count, max_consecutive_failures)

        self.address = int(address)
        self.bus_number = int(bus)
        self.cols = int(cols)
        self.rows = int(rows)
        self.retry_count = int(retry_count)
        self._max_fail = int(max_consecutive_failures)
        self._bl_on = bool(backlight)

        self._row_offsets = ROW_OFFSETS.get(
            (self.cols, self.rows),
            [0x00, 0x40, self.cols, 0x40 + self.cols][: self.rows],
        )

        self._display_ctrl = DISP_ON   # display on, cursor off, blink off
        self._entry_mode = ENTRY_INC   # increment cursor, no shift

        self._bus = None
        self._available = False
        self._closed = False
        self._lock = threading.RLock()
        self._fail_count = 0

        self._try_init_bus()
        if self._available:
            self._init_lcd()

    # ----- Validation -----

    @staticmethod
    def _validate_init(address, bus, cols, rows,
                       retry_count, max_consecutive_failures):
        if isinstance(address, bool) or not isinstance(address, int):
            raise TypeError(
                f"address phai la int, got {type(address).__name__}")
        if address < 0x03 or address > 0x77:
            raise ValueError(
                f"address=0x{address:02X} out of I2C range [0x03, 0x77]")
        if isinstance(bus, bool) or not isinstance(bus, int) or bus < 0:
            raise ValueError(f"bus phai la int >= 0, got {bus!r}")
        if (isinstance(cols, bool) or not isinstance(cols, int)
                or cols < 1 or cols > MAX_COLS):
            raise ValueError(
                f"cols phai la int [1, {MAX_COLS}], got {cols!r}")
        if (isinstance(rows, bool) or not isinstance(rows, int)
                or rows < 1 or rows > MAX_ROWS):
            raise ValueError(
                f"rows phai la int [1, {MAX_ROWS}], got {rows!r}")
        if not isinstance(retry_count, int) or retry_count < 0:
            raise ValueError(f"retry_count phai int >= 0, got {retry_count!r}")
        if (not isinstance(max_consecutive_failures, int)
                or max_consecutive_failures < 1):
            raise ValueError(
                f"max_consecutive_failures phai int >= 1, "
                f"got {max_consecutive_failures!r}")

    # ----- I2C setup / teardown -----

    def _try_init_bus(self) -> None:
        if not _SMBUS_AVAILABLE:
            logger.warning("I2CLCD stub: smbus khong co.")
            return
        try:
            self._bus = SMBus(self.bus_number)
            # Test ping: write 0 - se OSError neu khong co device
            self._bus.write_byte(self.address, PIN_BL if self._bl_on else 0)
            self._available = True
            logger.info(
                "I2CLCD init: bus=%d address=0x%02X cols=%d rows=%d backlight=%s",
                self.bus_number, self.address, self.cols, self.rows,
                self._bl_on)
        except FileNotFoundError as e:
            logger.error(
                "I2CLCD: bus /dev/i2c-%d khong ton tai (can bat I2C trong "
                "raspi-config): %s", self.bus_number, e)
            self._close_bus_safe()
        except OSError as e:
            logger.error(
                "I2CLCD: khong tim thay device o 0x%02X (check `i2cdetect -y %d`): %s",
                self.address, self.bus_number, e)
            self._close_bus_safe()
        except Exception as e:
            logger.error("I2CLCD init failed: %s", e)
            self._close_bus_safe()

    def _close_bus_safe(self) -> None:
        if self._bus is not None:
            try:
                self._bus.close()
            except Exception as e:
                logger.debug("I2CLCD close bus: %s", e)
            self._bus = None

    def _init_lcd(self) -> None:
        """HD44780 init sequence - switch to 4-bit, 2 lines, cursor off."""
        # Power-on wait
        time.sleep(0.05)
        # 8-bit mode init x3
        for _ in range(3):
            self._write_nibble(0x30, rs=0)
            time.sleep(0.005)
        # Switch to 4-bit mode
        self._write_nibble(0x20, rs=0)
        time.sleep(0.001)
        # Function set: 4-bit, 2 lines, 5x8
        func = CMD_FUNCTION_SET | (FUNC_2LINES if self.rows > 1 else 0)
        self._send_byte(func, rs=0)
        # Display off initially
        self._send_byte(CMD_DISPLAY_CTRL, rs=0)
        # Clear
        self._send_byte(CMD_CLEAR, rs=0)
        time.sleep(0.002)
        # Entry mode
        self._send_byte(CMD_ENTRY_MODE | self._entry_mode, rs=0)
        # Display on (control per config)
        self._send_byte(CMD_DISPLAY_CTRL | self._display_ctrl, rs=0)

    # ----- Low-level protocol (caller giu lock) -----

    def _write_nibble(self, nibble: int, rs: int = 0) -> None:
        """Write 1 nibble (high 4 bits of PCF8574 byte) + pulse E."""
        bl = PIN_BL if self._bl_on else 0
        base = (nibble & 0xF0) | (PIN_RS if rs else 0) | bl
        # E high
        self._bus.write_byte(self.address, base | PIN_EN)
        time.sleep(0.0005)
        # E low (falling edge clocks data)
        self._bus.write_byte(self.address, base & ~PIN_EN)
        time.sleep(0.0001)

    def _send_byte(self, byte: int, rs: int = 0) -> None:
        """Send 1 byte to LCD qua 2 nibble."""
        byte &= 0xFF
        self._write_nibble(byte & 0xF0, rs=rs)
        self._write_nibble((byte << 4) & 0xF0, rs=rs)

    # ----- Execution wrappers -----

    @contextmanager
    def _timed_lock(self):
        got = self._lock.acquire(timeout=LOCK_TIMEOUT_S)
        if not got:
            logger.warning("I2CLCD lock timeout - op skipped.")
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
            except Exception as e:
                last_exc = e
                if attempt < self.retry_count:
                    time.sleep(0.002 * (attempt + 1))
                    continue
        self._fail_count += 1
        logger.warning(
            "I2CLCD write failed (%d consecutive, attempts=%d): %s",
            self._fail_count, self.retry_count + 1, last_exc)
        if self._fail_count >= self._max_fail:
            logger.error(
                "I2CLCD exceeded %d consecutive failures - auto-degrade.",
                self._max_fail)
            self._available = False
        return False

    @staticmethod
    def _coerce_str(text) -> str:
        """Chap nhan moi loai input, tra ve str ASCII-safe."""
        if text is None:
            return ""
        if isinstance(text, bytes):
            try:
                return text.decode("utf-8", errors="replace")
            except Exception:
                return ""
        if isinstance(text, str):
            return text
        try:
            return str(text)
        except Exception:
            return ""

    # ----- Public API -----

    def is_available(self) -> bool:
        return bool(self._available) and not self._closed

    def clear(self) -> bool:
        """Xoa toan bo + cursor ve home."""
        if self._closed:
            return False
        with self._timed_lock() as got:
            if not got:
                return False

            def _do():
                self._send_byte(CMD_CLEAR, rs=0)
                time.sleep(0.002)

            return self._run_with_retry(_do)

    def home(self) -> bool:
        """Cursor ve (0, 0), KHONG xoa."""
        if self._closed:
            return False
        with self._timed_lock() as got:
            if not got:
                return False

            def _do():
                self._send_byte(CMD_HOME, rs=0)
                time.sleep(0.002)

            return self._run_with_retry(_do)

    def set_cursor(self, col: int, row: int) -> bool:
        """Di chuyen cursor toi (col, row). Clamp trong range."""
        if self._closed:
            return False
        try:
            col = max(0, min(self.cols - 1, int(col)))
            row = max(0, min(self.rows - 1, int(row)))
        except (TypeError, ValueError):
            logger.warning("I2CLCD set_cursor invalid: col=%r row=%r", col, row)
            return False
        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(
                self._send_byte,
                CMD_SET_DDRAM | (self._row_offsets[row] + col),
                rs=0,
            )

    def write(self, text) -> bool:
        """Write text tu vi tri cursor hien tai. KHONG tu xuong dong."""
        if self._closed:
            return False
        s = self._coerce_str(text)
        if not s:
            return True
        with self._timed_lock() as got:
            if not got:
                return False

            def _do():
                for ch in s:
                    self._send_byte(ord(ch) & 0xFF, rs=1)

            return self._run_with_retry(_do)

    def show_line(self, row: int, text) -> bool:
        """Hien text tren 1 hang. Tu clear hang truoc + cat neu qua rong."""
        if self._closed:
            return False
        try:
            row = int(row)
        except (TypeError, ValueError):
            logger.warning("I2CLCD show_line invalid row: %r", row)
            return False
        if row < 0 or row >= self.rows:
            logger.warning("I2CLCD show_line row %d out of [0, %d)",
                           row, self.rows)
            return False
        s = self._coerce_str(text)[: self.cols].ljust(self.cols)
        with self._timed_lock() as got:
            if not got:
                return False

            def _do():
                self._send_byte(
                    CMD_SET_DDRAM | self._row_offsets[row], rs=0)
                for ch in s:
                    self._send_byte(ord(ch) & 0xFF, rs=1)

            return self._run_with_retry(_do)

    def show(self, text) -> bool:
        """Hien string day du. Ho tro '\\n' xuong dong + auto wrap neu qua rong.

        - Dong vuot qua `cols` tu dong wrap sang dong ke tiep
        - Dong thua vuot qua `rows` bi cat
        - Tu clear man hinh truoc khi hien
        """
        if self._closed:
            return False
        s = self._coerce_str(text)

        # Tach thanh cac dong (ngat o '\n', roi wrap theo cols)
        lines: list[str] = []
        for chunk in s.split("\n"):
            if not chunk:
                lines.append("")
                continue
            # Wrap
            while chunk:
                lines.append(chunk[: self.cols])
                chunk = chunk[self.cols:]
            if len(lines) >= self.rows:
                break

        # Pad neu thieu, cat neu thua
        while len(lines) < self.rows:
            lines.append("")
        lines = lines[: self.rows]

        with self._timed_lock() as got:
            if not got:
                return False

            def _do():
                self._send_byte(CMD_CLEAR, rs=0)
                time.sleep(0.002)
                for r, line in enumerate(lines):
                    self._send_byte(
                        CMD_SET_DDRAM | self._row_offsets[r], rs=0)
                    text_padded = line.ljust(self.cols)[: self.cols]
                    for ch in text_padded:
                        self._send_byte(ord(ch) & 0xFF, rs=1)

            return self._run_with_retry(_do)

    def show_centered(self, text, row: int = 0) -> bool:
        """Hien text can giua tren 1 hang."""
        if self._closed:
            return False
        s = self._coerce_str(text)[: self.cols]
        pad = (self.cols - len(s)) // 2
        centered = " " * pad + s
        return self.show_line(row, centered)

    def backlight(self, on: bool) -> bool:
        """Bat/tat backlight. Co hieu luc ngay."""
        if self._closed:
            return False
        self._bl_on = bool(on)
        if not self._available:
            return False
        with self._timed_lock() as got:
            if not got:
                return False

            def _do():
                # Gui byte voi chi backlight bit thay doi (giu nguyen data)
                self._bus.write_byte(
                    self.address,
                    PIN_BL if self._bl_on else 0,
                )

            return self._run_with_retry(_do)

    def cursor(self, on: bool = False, blink: bool = False) -> bool:
        """Bat/tat cursor + blink."""
        if self._closed:
            return False
        ctrl = DISP_ON
        if on:
            ctrl |= CURSOR_ON
        if blink:
            ctrl |= BLINK_ON
        self._display_ctrl = ctrl
        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(
                self._send_byte, CMD_DISPLAY_CTRL | ctrl, rs=0)

    def display(self, on: bool = True) -> bool:
        """Bat/tat toan bo display (van giu data)."""
        if self._closed:
            return False
        ctrl = self._display_ctrl
        if on:
            ctrl |= DISP_ON
        else:
            ctrl &= ~DISP_ON
        self._display_ctrl = ctrl
        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(
                self._send_byte, CMD_DISPLAY_CTRL | ctrl, rs=0)

    def scroll_left(self) -> bool:
        """Scroll display trai 1 ky tu."""
        if self._closed:
            return False
        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(
                self._send_byte, CMD_CURSOR_SHIFT | 0x08, rs=0)

    def scroll_right(self) -> bool:
        """Scroll display phai 1 ky tu."""
        if self._closed:
            return False
        with self._timed_lock() as got:
            if not got:
                return False
            return self._run_with_retry(
                self._send_byte, CMD_CURSOR_SHIFT | 0x0C, rs=0)

    def create_char(self, location: int, pattern: Iterable[int]) -> bool:
        """Dinh nghia custom character 5x8 vao CGRAM slot 0..7.

        `pattern`: 8 byte (1 byte per row, 5 bit thap = 5 cot pixel).
        Sau do dung bang: `lcd.write(chr(location))`.
        """
        if self._closed:
            return False
        try:
            loc = int(location)
            if not (0 <= loc <= 7):
                raise ValueError()
            rows_list = [int(b) & 0x1F for b in pattern]
            if len(rows_list) != 8:
                raise ValueError()
        except (TypeError, ValueError):
            logger.warning(
                "I2CLCD create_char invalid: location=%r pattern=%r",
                location, pattern)
            return False

        with self._timed_lock() as got:
            if not got:
                return False

            def _do():
                self._send_byte(CMD_SET_CGRAM | (loc << 3), rs=0)
                for b in rows_list:
                    self._send_byte(b, rs=1)

            return self._run_with_retry(_do)

    def cleanup(self) -> None:
        """Idempotent. Clear, tat backlight, dong bus I2C."""
        if self._closed:
            return
        self._closed = True

        try:
            with self._timed_lock() as got:
                if got and self._available and self._bus is not None:
                    try:
                        self._send_byte(CMD_CLEAR, rs=0)
                        time.sleep(0.002)
                    except Exception as e:
                        logger.debug("I2CLCD cleanup clear: %s", e)
                    try:
                        # Tat backlight + display
                        self._bus.write_byte(self.address, 0)
                    except Exception as e:
                        logger.debug("I2CLCD cleanup backlight off: %s", e)
        except Exception as e:
            logger.debug("I2CLCD cleanup lock: %s", e)

        self._close_bus_safe()
        self._available = False
        logger.info("I2CLCD cleanup complete.")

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

    # ----- Utility -----

    @staticmethod
    def scan(bus: int = DEFAULT_I2C_BUS) -> list[int]:
        """Scan I2C bus, tra ve list cac address co device respond.

        Helper de tim address cua LCD (thuong 0x27 hoac 0x3F).
        Return empty list neu smbus khong co hoac bus khong mo duoc.
        """
        if not _SMBUS_AVAILABLE:
            return []
        found: list[int] = []
        try:
            with SMBus(bus) as b:
                for addr in range(0x03, 0x78):
                    try:
                        b.read_byte(addr)
                        found.append(addr)
                    except Exception:
                        pass
        except Exception as e:
            logger.debug("I2CLCD scan bus %d failed: %s", bus, e)
        return found


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Discovery
    print("Scanning I2C bus 1...")
    addrs = I2CLCD.scan(bus=1)
    print("Found devices:", [f"0x{a:02X}" for a in addrs])

    addr = addrs[0] if addrs else 0x27

    with I2CLCD(address=addr, cols=16, rows=2) as lcd:
        lcd.show("Hello PLsm!\nRaspberry Pi 5")
        time.sleep(2)

        lcd.show_centered("Parking Lot", row=0)
        lcd.show_line(1, "10 cho trong")
        time.sleep(2)

        for i in range(10, -1, -1):
            lcd.show_line(0, "Cho trong:")
            lcd.show_line(1, f"   {i:2d} xe")
            time.sleep(0.5)

        # Custom char demo: heart
        lcd.create_char(0, [0x00, 0x0A, 0x1F, 0x1F, 0x1F, 0x0E, 0x04, 0x00])
        lcd.show_line(0, "I " + chr(0) + " Pi5")
        time.sleep(3)

        lcd.backlight(False)
        time.sleep(1)
        lcd.backlight(True)
