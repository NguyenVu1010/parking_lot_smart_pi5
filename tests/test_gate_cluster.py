"""Test modules/gate_cluster/* - servo + IR + 2 LED cluster.

Chay trong stub mode (gpiozero khong co pin factory).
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

from modules.gate_cluster import (  # noqa: E402
    BaseGateCluster, GateCluster, IRSensor, StatusLED,
    MultiGateController, STATE_OPEN, STATE_CLOSED,
)


# ---------- BaseGateCluster validation ----------

def test_base_name_validation():
    class _Concrete(BaseGateCluster):
        def open(self): return True
        def close(self): return True
        def is_obstacle(self): return False

    for bad in ("", "   ", None, 123, 1.5, [], {}):
        try:
            _Concrete(name=bad)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for name={bad!r}")

    c = _Concrete(name="  gate  ")
    assert c.name == "gate"   # stripped
    c.cleanup()
    print("[PASS] test_base_name_validation")


# ---------- IRSensor validation ----------

def test_ir_sensor_init_validates():
    bad = [
        {"pin": -1},
        {"pin": 999},
        {"pin": "17"},
        {"pin": True},
        {"pin": 17, "bounce_time": -1},
        {"pin": 17, "bounce_time": "abc"},
    ]
    for case in bad:
        try:
            IRSensor(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_ir_sensor_init_validates")


def test_ir_sensor_stub_mode():
    s = IRSensor(pin=17)
    assert s.is_triggered() is False
    assert s.when_triggered(lambda: None) in (True, False)
    s.cleanup()
    s.cleanup()   # idempotent
    print("[PASS] test_ir_sensor_stub_mode")


# ---------- StatusLED validation ----------

def test_status_led_init_validates():
    bad = [
        {"red_pin": -1, "green_pin": 23},
        {"red_pin": 22, "green_pin": 999},
        {"red_pin": "22", "green_pin": 23},
        {"red_pin": True, "green_pin": 23},
        {"red_pin": 22, "green_pin": 22},   # same pin
    ]
    for case in bad:
        try:
            StatusLED(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_status_led_init_validates")


def test_status_led_stub_ops_never_raise():
    led = StatusLED(red_pin=22, green_pin=23)
    for fn in (led.show_open, led.show_closed, led.show_warning, led.off):
        result = fn()
        assert result in (True, False)
    led.cleanup()
    led.cleanup()   # idempotent
    print("[PASS] test_status_led_stub_ops_never_raise")


# ---------- GateCluster validation ----------

def test_gate_cluster_init_validates():
    bad = [
        # Pin trung
        {"name": "g", "servo_pin": 18, "ir_pin": 18,
         "red_led_pin": 22, "green_led_pin": 23},
        {"name": "g", "servo_pin": 18, "ir_pin": 17,
         "red_led_pin": 17, "green_led_pin": 23},
        # Name sai
        {"name": "", "servo_pin": 18, "ir_pin": 17,
         "red_led_pin": 22, "green_led_pin": 23},
    ]
    for case in bad:
        try:
            GateCluster(**case)
        except (TypeError, ValueError):
            continue
        raise AssertionError(f"Expected rejection for {case}")
    print("[PASS] test_gate_cluster_init_validates")


def test_gate_cluster_initial_state():
    g = GateCluster(name="g1",
                    servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23)
    assert g.state == STATE_CLOSED
    assert g.name == "g1"
    g.cleanup()
    print("[PASS] test_gate_cluster_initial_state")


def test_gate_cluster_open_close_state():
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23,
                    hold_time=0)   # no auto-close
    g.open()
    assert g.state == STATE_OPEN
    g.close()
    assert g.state == STATE_CLOSED
    g.toggle()
    assert g.state == STATE_OPEN
    g.toggle()
    assert g.state == STATE_CLOSED
    g.cleanup()
    print("[PASS] test_gate_cluster_open_close_state")


def test_gate_cluster_auto_close_timer():
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23,
                    hold_time=0.1)   # 100ms
    g.open()
    assert g.state == STATE_OPEN
    time.sleep(0.25)
    assert g.state == STATE_CLOSED, "auto-close phai fire"
    g.cleanup()
    print("[PASS] test_gate_cluster_auto_close_timer")


def test_gate_cluster_reopen_resets_timer():
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23,
                    hold_time=0.2)
    g.open()
    time.sleep(0.1)
    g.open()   # reset timer
    time.sleep(0.15)
    assert g.state == STATE_OPEN
    time.sleep(0.15)
    assert g.state == STATE_CLOSED
    g.cleanup()
    print("[PASS] test_gate_cluster_reopen_resets_timer")


def test_gate_cluster_manual_close_cancels_timer():
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23,
                    hold_time=1.0)
    g.open()
    g.close()    # truoc khi timer fire
    assert g.state == STATE_CLOSED
    time.sleep(1.2)
    # Sau khi timer da expire, state van CLOSED
    assert g.state == STATE_CLOSED
    g.cleanup()
    print("[PASS] test_gate_cluster_manual_close_cancels_timer")


def test_gate_cluster_cleanup_cancels_timer():
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23,
                    hold_time=10.0)   # long timer
    g.open()
    g.cleanup()    # phai cancel timer, khong hang
    # Operations sau cleanup no-op
    assert g.open() is False
    assert g.close() is False
    assert g.is_obstacle() is False
    print("[PASS] test_gate_cluster_cleanup_cancels_timer")


def test_gate_cluster_cleanup_idempotent():
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23)
    g.cleanup()
    g.cleanup()
    g.cleanup()
    print("[PASS] test_gate_cluster_cleanup_idempotent")


def test_gate_cluster_context_manager():
    with GateCluster(name="g1", servo_pin=18, ir_pin=17,
                     red_led_pin=22, green_led_pin=23) as g:
        g.open()
        g.close()
    assert g._closed_flag is True
    print("[PASS] test_gate_cluster_context_manager")


def test_gate_cluster_obstacle_callback_registered():
    """on_obstacle phai accept callback va store."""
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23)
    calls = []
    assert g.on_obstacle(lambda: calls.append(1)) is True
    assert g.on_obstacle("not callable") is False
    # Manually fire via internal dispatch
    g._on_ir_triggered()
    assert calls == [1]
    g.cleanup()
    print("[PASS] test_gate_cluster_obstacle_callback_registered")


def test_gate_cluster_concurrent_open_close():
    g = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23,
                    hold_time=0.05)
    errors = []

    def toggler():
        try:
            for _ in range(20):
                g.open()
                time.sleep(0.01)
                g.close()
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=toggler) for _ in range(4)]
    for t in threads: t.start()
    for t in threads: t.join(timeout=10)
    g.cleanup()
    time.sleep(0.1)    # drain any pending timer
    assert not errors, f"errors: {errors}"
    print("[PASS] test_gate_cluster_concurrent_open_close")


def test_gate_cluster_custom_subclass():
    """Verify ke thua hoat dong dung - override open voi custom logic."""
    class CustomGate(GateCluster):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.open_count = 0

        def open(self) -> bool:
            self.open_count += 1
            return super().open()

    g = CustomGate(name="custom", servo_pin=18, ir_pin=17,
                   red_led_pin=22, green_led_pin=23,
                   hold_time=0)
    g.open()
    g.open()
    assert g.open_count == 2
    assert g.state == STATE_OPEN
    g.cleanup()
    print("[PASS] test_gate_cluster_custom_subclass")


# ---------- MultiGateController ----------

def test_multi_gate_add_remove_get():
    m = MultiGateController()
    g1 = GateCluster(name="g1", servo_pin=18, ir_pin=17,
                     red_led_pin=22, green_led_pin=23)
    g2 = GateCluster(name="g2", servo_pin=12, ir_pin=16,
                     red_led_pin=20, green_led_pin=21)
    m.add(g1)
    m.add(g2)
    assert len(m) == 2
    assert "g1" in m and "g2" in m
    assert m.get("g1") is g1
    assert m.get("ghost") is None
    assert sorted(m.names()) == ["g1", "g2"]

    assert m.remove("g1") is True
    assert "g1" not in m
    assert m.remove("ghost") is False
    m.cleanup()
    print("[PASS] test_multi_gate_add_remove_get")


def test_multi_gate_rejects_bad_adds():
    m = MultiGateController()
    for bad in ("str", 42, None, object()):
        try:
            m.add(bad)
        except TypeError:
            continue
        raise AssertionError(f"Expected TypeError for {bad!r}")

    g = GateCluster(name="dup", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23)
    m.add(g)
    g2 = GateCluster(name="dup", servo_pin=12, ir_pin=16,
                     red_led_pin=20, green_led_pin=21)
    try:
        m.add(g2)
    except ValueError:
        pass
    else:
        raise AssertionError("Expected ValueError for duplicate name")
    g2.cleanup()
    m.cleanup()
    print("[PASS] test_multi_gate_rejects_bad_adds")


def test_multi_gate_bulk_ops():
    with MultiGateController([
        GateCluster(name="gin", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23, hold_time=0),
        GateCluster(name="gout", servo_pin=12, ir_pin=16,
                    red_led_pin=20, green_led_pin=21, hold_time=0),
    ]) as m:
        # open_all
        results = m.open_all()
        assert set(results.keys()) == {"gin", "gout"}
        states = m.states()
        assert states == {"gin": STATE_OPEN, "gout": STATE_OPEN}

        # close_all
        m.close_all()
        assert m.states() == {"gin": STATE_CLOSED, "gout": STATE_CLOSED}

        # route by name
        assert m.open("gin") in (True, False)
        assert m.open("ghost") is False
    print("[PASS] test_multi_gate_bulk_ops")


def test_multi_gate_cleanup_idempotent():
    m = MultiGateController([
        GateCluster(name="g1", servo_pin=18, ir_pin=17,
                    red_led_pin=22, green_led_pin=23),
    ])
    m.cleanup()
    m.cleanup()
    assert m.open("g1") is False
    assert m.open_all() == {}
    print("[PASS] test_multi_gate_cleanup_idempotent")


if __name__ == "__main__":
    print("=== Gate Cluster Tests ===")
    test_base_name_validation()
    test_ir_sensor_init_validates()
    test_ir_sensor_stub_mode()
    test_status_led_init_validates()
    test_status_led_stub_ops_never_raise()
    test_gate_cluster_init_validates()
    test_gate_cluster_initial_state()
    test_gate_cluster_open_close_state()
    test_gate_cluster_auto_close_timer()
    test_gate_cluster_reopen_resets_timer()
    test_gate_cluster_manual_close_cancels_timer()
    test_gate_cluster_cleanup_cancels_timer()
    test_gate_cluster_cleanup_idempotent()
    test_gate_cluster_context_manager()
    test_gate_cluster_obstacle_callback_registered()
    test_gate_cluster_concurrent_open_close()
    test_gate_cluster_custom_subclass()
    test_multi_gate_add_remove_get()
    test_multi_gate_rejects_bad_adds()
    test_multi_gate_bulk_ops()
    test_multi_gate_cleanup_idempotent()
    print("\n=== All Gate Cluster tests passed ===")
