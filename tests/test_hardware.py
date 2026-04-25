"""Test servo_controller va led_7_segment.

Test logic module ma KHONG can phan cung thuc (stub mode).
Khi chay tren Pi 5, cac module tu dong dung GPIO thuc.
"""

import os
import sys
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def test_servo_init():
    """BarrierServo khoi tao thanh cong (stub mode neu khong co GPIO)."""
    from modules.servo_controller import BarrierServo

    servo = BarrierServo(name="test_gate", pin=18,
                         open_angle=90, close_angle=0, hold_time=2)
    assert servo.name == "test_gate"
    assert servo.open_angle == 90
    assert servo.close_angle == 0
    assert servo.hold_time == 2
    servo.cleanup()
    print("[PASS] test_servo_init")


def test_servo_open_close():
    """open/close barrier khong crash."""
    from modules.servo_controller import BarrierServo

    servo = BarrierServo(name="test_gate", pin=18,
                         open_angle=90, close_angle=0, hold_time=1)

    servo.open_barrier()
    servo.close_barrier()
    servo.cleanup()
    print("[PASS] test_servo_open_close")


def test_servo_set_angle_generic():
    """PWMServoController nhan name + set_angle generic."""
    from modules.servo_controller import PWMServoController

    s = PWMServoController(name="arm", pin=17)
    assert s.name == "arm"
    assert s.current_angle is None

    s.set_angle(45)
    assert s.current_angle == 45.0

    # Clamp ra ngoai range
    s.set_angle(999)
    assert s.current_angle == 180.0
    s.set_angle(-10)
    assert s.current_angle == 0.0

    s.cleanup()
    print("[PASS] test_servo_set_angle_generic")


def test_servo_base_validates_name():
    """BaseServoController reject name rong/None."""
    from modules.servo_controller import PWMServoController

    for bad_name in ("", None, 123):
        try:
            PWMServoController(name=bad_name, pin=18)
        except (ValueError, TypeError):
            continue
        raise AssertionError(f"Expected rejection for name={bad_name!r}")
    print("[PASS] test_servo_base_validates_name")


def test_display_init():
    """HC595Display khoi tao thanh cong (stub mode)."""
    from modules.led_7_segment import HC595Display

    display = HC595Display(num_digits=2, common_anode=True)
    display.cleanup()
    print("[PASS] test_display_init")


def test_display_show_number():
    """show_number khong crash voi cac gia tri bien."""
    from modules.led_7_segment import HC595Display

    display = HC595Display(num_digits=2, common_anode=True)

    for n in (0, 5, 10, 99, -1, 100, 9999, -1000, None):
        result = display.show_number(n)
        assert result in (True, False)

    display.clear()
    display.cleanup()
    print("[PASS] test_display_show_number")


if __name__ == "__main__":
    print("=== Hardware Module Tests (stub mode) ===")
    test_servo_init()
    test_servo_open_close()
    test_servo_set_angle_generic()
    test_servo_base_validates_name()
    test_display_init()
    test_display_show_number()
    print("\n=== All hardware tests passed ===")
