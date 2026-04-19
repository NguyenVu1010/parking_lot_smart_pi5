"""Test modules/led_tm1637/tm1637_controller.py - TM1637 driver.

Focus on robustness: edge cases, bad inputs, concurrency, idempotency.
Runs in stub mode when no GPIO hardware is present.
"""

import logging
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.WARNING,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

from modules.led_7_segment.tm1637_display import (  # noqa: E402
    TM1637Display,
    _coerce_int, _encode_number, _segment_for_char,
    BLANK, DASH, SEGMENTS_DIGIT,
)
from modules.led_7_segment.dual_controller import DualTM1637Controller  # noqa: E402


# ---------- Pure-function tests (no GPIO) ----------

def test_coerce_int():
    assert _coerce_int(5) == 5
    assert _coerce_int(-3) == -3
    assert _coerce_int(3.9) == 3
    assert _coerce_int(True) == 1
    assert _coerce_int(False) == 0
    assert _coerce_int("42") == 42
    assert _coerce_int("  -7 ") == -7
    assert _coerce_int(None) is None
    assert _coerce_int(float("nan")) is None
    assert _coerce_int(float("inf")) is None
    assert _coerce_int(float("-inf")) is None
    assert _coerce_int("abc") is None
    assert _coerce_int([]) is None
    assert _coerce_int({}) is None
    assert _coerce_int("3.14") is None  # str(float) -> int() fails
    print("[PASS] test_coerce_int")


def test_encode_number_basic():
    # Normal case
    segs = _encode_number(42, 4)
    assert len(segs) == 4
    assert segs[0] == BLANK and segs[1] == BLANK
    assert segs[2] == SEGMENTS_DIGIT[4]
    assert segs[3] == SEGMENTS_DIGIT[2]

    # Leading zeros
    segs = _encode_number(42, 4, leading_zeros=True)
    assert segs[0] == SEGMENTS_DIGIT[0]
    assert segs[1] == SEGMENTS_DIGIT[0]

    # Zero
    segs = _encode_number(0, 4)
    assert segs[3] == SEGMENTS_DIGIT[0]

    # Exactly fits
    segs = _encode_number(9999, 4)
    assert all(s != DASH for s in segs)

    print("[PASS] test_encode_number_basic")


def test_encode_number_edge_cases():
    # None -> all dashes
    assert _encode_number(None, 4) == [DASH] * 4

    # Overflow positive
    assert _encode_number(10000, 4) == [DASH] * 4
    assert _encode_number(12345678, 4) == [DASH] * 4

    # Overflow negative (-1000 needs 5 positions in width 4: sign + 1000)
    assert _encode_number(-1000, 4) == [DASH] * 4

    # Negative that fits: " -15" when leading_zeros=False
    segs = _encode_number(-15, 4)
    assert segs[0] == BLANK
    assert segs[1] == DASH
    assert segs[2] == SEGMENTS_DIGIT[1]
    assert segs[3] == SEGMENTS_DIGIT[5]

    # Negative with leading zeros: "-015"
    segs = _encode_number(-15, 4, leading_zeros=True)
    assert segs[0] == DASH
    assert segs[1] == SEGMENTS_DIGIT[0]
    assert segs[2] == SEGMENTS_DIGIT[1]
    assert segs[3] == SEGMENTS_DIGIT[5]

    # Negative filling exactly: -123 in width 4 -> "-123"
    segs = _encode_number(-123, 4)
    assert segs[0] == DASH
    assert segs[1] == SEGMENTS_DIGIT[1]
    assert segs[2] == SEGMENTS_DIGIT[2]
    assert segs[3] == SEGMENTS_DIGIT[3]

    # Width zero -> empty
    assert _encode_number(5, 0) == []

    # Width 1 cannot fit negative
    assert _encode_number(-1, 1) == [DASH]

    # Width 1 fits single digit
    assert _encode_number(7, 1) == [SEGMENTS_DIGIT[7]]

    print("[PASS] test_encode_number_edge_cases")


def test_segment_for_char():
    assert _segment_for_char('0') == SEGMENTS_DIGIT[0]
    assert _segment_for_char('9') == SEGMENTS_DIGIT[9]
    assert _segment_for_char('A') != 0
    assert _segment_for_char('a') == _segment_for_char('A')  # case-insensitive fallback
    assert _segment_for_char(' ') == BLANK
    assert _segment_for_char('-') == DASH
    assert _segment_for_char('') == BLANK
    assert _segment_for_char('@') == BLANK  # unknown -> blank
    assert _segment_for_char('ABC') == _segment_for_char('A')  # multi-char: use first
    print("[PASS] test_segment_for_char")


# ---------- Init validation tests ----------

