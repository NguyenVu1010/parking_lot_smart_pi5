"""Test modules/led_7_segment/hc595_display.py - 74HC595 daisy-chain driver.

Topology: N module noi tiep, moi module 1 hoac nhieu digit, moi digit co 1x
74HC595 trong chuoi shift register. Giao dien 5 chan: VCC/GND/DATA/CLK/LOAD.

Focus on robustness + protocol correctness:
    - Encoding dung (segment bytes theo thu tu display)
    - Daisy-chain shift order (byte cuoi cung shifted = chip gan Pi nhat)
    - common_anode inversion
    - Static display (khong thread multiplex)
    - Input robustness
    - Idempotent cleanup + context manager
    - Auto-degrade tren loi lap lai
"""

import logging
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.WARNING,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

from modules.led_7_segment.hc595_display import HC595Display  # noqa: E402
from modules.led_7_segment.segments import (  # noqa: E402
    BLANK, DASH, SEGMENTS_DIGIT,
)


# ---------- Fake GPIO ----------

class FakePin:
    def __init__(self, pin, initial_value=False):
        self.pin = pin
        self.state = bool(initial_value)
        self.history: list[bool] = [self.state]
        self._closed = False
        self.value = self.state

    def on(self):
        if self._closed:
            raise RuntimeError("closed")
        self.state = True
        self.value = True
        self.history.append(True)

    def off(self):
        if self._closed:
            raise RuntimeError("closed")
        self.state = False
        self.value = False
        self.history.append(False)

    def close(self):
        self._closed = True


class FakeChain:
    """Mo phong chuoi 74HC595: follow CLK rising edge + LOAD rising edge.

    N_chips chip daisy-chain. Moi chip co 8-bit shift register (SR) +
    8-bit output register (QR). CLK rising shifts DATA pin vao SR[0];
    SR[7] out qua Q7' vao SR[0] cua chip sau. LOAD rising copies SR->QR.
    """

    def __init__(self, n_chips: int):
        self.n_chips = n_chips
        self.sr = [0] * n_chips   # shift registers, bit 0 = last shifted in
        self.qr = [0] * n_chips   # output registers
        self._data_fp: FakePin | None = None
        self._clock_fp: FakePin | None = None
        self._load_fp: FakePin | None = None
        self._last_clk = False
        self._last_load = False

    def attach(self, data_fp, clock_fp, load_fp):
        self._data_fp = data_fp
        self._clock_fp = clock_fp
        self._load_fp = load_fp


def _install_fake_gpio(n_chips: int):
    """Patch OutputDevice va cai FakeChain. Tra (chain, restore_fn)."""
    import modules.led_7_segment.hc595_display as hc
    chain = FakeChain(n_chips)
    pins: dict[int, FakePin] = {}

    def factory(pin, initial_value=False):
        fp = FakePin(pin, initial_value=initial_value)
        pins[pin] = fp
        return fp

    original_device = hc.OutputDevice
    original_avail = hc._GPIOZERO_AVAILABLE

    # Wrap factory de tu mo phong chain tu hoat dong GPIO cua driver.
    # Driver shift byte bang cach: data.on/off + clock.on/off (rising).
    # Ta override FakePin.on/off de re-compute sau moi thay doi clock.

    def on_with_chain(self):
        was_low = self.state is False
        self.state = True
        self.value = True
        self.history.append(True)
        if self is chain._clock_fp and was_low:
            # Rising edge of CLK -> shift DATA into chain
            data_bit = 1 if (chain._data_fp and chain._data_fp.state) else 0
            # Shift through chain: chip[0] is nearest Pi. DATA -> chip[0] SR[0]
            # chip[0] SR[7] -> chip[1] SR[0], etc.
            carry = data_bit
            for i in range(chain.n_chips):
                sr = chain.sr[i]
                new_out = (sr >> 7) & 1
                sr = ((sr << 1) & 0xFF) | carry
                chain.sr[i] = sr
                carry = new_out
        if self is chain._load_fp and was_low:
            # Rising edge of LOAD -> copy SR to QR
            chain.qr = list(chain.sr)

    def off_with_chain(self):
        self.state = False
        self.value = False
        self.history.append(False)

    FakePin.on = on_with_chain
    FakePin.off = off_with_chain

    hc.OutputDevice = factory
    hc._GPIOZERO_AVAILABLE = True

    def restore():
        hc.OutputDevice = original_device
        hc._GPIOZERO_AVAILABLE = original_avail

    return chain, pins, restore


