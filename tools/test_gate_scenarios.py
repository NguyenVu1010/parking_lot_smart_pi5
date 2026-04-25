"""Gate scenarios test - 2 kich ban test tren hardware that.

Kich ban 1 (angle):
    Kiem tra chieu am/duong cua servo bang cach quay qua mot day goc
    (mac dinh -90 -> 90). Quan sat huong quay thuc te cua servo de xac
    dinh mapping goc -> chieu vat ly (cuoi cung biet nen chon
    open_angle/close_angle nao cho barrier).

Kich ban 2 (camera):
    Gia lap camera bang 1 nut bam (gpiozero.Button). Moi lan nhan nut
    = camera phat hien xe. Ket hop voi IR sensor xac nhan co vat can
    -> mo cong, LED xanh on, LED do off. Sau hold_time auto-close,
    LED chuyen lai thanh do.

Usage:
    # Kich ban 1 - quet goc -90..90 buoc 15 do, moi goc 1.5s
    python3 tools/test_gate_scenarios.py angle

    # Kich ban 1 - custom range
    python3 tools/test_gate_scenarios.py angle \
        --min -60 --max 60 --step 10 --hold 2

    # Kich ban 1 - interactive (nhap goc tu ban phim)
    python3 tools/test_gate_scenarios.py angle --interactive

    # Kich ban 2 - nut + IR + cong (pin mac dinh)
    python3 tools/test_gate_scenarios.py camera

    # Kich ban 2 - custom pin
    python3 tools/test_gate_scenarios.py camera \
        --button 26 --ir 17 --servo 18 --red 22 --green 23

    # Kich ban 2 - chi can nut (khong doi IR xac nhan)
    python3 tools/test_gate_scenarios.py camera --no-ir-check
"""

import argparse
import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.gate_cluster import GateCluster  # noqa: E402
from modules.servo_controller import PWMServoController  # noqa: E402

logger = logging.getLogger("test_gate_scenarios")

try:
    from gpiozero import Button
    _BUTTON_AVAILABLE = True
except ImportError:
    Button = None
    _BUTTON_AVAILABLE = False


# ============================================================
# Kich ban 1: quet goc am/duong
# ============================================================

def scenario_angle(args) -> int:
    """Quay servo qua day goc [min, max] de quan sat chieu quay."""
    print("\n" + "=" * 60)
    print("  KICH BAN 1: SERVO ANGLE SWEEP (kiem tra chieu am/duong)")
    print("=" * 60)
    print(f"  pin       = {args.servo_pin}")
    print(f"  range     = [{args.min} .. {args.max}] step={args.step}")
    print(f"  hold      = {args.hold}s / goc")
    print(f"  interactive = {args.interactive}")
    print("=" * 60)

    servo = PWMServoController(
        name="angle_test",
        pin=args.servo_pin,
        min_angle=args.min,
        max_angle=args.max,
    )

    try:
        if args.interactive:
            _sweep_interactive(servo, args)
        else:
            _sweep_auto(servo, args)
    except KeyboardInterrupt:
        print("\n[INTERRUPTED]")
    finally:
        try:
            servo.set_angle(0)
            time.sleep(0.4)
        except Exception:
            pass
        servo.cleanup()
        print("\n[CLEANUP] Servo detached.")

    return 0


def _build_sweep_sequence(lo: int, hi: int, step: int) -> list:
    """Tao sequence lo -> hi -> lo voi buoc step (bao gom ca hi)."""
    if step <= 0:
        step = 1
    if hi < lo:
        lo, hi = hi, lo
    up = list(range(lo, hi + 1, step))
    if up[-1] != hi:
        up.append(hi)
    down = list(reversed(up))[1:]   # bo goc hi trung lap
    return up + down


def _sign_label(angle: float) -> str:
    if angle > 0:
        return "duong (+)"
    if angle < 0:
        return "am (-)"
    return "zero (0)"


def _sweep_auto(servo, args) -> None:
    sequence = _build_sweep_sequence(args.min, args.max, args.step)
    print(f"\n  Sequence ({len(sequence)} buoc): {sequence}\n")
    for angle in sequence:
        servo.set_angle(angle)
        print(f"  [angle] {angle:>+5.1f} deg  <-  {_sign_label(angle)}")
        time.sleep(args.hold)


def _sweep_interactive(servo, args) -> None:
    print("\n  Nhap goc (enter de thoat). Goc se bi clamp vao "
          f"[{args.min}, {args.max}].")
    while True:
        try:
            raw = input("  angle> ").strip()
        except EOFError:
            break
        if raw == "":
            break
        try:
            angle = float(raw)
        except ValueError:
            print(f"  [!] '{raw}' khong phai so, thu lai.")
            continue
        servo.set_angle(angle)
        print(f"  -> da set {angle:+.1f}  ({_sign_label(angle)})")


# ============================================================
# Kich ban 2: nut bam gia camera + IR -> mo cong + doi LED
# ============================================================