def test_init_validates_bad_pins():
    bad_cases = [
        {"clk_pin": -1, "dio_pin": 5},
        {"clk_pin": 5, "dio_pin": -1},
        {"clk_pin": 5, "dio_pin": 5},       # same pin
        {"clk_pin": 500, "dio_pin": 5},     # out of range
        {"clk_pin": "5", "dio_pin": 6},     # wrong type
        {"clk_pin": 5.0, "dio_pin": 6},     # float
        {"clk_pin": True, "dio_pin": 5},    # bool rejected
    ]
    for case in bad_cases:
        try:
            TM1637Display(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_init_validates_bad_pins")


def test_init_validates_other_args():
    # num_digits out of range
    for nd in (0, -1, 9, 100, "4", None):
        try:
            TM1637Display(clk_pin=23, dio_pin=24, num_digits=nd)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for num_digits={nd}")

    # bit_delay_us non-positive
    for delay in (0, -1, -0.5):
        try:
            TM1637Display(clk_pin=23, dio_pin=24, bit_delay_us=delay)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for bit_delay_us={delay}")

    # retry_count negative
    try:
        TM1637Display(clk_pin=23, dio_pin=24, retry_count=-1)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected rejection for retry_count=-1")

    print("[PASS] test_init_validates_other_args")


def test_init_clamps_brightness():
    d = TM1637Display(clk_pin=23, dio_pin=24, brightness=99)
    assert d.brightness == 7
    d.cleanup()

    d = TM1637Display(clk_pin=23, dio_pin=24, brightness=-5)
    assert d.brightness == 0
    d.cleanup()

    d = TM1637Display(clk_pin=23, dio_pin=24, brightness="bad")
    assert d.brightness == 3  # default when un-parseable
    d.cleanup()

    print("[PASS] test_init_clamps_brightness")


# ---------- Method robustness tests (stub mode) ----------

def test_methods_never_raise_on_bad_input():
    d = TM1637Display(clk_pin=23, dio_pin=24)

    # All should return False/tuple without raising - none should crash.
    for val in (None, float("nan"), float("inf"), "abc", [], {}, object(),
                99999, -99999, 10**20, True, False, 0, -0):
        assert d.show_number(val) in (True, False)
        assert d.show_hex(val) in (True, False)
        assert d.show_text(val) in (True, False)

    # show_time with bad inputs
    for h, m in [(None, 30), (12, None), (float("nan"), 1), (25, 70),
                 (-1, 0), ("abc", "def"), (12, 60)]:
        assert d.show_time(h, m) in (True, False)

    # write_segments with bad inputs
    assert d.write_segments(None) is False
    assert d.write_segments("abc") is False          # chars not int-convertible
    assert d.write_segments([1, 2, "x"]) is False
    assert d.write_segments([999, -999]) in (True, False)  # auto-masked to 0xFF
    assert d.write_segments([1], pos="bad") is False
    assert d.write_segments([], pos=0) is True
    assert d.write_segments([0xFF] * 100, pos=0) in (True, False)  # truncates
    assert d.write_segments([0], pos=99) in (True, False)  # pos clamped

    # set_brightness with bad values
    assert d.set_brightness("bad") in (True, False)
    assert d.set_brightness(-99) in (True, False)
    assert d.set_brightness(None) in (True, False)

    d.cleanup()
    print("[PASS] test_methods_never_raise_on_bad_input")


def test_cleanup_idempotent():
    d = TM1637Display(clk_pin=23, dio_pin=24)
    d.cleanup()
    d.cleanup()   # second call - no error
    d.cleanup()   # third call - no error
    # Methods after cleanup should become no-ops, not raise
    assert d.show_number(5) is False
    assert d.clear() is False
    assert d.set_brightness(3) is False
    assert d.is_available() is False
    print("[PASS] test_cleanup_idempotent")


def test_context_manager():
    with TM1637Display(clk_pin=23, dio_pin=24) as d:
        d.show_number(42)
    # After exit, closed
    assert d._closed is True
    # Further calls no-op
    assert d.show_number(1) is False
    print("[PASS] test_context_manager")


def test_context_manager_on_exception():
    try:
        with TM1637Display(clk_pin=23, dio_pin=24) as d:
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert d._closed is True  # cleanup ran despite exception
    print("[PASS] test_context_manager_on_exception")


def test_thread_safety_concurrent_writes():
    """Many threads hammering show_number should not crash or deadlock."""
    d = TM1637Display(clk_pin=23, dio_pin=24)

    errors = []

    def worker(tid):
        try:
            for i in range(50):
                d.show_number(i + tid * 100)
                d.clear()
                d.set_brightness(i % 8)
        except Exception as e:
            errors.append((tid, e))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
        if t.is_alive():
            errors.append(("timeout", t.name))

    d.cleanup()
    assert not errors, f"Concurrent writes errored: {errors}"
    print("[PASS] test_thread_safety_concurrent_writes")


def test_cleanup_during_activity():
    """cleanup() called while another thread is writing should not hang."""
    d = TM1637Display(clk_pin=23, dio_pin=24)

    stop = threading.Event()

    def writer():
        while not stop.is_set():
            d.show_number(7)

    t = threading.Thread(target=writer, daemon=True)
    t.start()
    time.sleep(0.1)
    d.cleanup()           # should complete - lock has timeout
    stop.set()
    t.join(timeout=3)
    assert not t.is_alive(), "writer thread did not exit"
    print("[PASS] test_cleanup_during_activity")


# ---------- Dual-controller tests ----------

def test_dual_init_rejects_pin_reuse():
    cases = [
        {"clk_a": 23, "dio_a": 24, "clk_b": 23, "dio_b": 25},  # CLK reused
        {"clk_a": 23, "dio_a": 24, "clk_b": 25, "dio_b": 24},  # DIO reused
        {"clk_a": 23, "dio_a": 23, "clk_b": 24, "dio_b": 25},  # A self-conflict
    ]
    for case in cases:
        try:
            DualTM1637Controller(**case)
        except ValueError:
            continue
        raise AssertionError(f"Expected ValueError for {case}")
    print("[PASS] test_dual_init_rejects_pin_reuse")


def test_dual_basic_ops():
    ctrl = DualTM1637Controller(clk_a=23, dio_a=24, clk_b=16, dio_b=20)

    assert isinstance(ctrl.show_pair(42, 7), tuple)
    assert isinstance(ctrl.show_wide(12345678), tuple)
    assert isinstance(ctrl.show_wide(-42), tuple)
    assert isinstance(ctrl.show_wide(None), tuple)
    assert isinstance(ctrl.show_wide(float("nan")), tuple)
    assert isinstance(ctrl.show_wide(10**20), tuple)   # overflow

    assert ctrl.show_on_a(5) in (True, False)
    assert ctrl.show_on_b(5) in (True, False)
    ctrl.set_brightness(5)
    ctrl.clear()
    ctrl.cleanup()
    ctrl.cleanup()  # idempotent

    print("[PASS] test_dual_basic_ops")


def test_dual_context_manager():
    with DualTM1637Controller(clk_a=23, dio_a=24, clk_b=16, dio_b=20) as c:
        c.show_pair(1, 2)
    # No assertion on _closed - dual has no such flag, but sub-displays should be closed
    assert c.display_a._closed is True
    assert c.display_b._closed is True
    print("[PASS] test_dual_context_manager")


# ---------- Injected fault tests ----------

def test_write_retry_and_auto_degrade():
    """Simulate repeated raw-write failures and verify auto-degrade kicks in."""
    d = TM1637Display(clk_pin=23, dio_pin=24,
                      retry_count=1, max_consecutive_failures=3)
    # Force available path so _run_with_retry tries to call the function
    d._available = True

    call_count = [0]

    def always_fail():
        call_count[0] += 1
        raise RuntimeError("simulated bus error")

    for _ in range(3):
        ok = d._run_with_retry(always_fail)
        assert ok is False

    # After max failures reached, driver should have auto-degraded
    assert d._available is False, "driver should have degraded to unavailable"

    # Subsequent calls return False immediately (no more GPIO attempts)
    prev_calls = call_count[0]
    d._run_with_retry(always_fail)
    assert call_count[0] == prev_calls, "should not attempt after degrade"

    d.cleanup()
    print("[PASS] test_write_retry_and_auto_degrade")


def test_recovery_resets_failure_counter():
    d = TM1637Display(clk_pin=23, dio_pin=24,
                      retry_count=0, max_consecutive_failures=5)
    d._available = True

    d._fail_count = 2

    def success():
        pass

    d._run_with_retry(success)
    assert d._fail_count == 0, "successful write should reset failure counter"

    d.cleanup()
    print("[PASS] test_recovery_resets_failure_counter")


# ---------- Runner ----------

if __name__ == "__main__":
    print("=== TM1637 Robustness Tests (stub mode) ===")
    test_coerce_int()
    test_encode_number_basic()
    test_encode_number_edge_cases()
    test_segment_for_char()
    test_init_validates_bad_pins()
    test_init_validates_other_args()
    test_init_clamps_brightness()
    test_methods_never_raise_on_bad_input()
    test_cleanup_idempotent()
    test_context_manager()
    test_context_manager_on_exception()
    test_thread_safety_concurrent_writes()
    test_cleanup_during_activity()
    test_dual_init_rejects_pin_reuse()
    test_dual_basic_ops()
    test_dual_context_manager()
    test_write_retry_and_auto_degrade()
    test_recovery_resets_failure_counter()
    print("\n=== All TM1637 tests passed ===")