# ---------- Init validation ----------

def test_init_validates():
    bad = [
        {"data_pin": "5"},
        {"data_pin": True},
        {"clock_pin": -1},
        {"load_pin": 999},
        {"data_pin": 5, "clock_pin": 5},   # duplicate
        {"data_pin": 5, "load_pin": 5},
        {"clock_pin": 6, "load_pin": 6},
        {"num_digits": 0},
        {"num_digits": -1},
        {"num_digits": 100},
        {"num_digits": "4"},
        {"num_digits": True},
        {"retry_count": -1},
        {"retry_count": 1.5},
        {"max_consecutive_failures": 0},
        {"max_consecutive_failures": -5},
    ]
    for case in bad:
        try:
            HC595Display(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_init_validates")


def test_init_accepts_variable_digits():
    for n in (1, 2, 4, 8, 16):
        d = HC595Display(num_digits=n)
        assert d.num_digits == n
        assert len(d._digits) == n
        d.cleanup()
    print("[PASS] test_init_accepts_variable_digits")


# ---------- Method robustness ----------

def test_methods_never_raise_on_bad_input():
    d = HC595Display(num_digits=4)
    for val in (None, float("nan"), float("inf"), "abc", [], {}, object(),
                99999, -99999, 10**20, True, False, 0):
        assert d.show_number(val) in (True, False)
        assert d.show_hex(val) in (True, False)
        assert d.show_text(val) in (True, False)

    assert d.write_segments(None) is False
    assert d.write_segments("abc") is False
    assert d.write_segments([1, "x"]) is False
    assert d.write_segments([999, -999]) in (True, False)
    assert d.write_segments([1], pos="bad") is False
    assert d.write_segments([], pos=0) is True
    assert d.write_segments([0xFF] * 100, pos=0) in (True, False)
    assert d.write_segments([0], pos=99) in (True, False)
    d.cleanup()
    print("[PASS] test_methods_never_raise_on_bad_input")


def test_stub_mode_buffer_updates():
    d = HC595Display(num_digits=4)
    d.show_number(42)  # 4 digit width -> "  42"
    assert d._digits == [BLANK, BLANK, SEGMENTS_DIGIT[4], SEGMENTS_DIGIT[2]]

    d.show_number(1234)
    assert d._digits == [SEGMENTS_DIGIT[1], SEGMENTS_DIGIT[2],
                         SEGMENTS_DIGIT[3], SEGMENTS_DIGIT[4]]

    d.show_number(99999)   # overflow -> all dashes
    assert d._digits == [DASH, DASH, DASH, DASH]

    d.clear()
    assert d._digits == [BLANK, BLANK, BLANK, BLANK]
    d.cleanup()
    print("[PASS] test_stub_mode_buffer_updates")


def test_cleanup_idempotent():
    d = HC595Display(num_digits=4)
    d.cleanup()
    d.cleanup()
    assert d.show_number(5) is False
    print("[PASS] test_cleanup_idempotent")


def test_context_manager():
    with HC595Display(num_digits=4) as d:
        d.show_number(42)
    assert d._closed is True
    assert d.show_number(1) is False
    print("[PASS] test_context_manager")


def test_context_manager_on_exception():
    try:
        with HC595Display(num_digits=4) as d:
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert d._closed is True
    print("[PASS] test_context_manager_on_exception")


def test_concurrent_writes():
    d = HC595Display(num_digits=4)
    errors = []

    def worker(tid):
        try:
            for i in range(50):
                d.show_number((i + tid * 100) % 10000)
                d.clear()
        except Exception as e:
            errors.append((tid, e))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
    for t in threads: t.start()
    for t in threads: t.join(timeout=10)
    d.cleanup()
    assert not errors, f"errors: {errors}"
    print("[PASS] test_concurrent_writes")


# ---------- Protocol tests with FakeChain ----------

def _attach_chain(chain, pins, data_pin, clock_pin, load_pin):
    chain._data_fp = pins[data_pin]
    chain._clock_fp = pins[clock_pin]
    chain._load_fp = pins[load_pin]


def test_protocol_shift_msb_first_4digit_chain():
    """Goi show_number(1234) -> QR chip cho phai khop segment cua 4 digit."""
    chain, pins, restore = _install_fake_gpio(n_chips=4)
    try:
        d = HC595Display(data_pin=5, clock_pin=6, load_pin=13, num_digits=4)
        _attach_chain(chain, pins, 5, 6, 13)
        d.show_number(1234)
        # After push: QR[0] = leftmost digit (chip gan Pi) = '1'
        #             QR[3] = rightmost digit (chip xa Pi) = '4'
        assert chain.qr[0] == SEGMENTS_DIGIT[1], \
            f"chip0 expected seg(1)=0x{SEGMENTS_DIGIT[1]:02X}, got 0x{chain.qr[0]:02X}"
        assert chain.qr[1] == SEGMENTS_DIGIT[2]
        assert chain.qr[2] == SEGMENTS_DIGIT[3]
        assert chain.qr[3] == SEGMENTS_DIGIT[4], \
            f"chip3 expected seg(4)=0x{SEGMENTS_DIGIT[4]:02X}, got 0x{chain.qr[3]:02X}"
        d.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_shift_msb_first_4digit_chain")


def test_protocol_reverse_order():
    """reverse_order=True -> chip 0 = rightmost digit."""
    chain, pins, restore = _install_fake_gpio(n_chips=4)
    try:
        d = HC595Display(num_digits=4, reverse_order=True)
        _attach_chain(chain, pins, d.data_pin, d.clock_pin, d.load_pin)
        d.show_number(1234)
        # With reverse: chip 0 gets rightmost ('4'), chip 3 gets leftmost ('1')
        assert chain.qr[0] == SEGMENTS_DIGIT[4]
        assert chain.qr[3] == SEGMENTS_DIGIT[1]
        d.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_reverse_order")


def test_protocol_common_anode_inverts_segments():
    """CA mode: byte gui xuong la ~byte thuong."""
    chain, pins, restore = _install_fake_gpio(n_chips=4)
    try:
        d = HC595Display(num_digits=4, common_anode=True)
        _attach_chain(chain, pins, d.data_pin, d.clock_pin, d.load_pin)
        d.show_number(8)    # "   8" -> [BLANK, BLANK, BLANK, SEG[8]]
        # CC encoding: BLANK=0x00, SEG[8]=0x7F
        # CA output should be inverted: BLANK -> 0xFF, SEG[8] -> 0x80
        expected = [0xFF, 0xFF, 0xFF, (~SEGMENTS_DIGIT[8]) & 0xFF]
        assert chain.qr == expected, \
            f"CA invert wrong: expected {[hex(x) for x in expected]}, " \
            f"got {[hex(x) for x in chain.qr]}"
        d.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_common_anode_inverts_segments")


def test_protocol_push_on_every_write():
    """Moi show_number phai shift + pulse LOAD (QR update)."""
    chain, pins, restore = _install_fake_gpio(n_chips=4)
    try:
        d = HC595Display(num_digits=4)
        _attach_chain(chain, pins, d.data_pin, d.clock_pin, d.load_pin)
        d.show_number(1)
        first_qr = list(chain.qr)
        d.show_number(2)
        second_qr = list(chain.qr)
        assert first_qr != second_qr, "QR should change between writes"
        d.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_push_on_every_write")


def test_protocol_2_digit_simple_case():
    """2 digit total: show_number(42) -> chip 0 = '4', chip 1 = '2'."""
    chain, pins, restore = _install_fake_gpio(n_chips=2)
    try:
        d = HC595Display(num_digits=2)
        _attach_chain(chain, pins, d.data_pin, d.clock_pin, d.load_pin)
        d.show_number(42)
        assert chain.qr[0] == SEGMENTS_DIGIT[4]
        assert chain.qr[1] == SEGMENTS_DIGIT[2]
        d.cleanup()
    finally:
        restore()
    print("[PASS] test_protocol_2_digit_simple_case")


def test_protocol_cleanup_blanks_display():
    """cleanup() phai shift 0x00 toan bo + load (tat LED) truoc khi close."""
    chain, pins, restore = _install_fake_gpio(n_chips=4)
    try:
        d = HC595Display(num_digits=4)
        _attach_chain(chain, pins, d.data_pin, d.clock_pin, d.load_pin)
        d.show_number(8888)
        assert all(q != 0 for q in chain.qr)
        d.cleanup()
        # Sau cleanup, QR phai la all zero (LED tat)
        assert chain.qr == [0, 0, 0, 0], f"expected blank, got {chain.qr}"
    finally:
        restore()
    print("[PASS] test_protocol_cleanup_blanks_display")


# ---------- Fault injection ----------

def test_auto_degrade_on_write_failures():
    """Write loi lien tuc -> auto-degrade sau N lan."""
    chain, pins, restore = _install_fake_gpio(n_chips=4)
    try:
        d = HC595Display(num_digits=4, retry_count=0,
                         max_consecutive_failures=3)

        def bad_push():
            raise RuntimeError("simulated bus error")

        d._push_buffer_to_hardware = bad_push

        for _ in range(3):
            assert d.show_number(1) is False
        assert d._available is False, "should have degraded"

        # Sau degrade, writes van return False nhanh, khong spam error
        assert d.show_number(2) is False
        d.cleanup()
    finally:
        restore()
    print("[PASS] test_auto_degrade_on_write_failures")


def test_recovery_resets_failure_counter():
    chain, pins, restore = _install_fake_gpio(n_chips=4)
    try:
        d = HC595Display(num_digits=4, retry_count=0,
                         max_consecutive_failures=5)
        d._fail_count = 3
        d.show_number(1)   # successful push
        assert d._fail_count == 0, "success should reset counter"
        d.cleanup()
    finally:
        restore()
    print("[PASS] test_recovery_resets_failure_counter")


def test_pin_in_use_handled_gracefully():
    import modules.led_7_segment.hc595_display as hc
    orig_dev = hc.OutputDevice
    orig_avail = hc._GPIOZERO_AVAILABLE
    orig_exc = hc.GPIOPinInUse

    class _PinError(Exception):
        pass

    call = [0]

    def raising_device(pin, initial_value=False):
        call[0] += 1
        if call[0] == 2:
            raise _PinError("pin in use")
        return FakePin(pin, initial_value)

    hc.OutputDevice = raising_device
    hc.GPIOPinInUse = _PinError
    hc._GPIOZERO_AVAILABLE = True
    try:
        d = HC595Display(num_digits=4)   # must not raise
        assert d._available is False
        d.cleanup()
    finally:
        hc.OutputDevice = orig_dev
        hc.GPIOPinInUse = orig_exc
        hc._GPIOZERO_AVAILABLE = orig_avail
    print("[PASS] test_pin_in_use_handled_gracefully")


# ---------- Runner ----------

if __name__ == "__main__":
    print("=== HC595 Daisy-Chain Tests ===")
    test_init_validates()
    test_init_accepts_variable_digits()
    test_methods_never_raise_on_bad_input()
    test_stub_mode_buffer_updates()
    test_cleanup_idempotent()
    test_context_manager()
    test_context_manager_on_exception()
    test_concurrent_writes()
    test_protocol_shift_msb_first_4digit_chain()
    test_protocol_reverse_order()
    test_protocol_common_anode_inverts_segments()
    test_protocol_push_on_every_write()
    test_protocol_2_digit_simple_case()
    test_protocol_cleanup_blanks_display()
    test_auto_degrade_on_write_failures()
    test_recovery_resets_failure_counter()
    test_pin_in_use_handled_gracefully()
    print("\n=== All HC595 tests passed ===")
