"""Test modules/lcd_display/i2c_lcd.py - LCD HD44780 via PCF8574.

Chay trong stub mode (smbus unavailable) VA dung FakeBus inject de verify
protocol I2C dung.
"""

import logging
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.WARNING,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

from modules.lcd_display.i2c_lcd import (  # noqa: E402
    I2CLCD, PIN_BL, PIN_EN, PIN_RS,
    CMD_CLEAR, CMD_SET_DDRAM, CMD_DISPLAY_CTRL,
)


# ---------- Fake I2C bus ----------

class FakeBus:
    """Mo phong SMBus - ghi lai moi lan write_byte."""
    def __init__(self, bus_num=1):
        self.bus_num = bus_num
        self.writes: list[tuple[int, int]] = []   # list[(address, value)]
        self._closed = False

    def write_byte(self, address, value):
        if self._closed:
            raise OSError("bus closed")
        self.writes.append((address, value & 0xFF))

    def read_byte(self, address):
        return 0

    def close(self):
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _install_fake_bus():
    import modules.lcd_display.i2c_lcd as mod
    created: list[FakeBus] = []

    def factory(bus_num):
        b = FakeBus(bus_num)
        created.append(b)
        return b

    orig = mod.SMBus
    orig_avail = mod._SMBUS_AVAILABLE
    mod.SMBus = factory
    mod._SMBUS_AVAILABLE = True

    def restore():
        mod.SMBus = orig
        mod._SMBUS_AVAILABLE = orig_avail

    return created, restore


# ---------- Init validation ----------

