"""Hardware test script cho HC595Display - chay tren Pi 5 co LED that.

Chay qua 9 pattern kiem tra lan luot de verify:
    - Dau day dung (DATA/CLK/LOAD, thu tu chain)
    - Segment a..g + dp dung vi tri
    - Digit dung thu tu trai-phai
    - Common cathode vs anode
    - Hien so dung (counting 0..9999)
    - Text pattern thuc te (HELO, FULL, FREE, ...)

Usage:
    # Chay voi config mac dinh (4 digit, CC, natural order)
    python3 tools/test_hc595_hardware.py

    # Neu sang nguoc (CA) hoac thu tu dao:
    python3 tools/test_hc595_hardware.py --common-anode
    python3 tools/test_hc595_hardware.py --reverse

    # Pin khac:
    python3 tools/test_hc595_hardware.py --data 5 --clock 6 --load 13

    # So digit khac (1..16):
    python3 tools/test_hc595_hardware.py --num-digits 2

    # Chay tung pattern rieng (index 1..9):
    python3 tools/test_hc595_hardware.py --only 3

    # Tang/giam thoi gian moi pattern (giay, default 1.5):
    python3 tools/test_hc595_hardware.py --delay 2.5

Ctrl+C de dung, display se tu tat (cleanup).
"""

import argparse
import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.led_7_segment import HC595Display  # noqa: E402
from modules.led_7_segment.segments import (  # noqa: E402
    SEGMENTS_DIGIT, BLANK, _segment_for_char,
)


# Segment constant de hien thi tung bit rieng
SEG_A = 0x01
SEG_B = 0x02
SEG_C = 0x04
SEG_D = 0x08
SEG_E = 0x10
SEG_F = 0x20
SEG_G = 0x40
SEG_DP = 0x80
SEG_NAMES = [
    ("a (top)", SEG_A),
    ("b (top right)", SEG_B),
    ("c (bottom right)", SEG_C),
    ("d (bottom)", SEG_D),
    ("e (bottom left)", SEG_E),
    ("f (top left)", SEG_F),
    ("g (middle)", SEG_G),
    ("dp (dot)", SEG_DP),
]


def banner(title: str) -> None:
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


# ---------- Patterns ----------

def pattern_1_all_on(display, delay):
    """Tat ca digit, tat ca segment sang (8-8-8-8 + dp)."""
    banner("[1] ALL SEGMENTS ON (8.8.8.8. pattern)")
    print("  Ky vong: moi digit hien so 8 voi dot sau (tat ca segment sang)")
    print("  Loi thuong gap:")
    print("   - Sang NGUOC (sang het tru mot so segment) -> dung --common-anode")
    print("   - Sang chi 1 digit -> daisy chain chua dau dung")
    print("   - Khong sang -> sai pin DATA/CLK/LOAD hoac nguon 5V")
    display.write_segments([0xFF] * display.num_digits)
    time.sleep(delay)


def pattern_2_segment_walk(display, delay):
    """Di qua tung segment (a, b, c, ...) tren TAT CA digit cung luc."""
    banner("[2] SEGMENT WALK (a -> dp tren moi digit)")
    print("  Ky vong: tung segment sang lan luot tren ca 4 digit")
    print("  Giup kiem tra mapping segment a..g + dp dung (khong dao)")
    for name, seg in SEG_NAMES:
        print(f"  -> segment {name} = 0x{seg:02X}")
        display.write_segments([seg] * display.num_digits)
        time.sleep(delay)
    display.clear()


def pattern_3_digit_walk(display, delay):
    """Sang lan luot tung digit (digit 0 -> last), phan con lai tat."""
    banner("[3] DIGIT WALK (digit 0 -> {})".format(display.num_digits - 1))
    print("  Ky vong: chi 1 digit sang (hien '8') tai 1 thoi diem")
    print("  Thu tu: trai -> phai (digit 0 = leftmost)")
    print("  Neu sai thu tu -> dung --reverse")
    for i in range(display.num_digits):
        segs = [BLANK] * display.num_digits
        segs[i] = SEGMENTS_DIGIT[8]  # hien "8" (tat ca segment chinh sang)
        print(f"  -> digit {i} sang")
        display.write_segments(segs)
        time.sleep(delay)
    display.clear()


