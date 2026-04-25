"""Hardware test cho GateCluster - chay tren Pi 5 voi phan cung that.

Kiem tra:
    - Servo mo/dong dung goc
    - LED do sang khi dong, LED xanh sang khi mo
    - IR sensor nhan biet vat can
    - Auto-close timer hoat dong
    - Safety hold (close bi block khi IR trigger)
    - 2 cum cung hoat dong (gate_in + gate_out)

Usage:
    # Test 1 cum (gate_in, pin mac dinh)
    python3 tools/test_gate_cluster_hardware.py gate_in

    # Test 1 cum (gate_out)
    python3 tools/test_gate_cluster_hardware.py gate_out

    # Test ca 2 cum cung luc
    python3 tools/test_gate_cluster_hardware.py both

    # Custom pin
    python3 tools/test_gate_cluster_hardware.py gate_in \
        --servo 18 --ir 17 --red 22 --green 23 --hold 5
"""

import argparse
import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.gate_cluster import (  # noqa: E402
    GateCluster, MultiGateController, STATE_OPEN,
)


DEFAULT_PINS = {
    "gate_in": {
        "servo_pin": 18, "ir_pin": 17,
        "red_led_pin": 22, "green_led_pin": 23,
    },
    "gate_out": {
        "servo_pin": 12, "ir_pin": 16,
        "red_led_pin": 20, "green_led_pin": 21,
    },
}


def pattern_led_check(gate, delay):
    print(f"\n[1] LED check - {gate.name}")
    print("  Ky vong ban dau: LED do SANG, LED xanh tat")
    time.sleep(delay)

    print("  -> open(): LED xanh SANG, LED do tat")
    gate.open()
    time.sleep(delay)

    print("  -> close(): LED do SANG tro lai")
    gate.close()
    time.sleep(delay)


def pattern_servo_check(gate, delay):
    print(f"\n[2] Servo move - {gate.name}")
    print(f"  close_angle={gate.close_angle} open_angle={gate.open_angle}")
    for i in range(3):
        print(f"  Lan {i+1}: open -> close")
        gate.open()
        time.sleep(delay / 2)
        gate.close()
        time.sleep(delay / 2)


def pattern_ir_poll(gate, delay):
    print(f"\n[3] IR poll - {gate.name}")
    print("  Dua tay truoc IR sensor 5 giay, xem state...")
    end = time.monotonic() + 5.0
    last = None
    while time.monotonic() < end:
        now = gate.is_obstacle()
        if now != last:
            print(f"  [IR] obstacle = {now}")
            last = now
        time.sleep(0.1)


def pattern_ir_callback(gate, delay):
    print(f"\n[4] IR callback - {gate.name}")
    print("  Dua tay truoc IR - callback se fire 1 lan moi transition LOW->HIGH")
    trigger_count = [0]

    def on_ir():
        trigger_count[0] += 1
        print(f"  [callback] triggered #{trigger_count[0]}")

    gate.on_obstacle(on_ir)
    print("  Cho 5 giay...")
    time.sleep(5)
    print(f"  Tong so lan trigger: {trigger_count[0]}")


def pattern_auto_close(gate, delay):
    print(f"\n[5] Auto-close timer - {gate.name} (hold={gate.hold_time}s)")
    gate.open()
    print(f"  Gate OPENED. Doi auto-close {gate.hold_time}s...")
    time.sleep(gate.hold_time + 0.5)
    print(f"  State sau timer: {gate.state}")


def pattern_safety_hold(gate, delay):
    print(f"\n[6] Safety hold - {gate.name}")
    if not gate.safety_hold_on_obstacle:
        print("  Cum nay da tat safety_hold -> skip")
        return
    print("  Dua tay che IR, sau do goi close() - phai bi block")
    print("  Cho 3 giay (dua tay len IR)...")
    gate.open()
    time.sleep(3)
    print(f"  IR = {gate.is_obstacle()}")
    result = gate.close()
    print(f"  close() return = {result} (expected False neu IR trigger)")
    time.sleep(delay)
    print("  Bo tay ra - close se auto retry sau 1s...")
    time.sleep(3)
    print(f"  State cuoi: {gate.state}")


PATTERNS_SINGLE = [
    pattern_led_check,
    pattern_servo_check,
    pattern_ir_poll,
    pattern_ir_callback,
    pattern_auto_close,
    pattern_safety_hold,
]


