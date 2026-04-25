"""Hardware test cho I2CLCD - chay tren Pi 5 voi LCD that.

Usage:
    # Scan de tim address
    python3 tools/test_lcd_hardware.py --scan

    # Mac dinh: 16x2 o 0x27
    python3 tools/test_lcd_hardware.py

    # Dia chi + kich thuoc khac
    python3 tools/test_lcd_hardware.py --addr 0x3F --cols 20 --rows 4

Ctrl+C de dung - display tu tat.
"""

import argparse
import logging
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.lcd_display import I2CLCD  # noqa: E402


def pattern_hello(lcd, delay):
    print("\n[1] Hello / multi-line")
    lcd.show("Hello PLsm!\nRaspberry Pi 5")
    time.sleep(delay)


def pattern_centered(lcd, delay):
    print("\n[2] Centered text")
    lcd.show_centered("PARKING LOT", row=0)
    lcd.show_centered("SMART Pi5", row=1)
    time.sleep(delay)


def pattern_countdown(lcd, delay):
    print("\n[3] Countdown")
    for i in range(10, -1, -1):
        lcd.show_line(0, "Cho trong:")
        lcd.show_line(1, f"  {i:2d} xe")
        time.sleep(delay / 3)


def pattern_overflow(lcd, delay):
    print("\n[4] Overflow + wrap")
    lcd.show("This is a very long text that will wrap to multiple lines")
    time.sleep(delay)


def pattern_cursor(lcd, delay):
    print("\n[5] Cursor + blink")
    lcd.clear()
    lcd.set_cursor(0, 0)
    lcd.write("Position 0,0")
    lcd.set_cursor(5, 1)
    lcd.write("@5,1")
    lcd.cursor(on=True, blink=True)
    time.sleep(delay)
    lcd.cursor(on=False, blink=False)


def pattern_custom_char(lcd, delay):
    print("\n[6] Custom characters (heart, arrow, battery)")
    # location 0: heart
    lcd.create_char(0, [0x00, 0x0A, 0x1F, 0x1F, 0x1F, 0x0E, 0x04, 0x00])
    # location 1: right arrow
    lcd.create_char(1, [0x00, 0x04, 0x06, 0x1F, 0x06, 0x04, 0x00, 0x00])
    # location 2: battery full
    lcd.create_char(2, [0x0E, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F, 0x1F])
    lcd.clear()
    lcd.set_cursor(0, 0)
    lcd.write("I " + chr(0) + " Pi5 " + chr(1) + " GO")
    lcd.set_cursor(0, 1)
    lcd.write("Batt: " + chr(2) + " 100%")
    time.sleep(delay)


def pattern_backlight(lcd, delay):
    print("\n[7] Backlight toggle")
    lcd.show_line(0, "Backlight OFF")
    time.sleep(0.5)
    lcd.backlight(False)
    time.sleep(delay / 2)
    lcd.backlight(True)
    lcd.show_line(0, "Backlight ON")
    time.sleep(delay / 2)


def pattern_scroll(lcd, delay):
    print("\n[8] Scroll left demo")
    lcd.show_line(0, "Scrolling text >")
    for _ in range(6):
        time.sleep(0.3)
        lcd.scroll_left()
    time.sleep(delay / 2)


PATTERNS = [
    pattern_hello,
    pattern_centered,
    pattern_countdown,
    pattern_overflow,
    pattern_cursor,
    pattern_custom_char,
    pattern_backlight,
    pattern_scroll,
]


def main():
    parser = argparse.ArgumentParser(
        description="Hardware test cho I2CLCD (HD44780 + PCF8574)",
    )
    parser.add_argument("--scan", action="store_true",
                        help="Chi scan I2C bus va thoat")
    parser.add_argument("--addr", type=lambda x: int(x, 0),
                        default=0x27,
                        help="I2C address (default 0x27). Vd 0x3F, 39, 0x27")
    parser.add_argument("--bus", type=int, default=1,
                        help="I2C bus number (default 1)")
    parser.add_argument("--cols", type=int, default=16)
    parser.add_argument("--rows", type=int, default=2)
    parser.add_argument("--delay", type=float, default=2.5,
                        help="Thoi gian moi pattern (giay)")
    parser.add_argument("--only", type=int, metavar="N",
                        help="Chi chay pattern thu N (1..8)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.scan:
        found = I2CLCD.scan(bus=args.bus)
        print(f"\nI2C bus {args.bus} scan:")
        if not found:
            print("  (khong tim thay device)")
            print(
                "  - Kiem tra: i2cdetect -y 1 (can apt install i2c-tools)\n"
                "  - Enable I2C: sudo raspi-config")
        else:
            for a in found:
                print(f"  0x{a:02X}")
        return 0

    print("\n" + "=" * 60)
    print("  LCD I2C HARDWARE TEST - PLsm")
    print("=" * 60)
    print(f"  bus={args.bus}  address=0x{args.addr:02X}  "
          f"{args.cols}x{args.rows}")
    print("=" * 60)
    print("  Ctrl+C de dung.\n")

    try:
        lcd = I2CLCD(
            address=args.addr, bus=args.bus,
            cols=args.cols, rows=args.rows,
        )
    except (TypeError, ValueError) as e:
        print(f"\n[ERROR] Init failed: {e}", file=sys.stderr)
        return 1

    if not lcd.is_available():
        print("\n[WARNING] LCD khong dung hardware (stub mode).")
        print("  - Kiem tra dau noi SDA/SCL + nguon 5V")
        print(f"  - Run: python3 tools/test_lcd_hardware.py --scan\n")

    patterns = PATTERNS
    if args.only is not None:
        if not (1 <= args.only <= len(PATTERNS)):
            print(f"\n[ERROR] --only phai 1..{len(PATTERNS)}")
            lcd.cleanup()
            return 1
        patterns = [PATTERNS[args.only - 1]]

    try:
        for pat in patterns:
            pat(lcd, args.delay)
            time.sleep(0.3)
        print("\n[DONE] Tat ca pattern chay xong")
    except KeyboardInterrupt:
        print("\n[INTERRUPTED]")
    finally:
        lcd.cleanup()
        print("[CLEANUP] LCD tat, I2C bus closed.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
