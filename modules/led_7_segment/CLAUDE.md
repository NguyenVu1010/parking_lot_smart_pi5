# Module led_7_segment - Huong dan cho sub-agent

## Pham vi
Module dieu khien LED 7-segment qua **chuoi 74HC595 daisy-chain**. Moi digit
co 1 chip 74HC595 rieng trong chuoi, **static display** (khong multiplex).

Topology thuc te (UHMXE-595-2):
- 1 module = 2 digit = 2 chip 74HC595 (daisy noi bo)
- 2 module noi tiep = 4 digit
- Moi module connector 5 chan: VCC, GND, DATA, CLK, LOAD
- Module 1 DATA noi Pi, Q7' noi DATA module 2, CLK va LOAD shared

## Cau truc
```
led_7_segment/
├── __init__.py             # export BaseLEDDisplay, HC595Display
├── base.py                 # BaseLEDDisplay (ABC)
├── segments.py             # SEGMENTS_*, _coerce_int, _encode_number, ...
├── hc595_display.py        # HC595Display (daisy-chain, static)
└── CLAUDE.md
```

## Class chinh

### `BaseLEDDisplay` (ABC)
- `show_number(n) -> bool`
- `clear() -> bool`
- `cleanup() -> None`
- `is_available() -> bool`

### `HC595Display(BaseLEDDisplay)`
- Constructor: `__init__(data_pin=5, clock_pin=6, load_pin=13, num_digits=2,
  common_anode=False, reverse_order=False, retry_count=2,
  max_consecutive_failures=10)`
- Chi 3 GPIO: DATA, CLK, LOAD (shared qua ca chuoi)
- `num_digits` = **tong digit tren chuoi** (1 module = 2, 2 module = 4)
- **Static**: moi lan `show_number` shift `num_digits` byte + pulse LOAD.
  KHONG multiplex thread.
- **common_anode=True** invert segment byte (cho module CA - pho bien nhat)
- **reverse_order=True** dao thu tu hien thi trai-phai (wiring specific)
- API: `show_number`, `show_hex`, `show_text`, `show_dashes`, `show_error`,
  `write_segments(segments, pos)`, `clear()`, `cleanup()`

## Protocol daisy-chain

```
Pi DATA -> [chip 0]  Q7' -> [chip 1]  Q7' -> [chip 2]  Q7' -> [chip 3]
           (gan Pi)                                    (xa Pi)
```

- MSB first, 8 clock = 1 byte
- Byte shifted CUOI CUNG o lai chip 0 (gan Pi nhat)
- Byte shifted DAU TIEN cuoi cung o chip cuoi chuoi
- Pulse LOAD = copy SR -> QR cua TAT CA chip cung luc

Driver nhan digit theo thu tu DISPLAY (leftmost = index 0):
- Default (`reverse_order=False`): digit 0 = chip gan Pi -> shift byte CUOI
- `reverse_order=True`: digit 0 = chip xa Pi -> shift byte DAU

## Common Cathode vs Common Anode

| Mode | Bit=1 cua segment | common_anode= |
|------|-------------------|---------------|
| CC | Q HIGH -> segment sang | False |
| CA | Q HIGH -> segment TAT (invert can) | True |

**Test nhanh**: gui byte `0x00`. Neu tat ca LED SANG -> CA (bit 0 = sang).
Neu tat ca LED TAT -> CC.

**Module UHMXE-595-2 la common anode** -> `common_anode=True`.

## Robustness (xem `tests/test_led_hc595.py`)

- Public method KHONG raise
- Init validation: pin type/range/duplicate, num_digits [1, 16]
- Thread-safe: RLock + timeout 1s
- Input coerce: None/NaN/Inf/str/bool/overflow -> log + False
- Auto-degrade sau N loi lien tiep -> `_available=False`
- Idempotent cleanup: goi nhieu lan an toan
- Context manager + `__del__`
- GPIOPinInUse -> stub mode, khong crash

## Fake chain test
`tests/test_led_hc595.py` co `FakeChain` mo phong dung 74HC595:
- CLK rising edge -> shift bit
- LOAD rising edge -> copy SR->QR
- Verify QR = segment bytes dung cho tung digit

## Pin assignment khuyen nghi

| Tin hieu | GPIO | Ghi chu |
|----------|------|---------|
| DATA | 5 | Serial data |
| CLK | 6 | Shift clock |
| LOAD | 13 | Storage clock / latch |

Tranh: GPIO 18 (servo PWM), GPIO 2/3 (I2C), GPIO 14/15 (UART).

## Script test hardware

```bash
python3 tools/test_hc595_hardware.py           # default 2 digit, CA
python3 tools/test_hc595_hardware.py --num-digits 4   # khi cam 2 module
python3 tools/test_hc595_hardware.py --reverse         # neu thu tu dao
python3 tools/test_hc595_hardware.py --common-cathode  # neu module la CC
```

## Mo rong
- Backend LED khac (MAX7219, HT16K33, I2C): file moi ke thua
  `BaseLEDDisplay`, KHONG sua `HC595Display`
- Hieu ung (blink, scroll): class ke thua `HC595Display`