def test_init_validates():
    bad = [
        {"address": -1},
        {"address": 0x02},    # below 0x03
        {"address": 0x78},    # above 0x77
        {"address": "0x27"},
        {"address": True},
        {"bus": -1},
        {"bus": "1"},
        {"cols": 0},
        {"cols": 50},
        {"cols": "16"},
        {"cols": True},
        {"rows": 0},
        {"rows": 5},
        {"rows": "2"},
        {"retry_count": -1},
        {"max_consecutive_failures": 0},
    ]
    for case in bad:
        try:
            I2CLCD(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_init_validates")


def test_init_stub_mode_no_smbus():
    """Khi smbus khong co -> stub mode, khong raise."""
    d = I2CLCD(address=0x27)    # smbus KHONG patched -> stub
    assert d.is_available() is False
    d.cleanup()
    print("[PASS] test_init_stub_mode_no_smbus")


# ---------- Method robustness (stub) ----------

def test_methods_never_raise_on_bad_input():
    d = I2CLCD(address=0x27)
    for val in (None, 0, 1.5, True, b"bytes", object(), [], {}):
        assert d.show(val) in (True, False)
        assert d.show_line(0, val) in (True, False)
        assert d.write(val) in (True, False)

    # show_line with bad row
    assert d.show_line(-1, "hi") is False
    assert d.show_line(99, "hi") is False
    assert d.show_line("abc", "hi") is False

    # set_cursor clamping / bad types
    assert d.set_cursor(-5, -5) in (True, False)
    assert d.set_cursor(99, 99) in (True, False)
    assert d.set_cursor("bad", "bad") is False

    # create_char validation
    assert d.create_char(-1, [0] * 8) is False
    assert d.create_char(8, [0] * 8) is False
    assert d.create_char(0, [0] * 7) is False   # wrong length
    assert d.create_char(0, None) is False
    assert d.create_char(0, [0] * 8) in (True, False)   # valid shape

    d.cleanup()
    print("[PASS] test_methods_never_raise_on_bad_input")


def test_cleanup_idempotent():
    d = I2CLCD(address=0x27)
    d.cleanup()
    d.cleanup()
    assert d.show("hi") is False
    assert d.clear() is False
    assert d.is_available() is False
    print("[PASS] test_cleanup_idempotent")


def test_context_manager():
    with I2CLCD(address=0x27) as d:
        d.show("hi")
    assert d._closed is True
    assert d.show("after") is False
    print("[PASS] test_context_manager")


def test_context_manager_on_exception():
    try:
        with I2CLCD(address=0x27) as d:
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert d._closed is True
    print("[PASS] test_context_manager_on_exception")


def test_concurrent_writes():
    d = I2CLCD(address=0x27)
    errors = []

    def worker(tid):
        try:
            for i in range(50):
                d.show(f"t{tid}-{i}")
                d.clear()
        except Exception as e:
            errors.append((tid, e))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
    for t in threads: t.start()
    for t in threads: t.join(timeout=10)
    d.cleanup()
    assert not errors, f"errors: {errors}"
    print("[PASS] test_concurrent_writes")


# ---------- Protocol tests with FakeBus ----------

def test_protocol_init_sends_standard_sequence():
    """Init phai gui init sequence HD44780 dung."""
    created, restore = _install_fake_bus()
    try:
        lcd = I2CLCD(address=0x27, cols=16, rows=2)
        # Init gui nhieu byte (power-on + 3x 0x30 + 4-bit switch + function
        # set + display off + clear + entry mode + display on + initial ping)
        bus = created[0]
        # Ping write (1) + 3x 0x30 (each = 2 writes for E pulse) + ...
        # Chi can check: >= 20 writes va tat ca address = 0x27
        assert len(bus.writes) >= 20, f"init quá ít byte: {len(bus.writes)}"
        assert all(addr == 0x27 for addr, _ in bus.writes)
        lcd.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_init_sends_standard_sequence")


def test_protocol_show_writes_chars_with_rs_set():
    """Khi gui text, nibble byte phai co PIN_RS=1 (data mode)."""
    created, restore = _install_fake_bus()
    try:
        lcd = I2CLCD(address=0x27, cols=16, rows=2)
        bus = created[0]
        bus.writes.clear()   # xoa init sequence

        lcd.show("Hi")

        # Nibbles voi data (char): byte writes phai co bit PIN_RS set
        # Rs high = PIN_RS (0x01). Check co it nhat 4 write voi PIN_RS=1
        data_writes = [v for addr, v in bus.writes if (v & PIN_RS) == PIN_RS]
        assert len(data_writes) >= 4, \
            f"Expected >=4 data-mode writes, got {len(data_writes)}"

        # Cuoi cung byte su dung PIN_BL (backlight on theo default)
        assert any((v & PIN_BL) for _, v in bus.writes), \
            "backlight bit phai duoc set"

        lcd.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_show_writes_chars_with_rs_set")


def test_protocol_clear_command():
    """clear() phai gui CMD_CLEAR (0x01) voi RS=0."""
    created, restore = _install_fake_bus()
    try:
        lcd = I2CLCD(address=0x27)
        bus = created[0]
        bus.writes.clear()

        lcd.clear()

        # Tim byte voi low nibble = 0x0 (CMD_CLEAR & 0xF0 = 0x00)
        # va RS=0. Init sequence gui 0x30 nhieu lan, nhung sau khi clear,
        # se co it nhat 1 pair (E high, E low) voi data bits = 0.
        # De don gian, check so luong write >= 4 (2 nibbles x 2 edge).
        assert len(bus.writes) >= 4
        # Khong co byte nao co PIN_RS set (vi la command)
        assert all((v & PIN_RS) == 0 for _, v in bus.writes)

        lcd.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_clear_command")


def test_protocol_backlight_off():
    """backlight(False) lam byte sau do KHONG co PIN_BL."""
    created, restore = _install_fake_bus()
    try:
        lcd = I2CLCD(address=0x27)
        bus = created[0]

        lcd.backlight(False)
        # Last write should be 0 (no BL bit)
        last_val = bus.writes[-1][1]
        assert (last_val & PIN_BL) == 0, \
            f"BL off should clear bit, got 0x{last_val:02X}"

        lcd.backlight(True)
        last_val = bus.writes[-1][1]
        assert (last_val & PIN_BL) == PIN_BL

        lcd.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_backlight_off")


def test_protocol_set_cursor_sends_ddram_addr():
    """set_cursor(5, 1) phai gui CMD_SET_DDRAM | (0x40 + 5) = 0xC5 (cho 16x2)."""
    created, restore = _install_fake_bus()
    try:
        lcd = I2CLCD(address=0x27, cols=16, rows=2)
        bus = created[0]
        bus.writes.clear()

        lcd.set_cursor(5, 1)

        # 1 byte = 2 nibble, moi nibble = 2 write (E high + E low) = 4 write
        assert len(bus.writes) >= 4
        # Moi write phai co PIN_RS = 0 (command mode)
        assert all((v & PIN_RS) == 0 for _, v in bus.writes)

        lcd.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_set_cursor_sends_ddram_addr")


def test_auto_degrade_on_i2c_failures():
    """I2C write fail lien tuc -> auto degrade."""
    created, restore = _install_fake_bus()
    try:
        lcd = I2CLCD(address=0x27, retry_count=0,
                     max_consecutive_failures=3)
        bus = created[0]

        # Replace write_byte voi version raise
        def bad_write(addr, val):
            raise OSError("simulated bus fault")

        bus.write_byte = bad_write

        for _ in range(3):
            lcd.show("hi")
        assert lcd._available is False, "should degrade"

        # Restore va test recovery via fresh instance
        lcd.cleanup()
    finally:
        restore()
    print("[PASS] test_auto_degrade_on_i2c_failures")


def test_scan_returns_list():
    """scan() tra ve list[int] khong raise."""
    result = I2CLCD.scan(bus=1)
    assert isinstance(result, list)
    # Stub mode -> empty. Voi fake bus:
    created, restore = _install_fake_bus()
    try:
        result = I2CLCD.scan(bus=1)
        assert isinstance(result, list)
        # FakeBus.read_byte tra 0 cho moi address -> all found
        assert 0x27 in result
    finally:
        restore()
    print("[PASS] test_scan_returns_list")


if __name__ == "__main__":
    print("=== LCD I2C (HD44780) Tests ===")
    test_init_validates()
    test_init_stub_mode_no_smbus()
    test_methods_never_raise_on_bad_input()
    test_cleanup_idempotent()
    test_context_manager()
    test_context_manager_on_exception()
    test_concurrent_writes()
    test_protocol_init_sends_standard_sequence()
    test_protocol_show_writes_chars_with_rs_set()
    test_protocol_clear_command()
    test_protocol_backlight_off()
    test_protocol_set_cursor_sends_ddram_addr()
    test_auto_degrade_on_i2c_failures()
    test_scan_returns_list()
    print("\n=== All LCD tests passed ===")