def pattern_4_count_0_to_9(display, delay):
    """Tat ca digit cung hien 0, roi 1, roi 2,... 9."""
    banner("[4] COUNT 0-9 (tat ca digit cung so)")
    print("  Ky vong: moi digit hien cung 1 so, chay tu 0 den 9")
    print("  Giup kiem tra encoding SEGMENTS_DIGIT[0..9] dung")
    for n in range(10):
        print(f"  -> hien '{str(n) * display.num_digits}'")
        display.write_segments([SEGMENTS_DIGIT[n]] * display.num_digits)
        time.sleep(delay * 0.6)
    display.clear()


def pattern_5_unique_digits(display, delay):
    """Moi vi tri hien 1 so khac nhau (0123, 4567, ...)."""
    banner("[5] UNIQUE DIGITS (0123, 4567, ...)")
    print("  Ky vong: tung digit hien mot so khac nhau")
    print("  Giup xac nhan thu tu digit dung trai -> phai")
    sequences = [
        "0123",
        "4567",
        "89AB",
        "CDEF",
    ]
    for s in sequences:
        padded = s.ljust(display.num_digits)[:display.num_digits]
        print(f"  -> hien '{padded}'")
        display.show_text(padded)
        time.sleep(delay)
    display.clear()


def pattern_6_count_up(display, delay):
    """Dem tu 0 den 9999 (hoac max cua num_digits)."""
    banner("[6] COUNT UP 0 -> max")
    max_val = 10 ** display.num_digits - 1
    if max_val > 9999:
        max_val = 9999
    print(f"  Ky vong: counter tang tu 0 den {max_val}, cap nhat nhanh")
    print("  Ctrl+C de sang pattern tiep theo")
    try:
        # Step size increases as we grow so total time bounded
        step = 1
        n = 0
        t_start = time.monotonic()
        while n <= max_val:
            display.show_number(n)
            time.sleep(0.05)
            # Grow step sau moi 2s de khong ton qua nhieu thoi gian
            elapsed = time.monotonic() - t_start
            if elapsed > 2 and step == 1:
                step = 7
            if elapsed > 5 and step == 7:
                step = 37
            if elapsed > 8 and step == 37:
                step = 191
            n += step
        display.show_number(max_val)
        time.sleep(delay)
    except KeyboardInterrupt:
        pass
    display.clear()


def pattern_7_negative_and_overflow(display, delay):
    """Test so am va overflow."""
    banner("[7] NEGATIVE + OVERFLOW")
    print("  Ky vong:")
    print("   - So am: hien ' -15' (dau '-' truoc digits)")
    print("   - Overflow: hien '----' (khong du digit)")
    print("   - None/NaN: hien '----'")

    cases = [
        (0, "zero"),
        (-1, "so am 1 digit"),
        (-42, "so am 2 digit"),
        (-999, "so am nhieu digit"),
        (10 ** display.num_digits, "overflow +1"),
        (None, "None"),
        (float("nan"), "NaN"),
    ]
    for val, note in cases:
        print(f"  -> show_number({val!r})  ({note})")
        display.show_number(val)
        time.sleep(delay)
    display.clear()


def pattern_8_text_words(display, delay):
    """Hien cac tu text co nghia trong he thong parking."""
    banner("[8] TEXT PATTERNS")
    print("  Ky vong: hien cac tu - kiem tra segment letter set")

    # Chon text phu hop voi num_digits
    if display.num_digits >= 4:
        words = ["HELO", "FULL", "FREE", "OPEN", "CLOS", "GATE", "PLSM"]
    elif display.num_digits == 3:
        words = ["YES", "FUL", "OPn", "CLO"]
    else:
        words = ["OK", "NO", "UP", "dn"]

    for w in words:
        print(f"  -> '{w}'")
        display.show_text(w)
        time.sleep(delay)
    display.clear()


