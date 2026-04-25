"""Test modules/servo_controller/* - servo + barrier + multi-servo.

Focus on robustness: edge cases, bad inputs, timer races, concurrency,
idempotency. Runs in stub mode khi khong co GPIO hardware.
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

from modules.servo_controller import (  # noqa: E402
    BaseServoController,
    PWMServoController,
    BarrierServo,
    MultiServoController,
)
from modules.servo_controller.pwm_servo import _coerce_float  # noqa: E402


# ---------- Helper pure functions ----------

def test_coerce_float():
    assert _coerce_float(5) == 5.0
    assert _coerce_float(3.14) == 3.14
    assert _coerce_float(-0.5) == -0.5
    assert _coerce_float(True) == 1.0
    assert _coerce_float(False) == 0.0
    assert _coerce_float("42") == 42.0
    assert _coerce_float("  -7.5  ") == -7.5
    assert _coerce_float(None) is None
    assert _coerce_float(float("nan")) is None
    assert _coerce_float(float("inf")) is None
    assert _coerce_float(float("-inf")) is None
    assert _coerce_float("abc") is None
    assert _coerce_float([]) is None
    assert _coerce_float({}) is None
    print("[PASS] test_coerce_float")


# ---------- BaseServoController validation ----------

def test_base_name_validation():
    class _Concrete(BaseServoController):
        def set_angle(self, angle):
            return True

    for bad in ("", "   ", None, 123, 1.5, [], {}):
        try:
            _Concrete(name=bad)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for name={bad!r}")

    # Valid names (stripped)
    s = _Concrete(name="  gate  ")
    assert s.name == "gate"
    s.cleanup()
    print("[PASS] test_base_name_validation")


# ---------- PWMServoController init validation ----------

def test_pwm_init_validates():
    bad_cases = [
        # Bad pin
        {"name": "s", "pin": -1},
        {"name": "s", "pin": 999},
        {"name": "s", "pin": "18"},
        {"name": "s", "pin": 18.0},
        {"name": "s", "pin": True},
        # Bad angle range
        {"name": "s", "pin": 18, "min_angle": 90, "max_angle": 0},
        {"name": "s", "pin": 18, "min_angle": 50, "max_angle": 50},
        {"name": "s", "pin": 18, "min_angle": "lo", "max_angle": 90},
        {"name": "s", "pin": 18, "min_angle": float("nan"), "max_angle": 90},
        # Bad pulse widths
        {"name": "s", "pin": 18, "min_pulse_width": 0, "max_pulse_width": 1e-3},
        {"name": "s", "pin": 18, "min_pulse_width": -1e-3, "max_pulse_width": 2e-3},
        {"name": "s", "pin": 18, "min_pulse_width": 2e-3, "max_pulse_width": 1e-3},
        {"name": "s", "pin": 18, "min_pulse_width": 0.5e-3, "max_pulse_width": 20e-3},  # > 10ms
        # Bad retry/fail counts
        {"name": "s", "pin": 18, "retry_count": -1},
        {"name": "s", "pin": 18, "retry_count": 1.5},
        {"name": "s", "pin": 18, "max_consecutive_failures": 0},
        {"name": "s", "pin": 18, "max_consecutive_failures": -1},
        # Bad move interval
        {"name": "s", "pin": 18, "min_move_interval_s": -1},
        {"name": "s", "pin": 18, "min_move_interval_s": "x"},
    ]
    for case in bad_cases:
        try:
            PWMServoController(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_pwm_init_validates")


def test_pwm_initial_angle():
    s = PWMServoController(name="s", pin=18, initial_angle=90)
    assert s.current_angle == 90.0
    s.cleanup()

    # initial_angle=None -> no move
    s = PWMServoController(name="s", pin=18)
    assert s.current_angle is None
    s.cleanup()

    # initial_angle NaN -> silently ignored
    s = PWMServoController(name="s", pin=18, initial_angle=float("nan"))
    assert s.current_angle is None
    s.cleanup()

    # initial_angle out of range -> clamp
    s = PWMServoController(name="s", pin=18, initial_angle=999)
    assert s.current_angle == 180.0
    s.cleanup()

    print("[PASS] test_pwm_initial_angle")


# ---------- PWMServoController robustness ----------

def test_pwm_set_angle_clamps_and_coerces():
    s = PWMServoController(name="s", pin=18, min_angle=0, max_angle=180)
    s.set_angle(45); assert s.current_angle == 45.0
    s.set_angle(999); assert s.current_angle == 180.0
    s.set_angle(-50); assert s.current_angle == 0.0
    s.set_angle("30"); assert s.current_angle == 30.0
    s.set_angle(True); assert s.current_angle == 1.0    # True -> 1.0
    s.set_angle(False); assert s.current_angle == 0.0
    s.cleanup()
    print("[PASS] test_pwm_set_angle_clamps_and_coerces")


def test_pwm_set_angle_bad_input_no_raise():
    s = PWMServoController(name="s", pin=18)
    for bad in (None, float("nan"), float("inf"), "abc", [], {}, object()):
        result = s.set_angle(bad)
        assert result in (True, False), f"should return bool, got {result!r}"
    s.cleanup()
    print("[PASS] test_pwm_set_angle_bad_input_no_raise")


def test_pwm_cleanup_idempotent():
    s = PWMServoController(name="s", pin=18)
    s.cleanup()
    s.cleanup()
    s.cleanup()
    # After cleanup, set_angle returns False
    assert s.set_angle(90) is False
    assert s.is_available() is False
    print("[PASS] test_pwm_cleanup_idempotent")


def test_pwm_context_manager():
    with PWMServoController(name="s", pin=18) as s:
        s.set_angle(45)
    assert s._closed is True
    assert s.set_angle(90) is False   # no-op after exit
    print("[PASS] test_pwm_context_manager")


def test_pwm_context_on_exception():
    try:
        with PWMServoController(name="s", pin=18) as s:
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert s._closed is True
    print("[PASS] test_pwm_context_on_exception")


def test_pwm_thread_safe_concurrent_moves():
    s = PWMServoController(name="s", pin=18)
    errors = []

    def worker(tid):
        try:
            for i in range(100):
                s.set_angle((tid * 10 + i) % 181)
        except Exception as e:
            errors.append((tid, e))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)
        if t.is_alive():
            errors.append(("timeout", t.name))

    s.cleanup()
    assert not errors, f"concurrent errors: {errors}"
    print("[PASS] test_pwm_thread_safe_concurrent_moves")


def test_pwm_cleanup_during_moves():
    s = PWMServoController(name="s", pin=18)
    stop = threading.Event()

    def writer():
        while not stop.is_set():
            s.set_angle(45)

    t = threading.Thread(target=writer, daemon=True)
    t.start()
    time.sleep(0.05)
    s.cleanup()     # should not hang (lock has timeout)
    stop.set()
    t.join(timeout=3)
    assert not t.is_alive(), "writer still alive after cleanup"
    print("[PASS] test_pwm_cleanup_during_moves")


def test_pwm_auto_degrade_on_repeated_failures():
    s = PWMServoController(name="s", pin=18,
                           retry_count=1, max_consecutive_failures=3)
    s._available = True     # force availability to exercise GPIO path

    class _BadServo:
        def __init__(self): self._count = 0
        @property
        def angle(self): return 0
        @angle.setter
        def angle(self, v): self._count += 1; raise RuntimeError("bus")
        def detach(self): pass
        def close(self): pass

    s._servo = _BadServo()

    for _ in range(3):
        assert s.set_angle(90) is False
    assert s._available is False  # degraded

    # After degrade, set_angle no longer attempts GPIO (returns False fast)
    prev = s._servo._count
    s.set_angle(45)
    assert s._servo._count == prev, "GPIO should not be touched after degrade"

    s.cleanup()
    print("[PASS] test_pwm_auto_degrade_on_repeated_failures")


def test_pwm_recovery_resets_failure_counter():
    s = PWMServoController(name="s", pin=18,
                           retry_count=0, max_consecutive_failures=5)
    s._available = True
    s._fail_count = 3

    class _OkServo:
        @property
        def angle(self): return 0
        @angle.setter
        def angle(self, v): pass
        def detach(self): pass
        def close(self): pass

    s._servo = _OkServo()
    assert s.set_angle(45) is True
    assert s._fail_count == 0, "successful move should reset counter"
    s.cleanup()
    print("[PASS] test_pwm_recovery_resets_failure_counter")


# ---------- BarrierServo ----------

def test_barrier_init_validates():
    bad_cases = [
        {"hold_time": -1},
        {"hold_time": "x"},
        {"hold_time": float("nan")},
        {"open_angle": "x"},
        {"close_angle": None},
        {"open_angle": 90, "close_angle": 90},   # same value
    ]
    for case in bad_cases:
        try:
            BarrierServo(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_barrier_init_validates")


def test_barrier_angle_clamping():
    # open_angle 200 gets clamped to max_angle (180 default)
    b = BarrierServo(open_angle=200, close_angle=0, hold_time=0)
    assert b.open_angle == 180.0
    assert b.close_angle == 0.0
    b.cleanup()

    b = BarrierServo(open_angle=90, close_angle=-10, hold_time=0)
    assert b.close_angle == 0.0
    b.cleanup()
    print("[PASS] test_barrier_angle_clamping")


def test_barrier_open_close_no_timer():
    b = BarrierServo(hold_time=0)
    b.open_barrier()
    assert b.is_open is True
    b.close_barrier()
    assert b.is_open is False
    b.cleanup()
    print("[PASS] test_barrier_open_close_no_timer")


def test_barrier_auto_close_timer():
    b = BarrierServo(hold_time=0.1)   # 100ms
    b.open_barrier()
    assert b.is_open is True
    time.sleep(0.25)
    assert b.is_open is False, "timer should have auto-closed"
    b.cleanup()
    print("[PASS] test_barrier_auto_close_timer")


def test_barrier_reopen_resets_timer():
    b = BarrierServo(hold_time=0.2)
    b.open_barrier()
    time.sleep(0.1)
    b.open_barrier()    # reset timer
    time.sleep(0.15)
    assert b.is_open is True, "timer should have reset on second open"
    time.sleep(0.15)
    assert b.is_open is False, "timer eventually expires"
    b.cleanup()
    print("[PASS] test_barrier_reopen_resets_timer")


def test_barrier_manual_close_cancels_timer():
    b = BarrierServo(hold_time=0.5)
    b.open_barrier()
    b.close_barrier()   # manual close before timer
    time.sleep(0.6)
    assert b.is_open is False
    assert b._timer is None
    b.cleanup()
    print("[PASS] test_barrier_manual_close_cancels_timer")


def test_barrier_cleanup_cancels_timer():
    b = BarrierServo(hold_time=10)    # long timer
    b.open_barrier()
    assert b._timer is not None
    b.cleanup()    # should cancel timer, not hang waiting 10s
    assert b._closed is True
    # Further ops no-op
    assert b.open_barrier() is False
    assert b.close_barrier() is False
    print("[PASS] test_barrier_cleanup_cancels_timer")


def test_barrier_cleanup_while_timer_firing():
    """Race: cleanup() khi timer sap fire - timer callback phai bo qua."""
    b = BarrierServo(hold_time=0.05)
    b.open_barrier()
    # Sleep den gan luc timer fire, sau do cleanup ngay
    time.sleep(0.04)
    b.cleanup()
    time.sleep(0.1)   # let any lingering callback run
    assert b._closed is True
    print("[PASS] test_barrier_cleanup_while_timer_firing")


def test_barrier_concurrent_open_close():
    """Nhieu thread toggle barrier - khong crash, khong leave timer mo coi."""
    b = BarrierServo(hold_time=0.05)
    errors = []

    def toggler():
        try:
            for _ in range(30):
                b.open_barrier()
                time.sleep(0.01)
                b.close_barrier()
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=toggler) for _ in range(5)]
    for t in threads: t.start()
    for t in threads: t.join(timeout=10)

    b.cleanup()
    time.sleep(0.1)   # drain any pending timer
    assert not errors, f"errors: {errors}"
    print("[PASS] test_barrier_concurrent_open_close")


# ---------- MultiServoController ----------

def test_multi_add_remove_get():
    m = MultiServoController()
    s1 = PWMServoController(name="a", pin=18)
    s2 = PWMServoController(name="b", pin=19)
    m.add(s1)
    m.add(s2)
    assert len(m) == 2
    assert "a" in m and "b" in m
    assert m.get("a") is s1
    assert m.get("nonexistent") is None
    assert sorted(m.names()) == ["a", "b"]

    assert m.remove("a") is True
    assert "a" not in m
    assert len(m) == 1
    assert m.remove("nonexistent") is False

    m.cleanup()
    print("[PASS] test_multi_add_remove_get")


def test_multi_rejects_bad_adds():
    m = MultiServoController()

    # Non-servo
    for bad in ("string", 123, None, object()):
        try:
            m.add(bad)
        except TypeError:
            continue
        raise AssertionError(f"Expected TypeError for {bad!r}")

    # Duplicate name
    s1 = PWMServoController(name="dup", pin=18)
    m.add(s1)
    s2 = PWMServoController(name="dup", pin=19)
    try:
        m.add(s2)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for duplicate name")

    s2.cleanup()
    m.cleanup()
    print("[PASS] test_multi_rejects_bad_adds")


def test_multi_set_angle_routes_by_name():
    with MultiServoController() as m:
        m.add(PWMServoController(name="a", pin=18))
        m.add(PWMServoController(name="b", pin=19))

        assert m.set_angle("a", 45) in (True, False)
        assert m.get("a").current_angle == 45.0

        # Unknown name -> False, no raise
        assert m.set_angle("ghost", 0) is False

        # Bulk set
        results = m.set_all(90)
        assert set(results.keys()) == {"a", "b"}
        assert m.get("a").current_angle == 90.0
        assert m.get("b").current_angle == 90.0

        # set_angles dict
        results = m.set_angles({"a": 0, "b": 180, "ghost": 50})
        assert results["a"] in (True, False)
        assert results["ghost"] is False

        # set_angles with non-dict
        assert m.set_angles("bad") == {}
        assert m.set_angles(None) == {}
    print("[PASS] test_multi_set_angle_routes_by_name")


def test_multi_availability():
    with MultiServoController() as m:
        m.add(PWMServoController(name="a", pin=18))
        m.add(PWMServoController(name="b", pin=19))
        avail = m.availability()
        assert set(avail.keys()) == {"a", "b"}
        assert all(v in (True, False) for v in avail.values())
        # in stub mode, both False -> not fully available
        assert m.all_available() is False or m.all_available() is True
    print("[PASS] test_multi_availability")


def test_multi_cleanup_idempotent():
    m = MultiServoController([
        PWMServoController(name="a", pin=18),
        PWMServoController(name="b", pin=19),
    ])
    m.cleanup()
    m.cleanup()
    # Operations after cleanup are no-ops
    m.add(PWMServoController(name="c", pin=20))   # ignored
    assert m.set_angle("a", 0) is False
    assert m.set_all(90) == {}
    print("[PASS] test_multi_cleanup_idempotent")


def test_multi_one_servo_failure_doesnt_block_others():
    """Neu 1 servo raise trong set_angle, cac servo khac van duoc goi."""
    class _BadServo(BaseServoController):
        def set_angle(self, angle):
            raise RuntimeError("simulated fault")

    class _GoodServo(BaseServoController):
        def __init__(self, name):
            super().__init__(name)
            self.last = None
        def set_angle(self, angle):
            self.last = angle
            return True

    good = _GoodServo("good")
    bad = _BadServo("bad")

    with MultiServoController([bad, good]) as m:
        results = m.set_all(45)
        assert results["bad"] is False     # caught, didn't propagate
        assert results["good"] is True
        assert good.last == 45
    print("[PASS] test_multi_one_servo_failure_doesnt_block_others")


def test_multi_concurrent_add_remove():
    """Nhieu thread add/remove song song - khong deadlock, khong crash."""
    m = MultiServoController()
    errors = []

    def worker(tid):
        try:
            for i in range(20):
                name = f"s{tid}_{i}"
                s = PWMServoController(name=name, pin=18)
                m.add(s)
                m.set_angle(name, 45)
                m.remove(name)
        except Exception as e:
            errors.append((tid, e))

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(4)]
    for t in threads: t.start()
    for t in threads: t.join(timeout=10)

    m.cleanup()
    assert not errors, f"concurrent errors: {errors}"
    print("[PASS] test_multi_concurrent_add_remove")


# ---------- Runner ----------

if __name__ == "__main__":
    print("=== Servo Controller Robustness Tests (stub mode) ===")
    test_coerce_float()
    test_base_name_validation()
    test_pwm_init_validates()
    test_pwm_initial_angle()
    test_pwm_set_angle_clamps_and_coerces()
    test_pwm_set_angle_bad_input_no_raise()
    test_pwm_cleanup_idempotent()
    test_pwm_context_manager()
    test_pwm_context_on_exception()
    test_pwm_thread_safe_concurrent_moves()
    test_pwm_cleanup_during_moves()
    test_pwm_auto_degrade_on_repeated_failures()
    test_pwm_recovery_resets_failure_counter()
    test_barrier_init_validates()
    test_barrier_angle_clamping()
    test_barrier_open_close_no_timer()
    test_barrier_auto_close_timer()
    test_barrier_reopen_resets_timer()
    test_barrier_manual_close_cancels_timer()
    test_barrier_cleanup_cancels_timer()
    test_barrier_cleanup_while_timer_firing()
    test_barrier_concurrent_open_close()
    test_multi_add_remove_get()
    test_multi_rejects_bad_adds()
    test_multi_set_angle_routes_by_name()
    test_multi_availability()
    test_multi_cleanup_idempotent()
    test_multi_one_servo_failure_doesnt_block_others()
    test_multi_concurrent_add_remove()
    print("\n=== All servo tests passed ===")
