# Module led_7_segment - Huong dan cho sub-agent

## Pham vi
Module dieu khien LED 7-segment qua **chuoi daisy-chain 74HC595**. Moi digit
co 1 chip 74HC595 rieng trong chuoi, **static display** (khong multiplex).

Topology thuc te:
- 2 module noi tiep, moi module 2 digit = 4 digit tong
- Moi module co connector 5 chan: VCC, GND, DATA, CLK, LOAD
- Module dau chuoi noi Pi qua DATA/CLK/LOAD
- Module sau noi DATA qua Q7' (serial out) cua module truoc; CLK va LOAD shared

## Cau truc
```
led_7_segment/
├── __init__.py             # export BaseLEDDisplay, HC595Display
├── base.py                 # BaseLEDDisplay (ABC)
├── segments.py             # Helpers pure: SEGMENTS_*, _coerce_int,
│                           #   _encode_number, _encode_hex, _segment_for_char
├── hc595_display.py        # HC595Display (daisy-chain, static)
└── CLAUDE.md
```

## Class chinh

### `BaseLEDDisplay` (ABC)
- `show_number(n) -> bool`
- `clear() -> bool`
- `cleanup() -> None`
- `is_available() -> bool`

### `HC595Display(BaseLEDDisplay)` - daisy-chain static
- Constructor: `__init__(data_pin=5, clock_pin=6, load_pin=13, num_digits=4,
  common_anode=False, reverse_order=False, retry_count=2,
  max_consecutive_failures=10)`
- Chi 3 GPIO: DATA, CLK, LOAD (shared qua ca chuoi)
- `num_digits` = **tong digit tren chuoi** (vi du 2 module x 2 digit = 4)
- **Static**: moi lan `show_number` shift `num_digits` byte + pulse LOAD.
  KHONG can multiplex thread.
- `common_anode=True` invert segment byte (neu LED sang nguoc)
- `reverse_order=True` dao thu tu hien thi trai-phai (neu dau noi nguoc)
- API: `show_number`, `show_hex`, `show_text`, `show_dashes`, `show_error`,
  `write_segments(segments, pos)`, `clear()`, `cleanup()`

## Protocol daisy-chain

Shift register chain:
```
Pi DATA -> [chip 0 SR]  Q7' -> [chip 1 SR]  Q7' -> [chip 2 SR]  Q7' -> [chip 3 SR]
                                           (gan Pi nhat)          (xa Pi nhat)
```

- MSB first, 8 clock cycle = 1 byte
- Byte shifted CUOI CUNG o lai chip 0 (gan Pi nhat)
- Byte shifted DAU TIEN cuoi cung o chip cuoi chuoi
- Pulse LOAD = copy SR -> QR tat ca chip cung luc

Driver nhan digit theo thu tu DISPLAY (leftmost = index 0):
- **Default** (`reverse_order=False`): digit 0 (leftmost) o chip gan Pi nhat
  -> shift byte cua no CUOI CUNG
- **`reverse_order=True`**: digit 0 o chip xa Pi nhat -> shift byte dau tien

Neu hien thi bi dao trai-phai sau khi dau noi, flip `reverse_order`.

## Robustness (xem `tests/test_led_hc595.py`)

- Public method KHONG raise
- Init validation: pin type/range/duplicate, num_digits [1, 16], counts
- Thread-safe: RLock + timeout 1s, tranh deadlock khi cleanup
- Input coerce: None/NaN/Inf/str/bool/overflow -> log + False
- Auto-degrade sau N loi lien tiep -> `_available=False`, khong spam
- Idempotent cleanup: goi nhieu lan an toan, shift blank truoc khi close GPIO
- Context manager + `__del__`
- GPIOPinInUse -> stub mode, khong crash

## Fake chain test
`tests/test_led_hc595.py` co FakeChain mo phong dung 74HC595:
- Follow CLK rising edge -> shift bit
- Follow LOAD rising edge -> copy SR->QR
- Verify QR = segment bytes dung cho tung digit sau moi show_number

Nho vay co the test protocol thuc te (MSB first, order, CA invert, ...)
khong can hardware.

## Pin assignment khuyen nghi

| Tin hieu | GPIO | Ghi chu |
|----------|------|---------|
| DATA | 5 | Serial data |
| CLK | 6 | Shift clock |
| LOAD | 13 | Storage clock / latch |

Tranh: GPIO 18 (servo PWM0), GPIO 2/3 (I2C), GPIO 14/15 (UART).

## Mo rong
- Backend LED khac (MAX7219, HT16K33, I2C ...): tao file moi ke thua
  `BaseLEDDisplay`, KHONG sua `HC595Display`
- Hieu ung (blink, scroll, fade): class ke thua `HC595Display`
- Neu can multiplex version (1 chip 74HC595 + digit-select GPIO pins), tao class
  rieng `HC595MuxDisplay` - tha chu khong sua class nay (topology khac)
