"""Test servo_controller.py va display_controller.py.

Test logic module ma KHONG can phan cung thuc (mock GPIO).
Khi chay tren Pi 5, cac module tu dong dung GPIO thuc.
"""

import os
import sys
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def test_servo_init():
    """Test ServoController khoi tao thanh cong (stub mode neu khong co GPIO)."""
    from modules.servo_controller import ServoController

    servo = ServoController(pin=18, open_angle=90, close_angle=0, hold_time=2)
    assert servo.open_angle == 90
    assert servo.close_angle == 0
    assert servo.hold_time == 2
    servo.cleanup()
    print("[PASS] test_servo_init")


def test_servo_open_close():
    """Test open/close barrier logic."""
    from modules.servo_controller import ServoController

    servo = ServoController(pin=18, open_angle=90, close_angle=0, hold_time=1)

    # Open - khong crash
    servo.open_barrier()
    # Close - khong crash
    servo.close_barrier()
    # Cleanup
    servo.cleanup()
    print("[PASS] test_servo_open_close")


def test_display_init():
    """Test DisplayController khoi tao thanh cong (stub mode neu khong co gpiozero)."""
    from modules.display_controller import DisplayController

    display = DisplayController()
    display.cleanup()
    print("[PASS] test_display_init")


def test_display_show_number():
    """Test show_number khong crash voi cac gia tri bien."""
    from modules.display_controller import DisplayController

    display = DisplayController()

    # Normal values
    display.show_number(0)
    display.show_number(5)
    display.show_number(10)
    display.show_number(99)

    # Edge cases - should clamp
    display.show_number(-1)   # -> 0
    display.show_number(100)  # -> 99

    display.clear()
    display.cleanup()
    print("[PASS] test_display_show_number")


if __name__ == "__main__":
    print("=== Hardware Module Tests (stub mode) ===")
    test_servo_init()
    test_servo_open_close()
    test_display_init()
    test_display_show_number()
    print("\n=== All hardware tests passed ===")