def pattern_9_parking_scenario(display, delay):
    """Mo phong scenario thuc te: hien so cho trong thay doi."""
    banner("[9] PARKING SCENARIO")
    print("  Ky vong: hien so cho trong thay doi (gia lap xe vao/ra)")
    print("  Day la behavior thuc khi tich hop vao park_term.py")

    sequence = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 1, 2, 3, 4, 5]
    for free in sequence:
        print(f"  -> free = {free}")
        display.show_number(free)
        time.sleep(delay * 0.7)
    display.clear()


ALL_PATTERNS = [
    pattern_1_all_on,
    pattern_2_segment_walk,
    pattern_3_digit_walk,
    pattern_4_count_0_to_9,
    pattern_5_unique_digits,
    pattern_6_count_up,
    pattern_7_negative_and_overflow,
    pattern_8_text_words,
    pattern_9_parking_scenario,
]


# ---------- Main ----------

def main():
    parser = argparse.ArgumentParser(
        description="Hardware test cho HC595Display (74HC595 daisy-chain)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--data", type=int, default=5,
                        help="GPIO pin DATA (default 5)")
    parser.add_argument("--clock", type=int, default=6,
                        help="GPIO pin CLK (default 6)")
    parser.add_argument("--load", type=int, default=13,
                        help="GPIO pin LOAD (default 13)")
    parser.add_argument("--num-digits", type=int, default=4,
                        help="Tong so digit tren chuoi (default 4)")
    parser.add_argument("--common-anode", action="store_true",
                        help="Module common anode (default CC)")
    parser.add_argument("--reverse", action="store_true",
                        help="Dao thu tu digit neu hien sai trai-phai")
    parser.add_argument("--delay", type=float, default=1.5,
                        help="Thoi gian moi pattern (giay, default 1.5)")
    parser.add_argument("--only", type=int, metavar="N",
                        help="Chi chay pattern thu N (1..9)")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Bat log DEBUG")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    print("\n" + "=" * 60)
    print("  HC595 HARDWARE TEST - PLsm")
    print("=" * 60)
    print(f"  DATA={args.data}  CLK={args.clock}  LOAD={args.load}")
    print(f"  num_digits={args.num_digits}  common_anode={args.common_anode}"
          f"  reverse_order={args.reverse}")
    print(f"  delay={args.delay}s")
    print("=" * 60)
    print("\n  Ctrl+C bat ky luc nao de dung va tat display.")

    try:
        display = HC595Display(
            data_pin=args.data,
            clock_pin=args.clock,
            load_pin=args.load,
            num_digits=args.num_digits,
            common_anode=args.common_anode,
            reverse_order=args.reverse,
        )
    except (TypeError, ValueError) as e:
        print(f"\n[ERROR] Init failed: {e}", file=sys.stderr)
        return 1

    if not display.is_available():
        print("\n[WARNING] Display KHONG dung hardware (stub mode).")
        print("         Co the ban dang chay tren may dev (khong phai Pi),")
        print("         hoac gpiozero khong tim duoc pin factory.")
        print("         Test van chay nhung LED se KHONG sang.")
        input("  Enter de tiep tuc (hoac Ctrl+C de thoat)...")

    # Chon pattern de chay
    if args.only is not None:
        if not (1 <= args.only <= len(ALL_PATTERNS)):
            print(f"\n[ERROR] --only must be 1..{len(ALL_PATTERNS)}")
            display.cleanup()
            return 1
        patterns = [ALL_PATTERNS[args.only - 1]]
    else:
        patterns = ALL_PATTERNS

    try:
        for pat in patterns:
            pat(display, args.delay)
            time.sleep(0.3)
        banner("DONE - tat ca pattern chay xong")
        print("  Neu display hoat dong dung tat ca pattern -> driver OK")
        print("  Neu co pattern sai, tham khao hint in ra tung pattern")
    except KeyboardInterrupt:
        print("\n[INTERRUPTED] User stopped.")
    finally:
        display.cleanup()
        print("[CLEANUP] Display tat, GPIO released.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
