"""Hardware test cho HC595Display - chay tren Pi 5 co LED that.

Chay qua 9 pattern lan luot de verify dau day, segment mapping, thu tu digit,
common anode/cathode, overflow, text.

Usage:
    # Mac dinh: 1 module = 2 digit, CA (module UHMXE-595-2)
    python3 tools/test_hc595_hardware.py

    # 2 module noi tiep = 4 digit
    python3 tools/test_hc595_hardware.py --num-digits 4

    # Module common cathode (hiem voi 74HC595 + 7-seg)
    python3 tools/test_hc595_hardware.py --common-cathode

    # Neu thu tu trai-phai bi dao
    python3 tools/test_hc595_hardware.py --reverse

    # Pin khac
    python3 tools/test_hc595_hardware.py --data 5 --clock 6 --load 13

    # Chay rieng 1 pattern (1..9)
    python3 tools/test_hc595_hardware.py --only 3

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
    SEGMENTS_DIGIT, BLANK,
)


SEG_NAMES = [
    ("a (top)", 0x01),
    ("b (top right)", 0x02),
    ("c (bottom right)", 0x04),
    ("d (bottom)", 0x08),
    ("e (bottom left)", 0x10),
    ("f (top left)", 0x20),
    ("g (middle)", 0x40),
    ("dp (dot)", 0x80),
]


def banner(title: str) -> None:
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


def pattern_1_all_on(display, delay):
    banner("[1] ALL SEGMENTS ON (8.8 tren moi digit)")
    print("  Ky vong: moi digit hien so 8 voi dot (het segment sang)")
    display.write_segments([0xFF] * display.num_digits)
    time.sleep(delay)


def pattern_2_segment_walk(display, delay):
    banner("[2] SEGMENT WALK (a -> dp)")
    print("  Ky vong: tung segment sang lan luot tren TAT CA digit")
    for name, seg in SEG_NAMES:
        print(f"  -> {name} (0x{seg:02X})")
        display.write_segments([seg] * display.num_digits)
        time.sleep(delay)
    display.clear()


def pattern_3_digit_walk(display, delay):
    banner(f"[3] DIGIT WALK (digit 0 -> {display.num_digits - 1})")
    print("  Ky vong: chi 1 digit sang hien '8', phan con lai tat")
    print("  Neu thu tu sai -> dung --reverse")
    for i in range(display.num_digits):
        segs = [BLANK] * display.num_digits
        segs[i] = SEGMENTS_DIGIT[8]
        print(f"  -> digit {i}")
        display.write_segments(segs)
        time.sleep(delay)
    display.clear()


def pattern_4_count_0_to_9(display, delay):
    banner("[4] COUNT 0-9 (tat ca digit cung so)")
    for n in range(10):
        display.write_segments([SEGMENTS_DIGIT[n]] * display.num_digits)
        time.sleep(delay * 0.6)
    display.clear()


def pattern_5_unique_digits(display, delay):
    banner("[5] UNIQUE DIGITS (0123, 4567, ...)")
    print("  Ky vong: tung digit hien mot so khac, xac dinh thu tu T->P")
    sequences = ["0123", "4567", "89AB", "CDEF"]
    for s in sequences:
        padded = s.ljust(display.num_digits)[:display.num_digits]
        print(f"  -> '{padded}'")
        display.show_text(padded)
        time.sleep(delay)
    display.clear()


def pattern_6_count_up(display, delay):
    banner("[6] COUNT UP 0 -> max")
    max_val = min(10 ** display.num_digits - 1, 9999)
    print(f"  Ky vong: counter 0 -> {max_val} trong ~5s")
    step = max(1, max_val // 100)
    try:
        n = 0
        while n < max_val:
            display.show_number(n)
            time.sleep(0.05)
            n += step
        display.show_number(max_val)
        time.sleep(delay)
    except KeyboardInterrupt:
        pass
    display.clear()


def pattern_7_negative_and_overflow(display, delay):
    banner("[7] NEGATIVE + OVERFLOW")
    cases = [
        (0, "zero"),
        (-1, "so am 1 digit"),
        (-9, "so am max 2 digit"),
        (-99, "overflow neg"),
        (10 ** display.num_digits, "overflow pos"),
        (None, "None"),
        (float("nan"), "NaN"),
    ]
    for val, note in cases:
        print(f"  -> show_number({val!r})  ({note})")
        display.show_number(val)
        time.sleep(delay)
    display.clear()


def pattern_8_text_words(display, delay):
    banner("[8] TEXT PATTERNS")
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
    banner("[9] PARKING SCENARIO")
    print("  Mo phong so cho trong thay doi khi xe vao/ra")
    sequence = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 1, 2, 3, 4, 5]
    for free in sequence:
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


def main():
    parser = argparse.ArgumentParser(
        description="Hardware test cho HC595Display (74HC595 daisy-chain)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--data", type=int, default=5,
                        help="GPIO DATA (default 5)")
    parser.add_argument("--clock", type=int, default=6,
                        help="GPIO CLK (default 6)")
    parser.add_argument("--load", type=int, default=13,
                        help="GPIO LOAD (default 13)")
    parser.add_argument("--num-digits", type=int, default=2,
                        help="Tong so digit (default 2 = 1 module). 4 = 2 module noi tiep.")
    parser.add_argument("--common-cathode", action="store_true",
                        help="Module common cathode (default la common anode)")
    parser.add_argument("--reverse", action="store_true",
                        help="Dao thu tu digit trai-phai")
    parser.add_argument("--delay", type=float, default=1.5,
                        help="Thoi gian moi pattern (giay, default 1.5)")
    parser.add_argument("--only", type=int, metavar="N",
                        help="Chi chay pattern thu N (1..9)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    common_anode = not args.common_cathode

    print("\n" + "=" * 60)
    print("  HC595 HARDWARE TEST - PLsm")
    print("=" * 60)
    print(f"  DATA={args.data}  CLK={args.clock}  LOAD={args.load}")
    print(f"  num_digits={args.num_digits}  common_anode={common_anode}"
          f"  reverse_order={args.reverse}")
    print("=" * 60)
    print("  Ctrl+C bat ky luc nao de dung va tat display.\n")

    try:
        display = HC595Display(
            data_pin=args.data,
            clock_pin=args.clock,
            load_pin=args.load,
            num_digits=args.num_digits,
            common_anode=common_anode,
            reverse_order=args.reverse,
        )
    except (TypeError, ValueError) as e:
        print(f"\n[ERROR] Init failed: {e}", file=sys.stderr)
        return 1

    if not display.is_available():
        print("\n[WARNING] Display KHONG dung hardware (stub mode).")
        print("         LED se KHONG sang.")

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
        banner("DONE")
    except KeyboardInterrupt:
        print("\n[INTERRUPTED]")
    finally:
        display.cleanup()
        print("[CLEANUP] Display tat, GPIO released.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
