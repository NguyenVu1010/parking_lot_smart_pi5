# PLsm - He thong bai do xe thong minh

## Moi truong phat trien

Thu muc nay (`/home/nguyen1/pi5/workspace/PLsm/`) duoc mount truc tiep voi Raspberry Pi 5 qua SSHFS.
Code duoc edit tren may local nhung chay truc tiep tren Pi 5 - moi thay doi file se co hieu luc ngay tren Pi.
SSH: `ssh pi5@raspberrypi.local` | IP: `192.168.1.26`
Doc `logs/app.log` de theo doi hoat dong he thong dang chay tren Pi.

## Tong quan

He thong bai do xe thong minh chay tren Raspberry Pi 5 voi:
- 2 USB camera (1 camera cong vao/ra, 1 camera toan canh) - co the bat/tat tung camera
- Servo motor PWM dieu khien barrier (BarrierServo + MultiServoController cho N servo)
- LED 7 doan qua chuoi **74HC595 daisy-chain** (static, khong multiplex) - moi
  digit co chip rieng, chi 3 GPIO du dieu khien ca chuoi
- Nhan dien bien so xe bang OpenCV + Tesseract OCR (ho tro bien 1 dong va 2 dong)
- Phat hien cho trong/da do bang xu ly anh (edge detection trong ROI)
- Luu tru CSV tren the nho SD (khong dung SQLite)
- 10 cho do (A1-A5, B1-B5), co che do whitelist + cho tat ca vao
- 1 camera cong quan ly ca VAO va RA (phat hien huong di)
- Web dashboard Flask truy cap qua LAN (http://192.168.1.26:5000)
- Che do debug: dung anh test thay camera that

## Kien truc

```
PLsm/
├── CLAUDE.md                    # File nay - mo ta toan bo du an
├── main.py                      # Entry point -> ParkTerm().run()
├── park_term.py                 # Orchestrator: GatePipeline + ParkingPipeline + WebThread
├── .claude/
│   └── settings.json            # Quyen va rule cho Claude
├── config/
│   ├── CLAUDE.md                # Huong dan sub-agent xu ly config
│   ├── config.yaml              # Cau hinh he thong (camera, servo, led, web, debug)
│   └── parking_map.json         # Toa do ROI 10 cho do (A1-A5, B1-B5)
├── modules/                     # Moi module = 1 subdir voi base.py (ABC) + impl
│   ├── CLAUDE.md
│   ├── __init__.py
│   ├── camera_manager/          # BaseCamera + USBCamera + MockCamera
│   ├── direction_detector/      # BaseDirectionDetector + MOG2DirectionDetector
│   ├── parking_detector/        # BaseParkingDetector + EdgeParkingDetector
│   ├── servo_controller/        # BaseServoController + PWMServoController +
│   │                            #   BarrierServo + MultiServoController
│   ├── led_7_segment/           # BaseLEDDisplay + HC595Display (74HC595 shift register)
│   ├── plate_recognition/       # BasePlateRecognizer + Contour/Tesseract/ONNX
│   └── web_ui/                  # Flask dashboard (server.py + templates/ + static/)
├── database/
│   ├── CLAUDE.md                # Huong dan sub-agent xu ly database
│   ├── __init__.py
│   └── db_manager.py            # DatabaseManager - CSV CRUD, thread-safe
├── data/
│   ├── vehicles.csv             # Whitelist xe dang ky
│   ├── parking_log.csv          # Log vao/ra
│   ├── parking_spots.csv        # Trang thai cho do
│   ├── plates/                  # Anh bien so xe da crop
│   ├── test_images/             # Anh test cho debug mode
│   └── image/                   # Anh mau/tham khao
├── tools/
│   └── generate_test_images.py  # Tao anh test voi bien so gia
├── tests/
│   ├── test_db.py               # Database (5 tests)
│   ├── test_detection.py        # Direction + parking (7 tests)
│   ├── test_hardware.py         # Servo + LED init smoke (6 tests)
│   ├── test_plate.py            # Plate recognition (6 tests)
│   ├── test_pipeline.py         # Pipeline integration (9 tests)
│   ├── test_led_hc595.py        # 74HC595 driver robustness + protocol (17 tests)
│   └── test_servo.py            # Servo + BarrierServo + MultiServo (29 tests)
├── logs/
│   └── app.log                  # RotatingFileHandler (2MB x 5 backup)
├── requirements.txt
├── setup.sh
└── run_tests.sh
```

## 3 Thread chinh (chay song song)

### Thread 1: GateThread (Camera cong)
```
Doc frame tu USBCamera (hoac MockCamera khi debug)
    |
MOG2DirectionDetector phat hien chuyen dong
    |
Xac dinh huong IN/OUT (2 virtual line: A=200, B=400)
    |
Chup + nhan dien bien so:
  - ContourPlateDetector: tim vung bien (4-vertex + bbox fallback)
  - TesseractRecognizer: 4 preprocessing x 2 PSM modes
  - Ho tro bien 1 dong (PSM 7) va 2 dong (PSM 6)
    |
Kiem tra quyen vao:
  - mode "all": chi can con cho trong
  - mode "whitelist": kiem tra vehicles.csv
    |
BarrierServo.open_barrier() (tu dong dong sau hold_time giay)
    |
Ghi parking_log.csv + luu anh bien so vao data/plates/
```

### Thread 2: ParkingThread (Camera toan canh)
```
Doc frame USBCamera moi 2 giay
    |
EdgeParkingDetector phan tich ROI tung cho do (10 spots)
    |
Dem so cho trong/da do (Canny edge density trong ROI)
    |
Cap nhat parking_spots.csv
    |
HC595Display hien so cho trong qua chuoi 74HC595 daisy-chain (static)
```

### Thread 3: WebThread (Flask Dashboard)
```
Flask server chay tren 0.0.0.0:5000
    |
REST API: status, spots, log, vehicles CRUD, barrier, mode, plate scan
    |
MJPEG stream: /video/gate, /video/gate/detect, /video/overview
    |
Dashboard: real-time polling moi 2-5 giay
```

## Web Dashboard API

| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/` | GET | Dashboard HTML |
| `/api/status` | GET | Trang thai he thong (free, total, mode, cameras) |
| `/api/spots` | GET | Trang thai tat ca cho do |
| `/api/log` | GET | Lich su vao/ra (limit=30) |
| `/api/active` | GET | Xe dang trong bai |
| `/api/vehicles` | GET | Danh sach whitelist |
| `/api/vehicles` | POST | Them xe vao whitelist |
| `/api/vehicles/<plate>` | DELETE | Xoa xe khoi whitelist |
| `/api/barrier/open` | POST | Mo barrier thu cong |
| `/api/barrier/close` | POST | Dong barrier thu cong |
| `/api/mode` | GET/PUT | Doc/doi che do (all/whitelist) |
| `/api/plate/scan` | POST | Chup frame + OCR, tra ve ket qua + anh |
| `/api/plate/recent` | GET | Danh sach bien so da doc gan day |
| `/video/gate` | GET | MJPEG stream camera cong |
| `/video/gate/detect` | GET | MJPEG stream + khung nhan dien bien so |
| `/video/overview` | GET | MJPEG stream camera toan canh |
| `/plates/<filename>` | GET | Anh bien so da luu |

## Database (CSV files)

KHONG dung SQLite. Tat ca du lieu luu bang CSV tren the nho SD.

| File | Muc dich | Cot |
|------|----------|-----|
| `data/vehicles.csv` | Whitelist xe | `plate_number,owner_name,registered_at` |
| `data/parking_log.csv` | Log vao/ra | `plate_number,action,image_path,timestamp` |
| `data/parking_spots.csv` | Trang thai cho | `id,label,is_occupied,x1,y1,x2,y2,updated_at` |

## GPIO Pin Assignment (Raspberry Pi 5)

| Thiet bi | GPIO Pin | Ghi chu |
|----------|----------|---------|
| Servo PWM (barrier) | GPIO 18 | Hardware PWM0 |
| 74HC595 DATA | GPIO 5 | Serial data vao chuoi daisy |
| 74HC595 CLK | GPIO 6 | Shift clock (shared qua ca chuoi) |
| 74HC595 LOAD | GPIO 13 | Storage clock / latch (shared) |

Chi 3 GPIO du dieu khien toan bo chuoi bao nhieu module cung duoc.

## So do dau noi 74HC595 daisy-chain

`HC595Display(BaseLEDDisplay)` - static, khong multiplex. Moi digit co chip
74HC595 rieng trong chuoi shift register.

**Vi du 2 module noi tiep, moi module 2 digit (total 4 digit):**

```
Raspberry Pi 5     Module 1 (gan Pi)          Module 2 (xa Pi)
--------------     -----------------          ----------------
GPIO 5  (DATA) ──> DATA       Q7'(serial out) ──> DATA       Q7' (ko noi)
GPIO 6  (CLK)  ──> CLK        CLK             ──> CLK
GPIO 13 (LOAD) ──> LOAD       LOAD            ──> LOAD
5V (hoac 3.3V) ──> VCC                        ──> VCC
GND            ──> GND                        ──> GND
```

Moi module 5 chan (VCC/GND/DATA/CLK/LOAD). Module 1 DATA noi Pi; module 2 DATA
noi Q7' cua module 1. CLK va LOAD noi thang qua ca chuoi.

**Common anode**: set `common_anode: true` trong config. Driver tu dong invert
segment byte (LED sang o muc 0).

**reverse_order**: set `true` neu sau khi dau xong thay digit hien sai thu tu
trai-phai (do internal wiring cua module).

### 74HC595 Pinout (DIP-16) - tham khao
```
        ┌──U──┐
   Q1  1│     │16  VCC (5V hoac 3.3V)
   Q2  2│     │15  Q0
   Q3  3│     │14  DS   ← DATA (tu Pi hoac tu chip truoc)
   Q4  4│ 74  │13  OE   ← GND (active LOW - luon enable)
   Q5  5│ HC  │12  STCP ← LOAD
   Q6  6│ 595 │11  SHCP ← CLK
   Q7  7│     │10  MR   ← VCC (active LOW - khong reset)
  GND  8│     │ 9  Q7'  → DATA cua chip sau (daisy)
        └─────┘
```

## Config (config/config.yaml)

| Section | Cac key | Mo ta |
|---------|---------|-------|
| `cameras.gate` | enabled, device_id, resolution | Camera cong (bat/tat) |
| `cameras.overview` | enabled, device_id, resolution | Camera toan canh (bat/tat) |
| `servo` | enabled, name, pin, open_angle, close_angle, hold_time | BarrierServo |
| `led_7_segment` | enabled, data_pin, clock_pin, load_pin, num_digits, common_anode, reverse_order | LED 74HC595 daisy-chain |
| `parking` | total_spots, mode | So cho + che do (all/whitelist) |
| `detection` | motion_threshold, spot_occupied_threshold, check_interval | Nguong phat hien |
| `recognition` | backend, detect_model, ocr_model | OCR config (tesseract/onnx) |
| `storage` | plates_dir, log_file | Duong dan luu tru |
| `web` | enabled, host, port | Web dashboard (bat/tat) |
| `debug` | enabled, test_images, fps | Debug mode: anh test thay camera |
| `direction` | line_a_y, line_b_y, min_contour_area | Virtual lines cho huong di |

## Pattern modules - subdir per module + abstract base

Moi module trong `modules/` la 1 subdir voi:
- `base.py`: abstract base class (ABC) - hop dong API
- 1+ file concrete impl ke thua base
- `__init__.py`: re-export public API
- `CLAUDE.md`: huong dan rieng cho module

Mo rong = them file ke thua base, KHONG sua impl cu. Vi du them driver LED moi:
```python
# modules/led_7_segment/max7219_display.py
from modules.led_7_segment.base import BaseLEDDisplay
class MAX7219Display(BaseLEDDisplay): ...
```

## Quy uoc code

- Ngon ngu: Python 3.11+
- Coding style: PEP 8
- Tat ca module co the chay doc lap de test (`if __name__ == "__main__"`)
- Thread-safe: dung `threading.Lock`/`RLock` khi doc/ghi shared state
- Public method cua hardware module KHONG raise - tra `bool`/`None` + log
- Idempotent cleanup, ho tro context manager (`with ... as x:`)
- Logging: dung module `logging` cua Python, ghi vao `logs/app.log`
- Config: doc tu `config/config.yaml` bang PyYAML
- Khong dung SQLite, chi dung CSV voi module `csv` cua Python
- GPIO: dung `gpiozero` lam chinh, fallback stub khi khong co hardware
  hoac khong co pin factory (BadPinFactory)
- Camera: dung `cv2.VideoCapture` trong thread rieng, auto-reconnect khi mat ket noi
- OCR: dung Tesseract + pytesseract, nhieu phuong phap preprocessing, ho tro bien 1+2 dong
- AI inference: ONNX Runtime cho YOLOv8n model (optional)
- Cai dat: `pip install --break-system-packages` tren Pi 5 (Bookworm)

## Quy uoc dat ten

- File: snake_case (vd: `hc595_display.py`, `pwm_servo.py`)
- Class: PascalCase (vd: `USBCamera`, `BarrierServo`, `HC595Display`)
- Function/method: snake_case (vd: `read()`, `open_barrier()`, `show_number()`)
- Hang so: UPPER_SNAKE_CASE (vd: `MOTION_THRESHOLD`, `MAX_PIN`)
- CSV columns: snake_case
- Abstract base class: prefix `Base` (vd: `BaseCamera`, `BaseLEDDisplay`)

## Tech Stack (toi uu cho Pi 5)

| Tang | Cong nghe | Cai dat |
|------|-----------|---------|
| Image Processing | OpenCV 4.10 | apt (python3-opencv) |
| OCR Engine | Tesseract 5.5 + vie lang pack | apt |
| OCR Python | pytesseract | pip |
| AI Inference | ONNX Runtime (optional) | pip |
| GPIO | gpiozero (co san tren Pi OS) | apt |
| LED Display | 74HC595 daisy-chain (bit-bang, static) | GPIO truc tiep |
| Servo | gpiozero AngularServo + threading.Timer | - |
| Web Dashboard | Flask | pip |
| Config | PyYAML | apt + pip |
| Data | CSV (built-in) | - |
| Camera | OpenCV VideoCapture | - |

## Luu y quan trong

- Moi thao tac doc/ghi CSV phai co lock (threading.Lock) vi nhieu thread cung truy cap
- Camera co auto-reconnect: 30 fail lien tiep -> thu reconnect 3 lan
- `BarrierServo` phai dong barrier ve vi tri close khi cleanup (auto)
- LED driver co **auto-degrade** sau N loi GPIO lien tiep -> tu chuyen sang stub
  mode, khong spam log
- HC595 static display (khong thread) - moi update shift N byte + pulse LOAD
- Log tat ca hanh dong quan trong (xe vao, xe ra, loi, ...)
- Anh bien so luu voi ten: `{timestamp}_{plate_number}.jpg`
- Web dashboard polling: status/spots moi 2s, log moi 5s
- Tat ca component co the bat/tat doc lap trong config.yaml (enabled: true/false)
- Debug mode: doi `debug.enabled: true` de dung anh test thay camera
- Mo rong module: tao file moi ke thua `base.py`, KHONG sua impl cu

## Test

```bash
bash run_tests.sh
```
Cac nhom test chay duoc trong stub mode khong can Pi hardware:
DB, detection, hardware smoke, plate recognition, pipeline, 74HC595
(17 tests co protocol test voi FakeGPIO), servo robustness (29 tests).
