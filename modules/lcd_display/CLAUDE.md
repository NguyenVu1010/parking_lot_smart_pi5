# Module lcd_display - Huong dan cho sub-agent

## Pham vi
Module dieu khien **LCD character** (HD44780) qua **PCF8574 I2C backpack**.
Module pho bien: 1602 IIC (16x2), 2004 IIC (20x4).

Dau vao: string. Dau ra: hien thi tren LCD. Chi can 2 GPIO (SDA + SCL).

## Cau truc
```
lcd_display/
├── __init__.py             # export BaseLCDDisplay, I2CLCD
├── base.py                 # BaseLCDDisplay (ABC)
├── i2c_lcd.py              # I2CLCD concrete (HD44780 + PCF8574)
└── CLAUDE.md
```

## Class chinh

### `BaseLCDDisplay` (ABC)
- `show(text) -> bool`
- `clear() -> bool`
- `cleanup() -> None`
- `is_available() -> bool`

### `I2CLCD(BaseLCDDisplay)`
- Constructor: `__init__(address=0x27, bus=1, cols=16, rows=2,
  backlight=True, retry_count=2, max_consecutive_failures=10)`
- **High-level:**
  - `show(text)`: hien string day du, ho tro `\n` xuong dong, auto wrap
  - `show_line(row, text)`: ghi 1 hang (tu clear truoc)
  - `show_centered(text, row=0)`: hien giua hang
  - `clear()` / `home()`
- **Low-level:**
  - `set_cursor(col, row)`: di chuyen cursor
  - `write(text)`: ghi tu vi tri cursor hien tai
- **Hardware control:**
  - `backlight(on)`: bat/tat den nen
  - `cursor(on, blink)`: hien cursor + blink
  - `display(on)`: bat/tat toan bo data (giu CGRAM/DDRAM)
  - `scroll_left()` / `scroll_right()`
  - `create_char(location, pattern)`: 8 custom glyph (location 0..7)
- **Utility:**
  - `scan(bus=1)` (static): tim I2C address cac device respond
  - `is_available()`, `cleanup()`, `__enter__`/`__exit__`

## Wiring

```
Pi 5         LCD I2C backpack (PCF8574)
-----        --------------------------
5V        -> VCC
GND       -> GND
GPIO 2    -> SDA   (Pi 5 I2C-1 SDA, physical pin 3)
GPIO 3    -> SCL   (Pi 5 I2C-1 SCL, physical pin 5)
```

Bat I2C: `sudo raspi-config` -> Interface Options -> I2C -> Enable.
Kiem tra device: `i2cdetect -y 1` - phai thay 0x27 hoac 0x3F.

## PCF8574 -> HD44780 pin mapping (4-bit mode)

| PCF8574 bit | HD44780 | Gia tri |
|-------------|---------|---------|
| P0 | RS | 0=cmd, 1=data |
| P1 | RW | luon 0 (write) |
| P2 | E | rising+falling edge chot data |
| P3 | Backlight | 1=on |
| P4..P7 | D4..D7 | 4-bit data bus |

Moi byte gui xuong HD44780 = **2 I2C write** (high nibble truoc, low nibble sau),
moi nibble gui 2 lan (E high -> E low).

## Cau lenh HD44780 co ban

| Command | Hex | Y nghia |
|---------|-----|---------|
| Clear | 0x01 | Xoa + cursor home (mat 1.52ms) |
| Home | 0x02 | Cursor (0,0), giu data (1.52ms) |
| Entry mode | 0x06 | Increment, no shift |
| Display | 0x0C | ON, cursor off, blink off |
| Function | 0x28 | 4-bit, 2 lines, 5x8 font |
| Set DDRAM | 0x80+addr | Di chuyen cursor |
| Set CGRAM | 0x40+addr | Ghi custom char |

## Robustness

- Public method KHONG raise
- Init validation: address [0x03, 0x77], cols [1, 40], rows [1, 4]
- Thread-safe: RLock + timeout 1s
- Input coerce: None/int/float/bytes/object -> str an toan
- Auto-degrade sau N loi I2C lien tiep
- Idempotent cleanup: clear + backlight off + close bus
- Context manager + `__del__`
- Stub mode khi smbus/smbus2 khong co -> no-op

## Vi du su dung

```python
from modules.lcd_display import I2CLCD

# Tim address
print([f"0x{a:02X}" for a in I2CLCD.scan(bus=1)])

# Su dung
with I2CLCD(address=0x27, cols=16, rows=2) as lcd:
    lcd.show("Hello PLsm!\nRaspberry Pi 5")
    lcd.show_line(0, "Cho trong:")
    lcd.show_line(1, "   10 xe")
    lcd.show_centered("TITLE", row=0)
    lcd.backlight(False)
    lcd.cursor(on=True, blink=True)

    # Custom char (trai tim)
    lcd.create_char(0, [0x00, 0x0A, 0x1F, 0x1F, 0x1F, 0x0E, 0x04, 0x00])
    lcd.set_cursor(0, 0)
    lcd.write("I " + chr(0) + " Pi5")
```

## Tich hop PLsm (vi du)

Dung LCD hien thong tin chi tiet (vd "FULL", "10 free", plate number vua
vao/ra) thay vi chi 2 digit cua HC595:

```python
# Trong park_term.py - ParkingPipeline
self._lcd = I2CLCD(address=0x27, cols=16, rows=2)

# Khi xe vao:
self._lcd.show(f"IN: {plate}\n{free} free")
```

Hoac ket hop HC595 (so lon 2-4 digit) + LCD (text phu):
- HC595: hien so `08` / `FR` (free)
- LCD: hien plate number + timestamp

## Mo rong

- Backend khac (SPI LCD, OLED SSD1306, ...): tao file ke thua `BaseLCDDisplay`
- Hieu ung (blink text, scroll tu dong): class ke thua `I2CLCD`
- Lon hon (Graphic LCD ST7920, TFT SPI): cau truc noi dung khac -> module rieng

## Luu y

- HD44780 ROM tieu chuan KHONG ho tro Unicode/Vietnamese co dau. Van ban tieng
  Viet can strip diacritics (hoac dung custom char - max 8 glyph).
- I2C bus Pi 5 mac dinh la bus 1 (`/dev/i2c-1`). Tren RPi 4 tro xuong cung la 1.
- Neu `i2cdetect` khong thay device: kiem tra day noi, cap nguon 5V (khong 3.3V!),
  pull-up resistor tren SDA/SCL (thuong co san tren backpack).
- Dung 5V cho VCC - 3.3V co the lam LCD quang mo / khong thay chu.