def run_single(name, pins, args):
    print("\n" + "=" * 60)
    print(f"  GATE CLUSTER HARDWARE TEST: {name}")
    print("=" * 60)
    print(f"  pins: {pins}")
    print(f"  hold_time={args.hold}s  safety_hold={not args.no_safety}")
    print("=" * 60)

    try:
        gate = GateCluster(
            name=name,
            hold_time=args.hold,
            safety_hold_on_obstacle=not args.no_safety,
            **pins,
        )
    except (TypeError, ValueError) as e:
        print(f"\n[ERROR] Init failed: {e}", file=sys.stderr)
        return 1

    if not gate._servo or not gate._servo.is_available():
        print("\n[WARNING] Servo stub mode. Hardware co the khong hoat dong.")

    patterns = PATTERNS_SINGLE
    if args.only is not None:
        if not (1 <= args.only <= len(patterns)):
            print(f"\n[ERROR] --only must be 1..{len(patterns)}")
            gate.cleanup()
            return 1
        patterns = [patterns[args.only - 1]]

    try:
        for pat in patterns:
            pat(gate, args.delay)
            time.sleep(0.3)
        print("\n[DONE] Tat ca pattern chay xong")
    except KeyboardInterrupt:
        print("\n[INTERRUPTED]")
    finally:
        gate.cleanup()
        print("[CLEANUP] Gate closed, GPIO released.")

    return 0


def run_both(args):
    """Demo 2 cum cung hoat dong qua MultiGateController."""
    print("\n" + "=" * 60)
    print("  GATE CLUSTER HARDWARE TEST: BOTH (gate_in + gate_out)")
    print("=" * 60)

    with MultiGateController([
        GateCluster(name="gate_in", hold_time=args.hold,
                    **DEFAULT_PINS["gate_in"]),
        GateCluster(name="gate_out", hold_time=args.hold,
                    **DEFAULT_PINS["gate_out"]),
    ]) as gates:
        print(f"  Registered: {gates.names()}")
        print(f"  States: {gates.states()}")

        try:
            print("\n[1] Open gate_in")
            gates.open("gate_in")
            time.sleep(args.delay)
            print(f"  States: {gates.states()}")

            print("\n[2] Open gate_out")
            gates.open("gate_out")
            time.sleep(args.delay)
            print(f"  States: {gates.states()}")

            print(f"\n[3] Wait auto-close ({args.hold}s)")
            time.sleep(args.hold + 1)
            print(f"  States: {gates.states()}")

            print("\n[4] Open all")
            gates.open_all()
            time.sleep(args.delay)
            print(f"  Any obstacle: {gates.is_any_obstacle()}")

            print("\n[5] Close all")
            gates.close_all()
            print(f"  States: {gates.states()}")

        except KeyboardInterrupt:
            print("\n[INTERRUPTED]")

    print("[CLEANUP] Tat ca cum closed.")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Hardware test cho GateCluster (servo + IR + 2 LEDs)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("target", choices=["gate_in", "gate_out", "both"],
                        help="Cum cong test")
    parser.add_argument("--servo", type=int,
                        help="Override servo_pin")
    parser.add_argument("--ir", type=int,
                        help="Override ir_pin")
    parser.add_argument("--red", type=int,
                        help="Override red_led_pin")
    parser.add_argument("--green", type=int,
                        help="Override green_led_pin")
    parser.add_argument("--hold", type=int, default=5,
                        help="hold_time auto-close (giay)")
    parser.add_argument("--delay", type=float, default=2.0,
                        help="Thoi gian moi pattern (giay)")
    parser.add_argument("--no-safety", action="store_true",
                        help="Tat safety_hold_on_obstacle")
    parser.add_argument("--only", type=int, metavar="N",
                        help="Chi chay pattern thu N")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.target == "both":
        return run_both(args)

    pins = dict(DEFAULT_PINS[args.target])
    if args.servo: pins["servo_pin"] = args.servo
    if args.ir: pins["ir_pin"] = args.ir
    if args.red: pins["red_led_pin"] = args.red
    if args.green: pins["green_led_pin"] = args.green

    return run_single(args.target, pins, args)


if __name__ == "__main__":
    sys.exit(main())
