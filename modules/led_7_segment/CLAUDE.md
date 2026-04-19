# Module led_7_segment - Huong dan cho sub-agent

## Pham vi
Module dieu khien LED 7-segment qua IC **TM1637** (giao tiep 2-wire). Cung cap
abstract base + concrete implementation de dang mo rong.

## Cau truc
```
led_7_segment/
├── __init__.py             # export BaseLEDDisplay, TM1637Display, DualTM1637Controller
├── base.py                 # BaseLEDDisplay (ABC) - show_number, clear, cleanup, is_available
├── tm1637_display.py       # TM1637Display + helpers (_coerce_int, _encode_number, ...)
├── dual_controller.py      # DualTM1637Controller - 2 module doc lap
└── CLAUDE.md
```

## Class chinh

### `BaseLEDDisplay` (ABC)
- `show_number(n) -> bool`
- `clear() -> bool`
- `cleanup() -> None`
- `is_available() -> bool`

### `TM1637Display(BaseLEDDisplay)` (driver cho 1 module)
- Constructor: `__init__(clk_pin, dio_pin, brightness=3, num_digits=4,
  bit_delay_us=5.0, retry_count=2, max_consecutive_failures=10)`
- Public method deu tra `bool`. KHONG raise tu public API.
- Context manager support (`with ... as disp:`)
- `show_number(n, leading_zeros=False)`: hien so nguyen right-aligned
- `show_hex(n, uppercase=True, leading_zeros=False)`
- `show_text(text)`: digit + letter set + symbol
- `show_time(hours, minutes, colon=True)`: HH:MM, colon = dp bit digit 1
- `show_dashes()` / `show_error()`
- `write_segments(segments, pos=0)`: ghi truc tiep segment bytes
- `set_brightness(0..7)`
- `clear()` / `display_off()` / `cleanup()`
- `is_available()`: True neu driver hoat dong duoc voi hardware

### `DualTM1637Controller` (2 module cung luc)
- Constructor: `__init__(clk_a, dio_a, clk_b, dio_b, brightness=3,
  digits_per_module=4, bit_delay_us=5.0, retry_count=2)`
- Reject pin trung nhau giua A va B (raise ValueError).
- Neu 1 module fail khoi tao -> module con lai van work.
- `show_on_a(n)` / `show_on_b(n)`: hien so rieng tren tung module
- `show_pair(n_a, n_b)`: tra `(ok_a, ok_b)`
- `show_wide(n)`: 1 so 8 digit trai dai ca 2 module (A=high, B=low)
- `show_time(h, m, on="a"|"b")`
- `set_brightness(b)` / `clear()` / `cleanup()` / `is_fully_available()`

## Giao thuc TM1637 (ghi chu cho debugging)

2-wire, KHONG chuan I2C (khong co dia chi 7-bit, khong doc ACK).
Bit-bang qua `gpiozero.DigitalOutputDevice`.

| Command | Y nghia |
|---------|---------|
| `0x40` | Write data, auto-increment address |
| `0x44` | Write data, fixed address |
| `0xC0..0xC5` | Set starting address (0..5) |
| `0x88 \| n` | Display ON, brightness n (0..7) |
| `0x80` | Display OFF |

**Bit order**: LSB first.
**Segment mapping**: a=0x01, b=0x02, c=0x04, d=0x08, e=0x10, f=0x20, g=0x40, dp=0x80.
**Timing**: `BIT_DELAY = 5us`. Neu gap glitch, tang len 10us.

## Quy tac
- Thread-safe: `threading.RLock` + `acquire(timeout=LOCK_TIMEOUT_S)` tranh deadlock
- Graceful degradation: gpiozero khong co -> `_available=False`, no-op
- Clamp input: brightness 0..7, pos 0..num_digits-1
- Public method KHONG raise - validate + log + tra False
- Cleanup idempotent, safe tu `__del__` / signal handler / context exit
- Khong hardcode pin - tat ca nhan qua constructor

## Pin assignment khuyen nghi (tranh xung dot voi servo GPIO 18)

| Tin hieu | GPIO |
|----------|------|
| Display A - CLK | 23 |
| Display A - DIO | 24 |
| Display B - CLK | 16 |
| Display B - DIO | 20 |

## Mo rong
- Backend moi (MAX7219, HT16K33, I2C ...) tao file rieng trong subdir nay,
  ke thua `BaseLEDDisplay`
- Dang ky vao `__init__.py` de re-export
- Hieu ung (blink, scroll): tao class moi ke thua `TM1637Display`, KHONG sua goc