def scenario_camera(args) -> int:
    """Nut = camera event. IR confirm -> gate.open() + LED xanh."""
    print("\n" + "=" * 60)
    print("  KICH BAN 2: FAKE CAMERA (button) + IR -> OPEN GATE")
    print("=" * 60)
    print(f"  button_pin = {args.button}")
    print(f"  ir_pin     = {args.ir}")
    print(f"  servo_pin  = {args.servo}  "
          f"open={args.open_angle}  close={args.close_angle}")
    print(f"  red_pin    = {args.red}   green_pin = {args.green}")
    print(f"  hold_time  = {args.hold}s")
    print(f"  require_ir = {not args.no_ir_check}")
    print("=" * 60)

    if not _BUTTON_AVAILABLE:
        print("[ERROR] gpiozero khong co. Khong chay duoc kich ban nay.",
              file=sys.stderr)
        return 1

    # Validate pin khong trung voi gate
    gate_pins = {args.servo, args.ir, args.red, args.green}
    if args.button in gate_pins:
        print(f"[ERROR] button_pin={args.button} trung voi pin cua gate "
              f"({gate_pins}).", file=sys.stderr)
        return 1

    try:
        gate = GateCluster(
            name="camera_gate",
            servo_pin=args.servo,
            ir_pin=args.ir,
            red_led_pin=args.red,
            green_led_pin=args.green,
            open_angle=args.open_angle,
            close_angle=args.close_angle,
            hold_time=args.hold,
            safety_hold_on_obstacle=True,
        )
    except (TypeError, ValueError) as e:
        print(f"[ERROR] Init gate failed: {e}", file=sys.stderr)
        return 1

    try:
        button = Button(args.button, pull_up=True, bounce_time=0.05)
    except Exception as e:
        print(f"[ERROR] Button init failed: {e}", file=sys.stderr)
        gate.cleanup()
        return 1

    require_ir = not args.no_ir_check
    stats = {"press": 0, "accepted": 0, "rejected_no_ir": 0}

    def on_camera_event():
        stats["press"] += 1
        n = stats["press"]
        has_obstacle = gate.is_obstacle()
        print(f"\n  [event #{n}] CAMERA (button) fired. "
              f"IR obstacle = {has_obstacle}  gate = {gate.state}")
        if require_ir and not has_obstacle:
            stats["rejected_no_ir"] += 1
            print(f"  [event #{n}] -> KHONG co vat can, bo qua (LED giu do).")
            return
        ok = gate.open()
        if ok:
            stats["accepted"] += 1
            print(f"  [event #{n}] -> OPEN: LED xanh ON, LED do OFF. "
                  f"Auto-close sau {gate.hold_time}s.")
        else:
            print(f"  [event #{n}] -> gate.open() tra False "
                  f"(co the cong dang mo hoac da cleanup).")

    button.when_pressed = on_camera_event

    print(f"\n  San sang. Nhan nut tren GPIO {args.button} de gia lap camera.")
    if require_ir:
        print("  Dat tay/vat che IR truoc khi nhan nut -> cong se mo.")
        print("  Nhan nut ma KHONG co vat can -> cong khong mo.")
    else:
        print("  Moi lan nhan nut deu mo cong (khong doi IR).")
    print("  Sau khi mo, cho auto-close tu GateCluster.")
    print("  Ctrl+C de thoat.\n")

    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[INTERRUPTED]")
    finally:
        try:
            button.close()
        except Exception:
            pass
        gate.cleanup()
        print(f"\n[SUMMARY] press={stats['press']}  "
              f"accepted={stats['accepted']}  "
              f"rejected_no_ir={stats['rejected_no_ir']}")
        print("[CLEANUP] Gate closed, GPIO released.")

    return 0


# ============================================================
# CLI
# ============================================================

def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true",
                        help="Log DEBUG")

    parser = argparse.ArgumentParser(
        description="Gate scenarios test (angle sweep + button+IR -> gate)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="scenario", required=True,
                                metavar="{angle,camera}")

    # --- angle ---
    p1 = sub.add_parser(
        "angle", parents=[common],
        help="Quet goc am/duong de kiem tra chieu quay servo",
    )
    p1.add_argument("--servo-pin", type=int, default=18,
                    help="GPIO servo signal pin (default 18)")
    p1.add_argument("--min", type=int, default=-90,
                    help="Goc nho nhat, co the am (default -90)")
    p1.add_argument("--max", type=int, default=90,
                    help="Goc lon nhat (default 90)")
    p1.add_argument("--step", type=int, default=15,
                    help="Buoc nhay goc (default 15)")
    p1.add_argument("--hold", type=float, default=1.5,
                    help="Giay giu moi goc (default 1.5)")
    p1.add_argument("--interactive", action="store_true",
                    help="Nhap goc tu ban phim thay vi quet tu dong")

    # --- camera ---
    p2 = sub.add_parser(
        "camera", parents=[common],
        help="Nut bam gia camera + IR -> mo cong va doi LED",
    )
    p2.add_argument("--button", type=int, default=26,
                    help="GPIO nut bam (default 26)")
    p2.add_argument("--servo", type=int, default=18,
                    help="GPIO servo (default 18)")
    p2.add_argument("--ir", type=int, default=17,
                    help="GPIO IR sensor (default 17)")
    p2.add_argument("--red", type=int, default=22,
                    help="GPIO LED do (default 22)")
    p2.add_argument("--green", type=int, default=23,
                    help="GPIO LED xanh (default 23)")
    p2.add_argument("--open-angle", type=int, default=-90,
                    help="Goc servo khi mo. Default -90 (cong vao, goc am)")
    p2.add_argument("--close-angle", type=int, default=0,
                    help="Goc servo khi dong (default 0)")
    p2.add_argument("--hold", type=int, default=5,
                    help="Giay giu mo truoc auto-close (default 5)")
    p2.add_argument("--no-ir-check", action="store_true",
                    help="Khong yeu cau IR xac nhan, chi can nut")

    return parser


def main() -> int:
    args = _build_parser().parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.scenario == "angle":
        return scenario_angle(args)
    if args.scenario == "camera":
        return scenario_camera(args)
    print(f"Unknown scenario: {args.scenario}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
