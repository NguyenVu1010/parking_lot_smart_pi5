# PLsm - He thong bai do xe thong minh

## Moi truong phat trien

Thu muc nay (`/home/nguyen1/pi5/workspace/PLsm/`) duoc mount truc tiep voi Raspberry Pi 5 qua SSHFS.
Code duoc edit tren may local nhung chay truc tiep tren Pi 5 - moi thay doi file se co hieu luc ngay tren Pi.
SSH: `ssh pi5@raspberrypi.local` | IP: `192.168.1.26`
Doc `logs/app.log` de theo doi hoat dong he thong dang chay tren Pi.

## Tong quan

He thong bai do xe thong minh chay tren Raspberry Pi 5 voi:
- 2 USB camera (1 camera cong vao/ra, 1 camera toan canh) - co the bat/tat tung camera
- Servo motor PWM dieu khien barrier
- LED 7 doan 2 digit qua IC 74HC595 hien thi so cho trong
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
│   ├── config.yaml              # Cau hinh he thong (camera, servo, display, web, debug)
│   └── parking_map.json         # Toa do ROI 10 cho do (A1-A5, B1-B5)
├── modules/
│   ├── CLAUDE.md                # Huong dan sub-agent xu ly modules
│   ├── __init__.py
│   ├── camera_manager.py        # CameraStream (USB) + MockCameraStream (debug)
│   ├── plate_recognition.py     # ContourPlateDetector + TesseractRecognizer + ONNXRecognizer
│   ├── parking_detector.py      # ParkingDetector - edge density trong ROI
│   ├── direction_detector.py    # DirectionDetector - 2 virtual lines, MOG2
│   ├── servo_controller.py      # ServoController - gpiozero AngularServo
│   └── display_controller.py    # DisplayController - 74HC595 shift register
├── database/
│   ├── CLAUDE.md                # Huong dan sub-agent xu ly database
│   ├── __init__.py
│   └── db_manager.py            # DatabaseManager - CSV CRUD, thread-safe
├── web/
│   ├── __init__.py              # export create_web_app
│   ├── server.py                # Flask: 14+ REST API, MJPEG stream, plate scan
│   ├── templates/
│   │   └── dashboard.html       # Single-page dashboard (dark theme, responsive)
│   └── static/
│       ├── style.css            # CSS (dark theme, grid layout)
│       └── app.js               # JS (polling, scan, controls)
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
│   ├── test_db.py               # Test database (5 tests)
│   ├── test_detection.py        # Test direction + parking (7 tests)
│   ├── test_hardware.py         # Test servo + display (4 tests)
│   ├── test_plate.py            # Test plate recognition (6 tests)
│   └── test_pipeline.py         # Test pipeline integration (9 tests)
├── logs/
│   └── app.log                  # RotatingFileHandler (2MB x 5 backup)
├── requirements.txt
├── setup.sh
└── run_tests.sh
```

## 3 Thread chinh (chay song song)

### Thread 1: GateThread (Camera cong)
```
Doc frame tu camera cong (hoac MockCamera khi debug)
    |
Phat hien chuyen dong (BackgroundSubtractorMOG2)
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
Mo/Dong servo barrier (tu dong dong sau hold_time giay)
    |
Ghi parking_log.csv + luu anh bien so vao data/plates/
```

### Thread 2: ParkingThread (Camera toan canh)
```
Doc frame camera toan canh moi 2 giay
    |
Phan tich ROI tung cho do (doc parking_map.json - 10 spots)
    |
Dem so cho trong/da do (Canny edge density trong ROI)
    |
Cap nhat parking_spots.csv
    |
Cap nhat LED 74HC595 hien so cho trong (0-99)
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
| Servo PWM | GPIO 18 | Hardware PWM0 |
| 74HC595 DS | GPIO 5 | Serial data in |
| 74HC595 SHCP | GPIO 6 | Shift clock |
| 74HC595 STCP | GPIO 13 | Latch (storage clock) |
| LED Digit 1 | GPIO 19 | Hang chuc (qua NPN transistor) |
| LED Digit 2 | GPIO 26 | Hang don vi (qua NPN transistor) |

## So do dau noi 74HC595 + 2-digit 7-segment LED (common cathode)

```
Raspberry Pi 5              74HC595                 7-Segment LED
--------------              -------                 -------------
GPIO 5  (DS)  ──────────── Pin 14 (DS)
GPIO 6  (SHCP)──────────── Pin 11 (SHCP)
GPIO 13 (STCP)──────────── Pin 12 (STCP)
3.3V ──────────────────── Pin 16 (VCC)
3.3V ──────────────────── Pin 10 (MR / reset, active LOW)
GND  ──────────────────── Pin  8 (GND)
GND  ──────────────────── Pin 13 (OE / output enable, active LOW)

                            Q0 (Pin 15) ──[220R]── Segment a
                            Q1 (Pin  1) ──[220R]── Segment b
                            Q2 (Pin  2) ──[220R]── Segment c
                            Q3 (Pin  3) ──[220R]── Segment d
                            Q4 (Pin  4) ──[220R]── Segment e
                            Q5 (Pin  5) ──[220R]── Segment f
                            Q6 (Pin  6) ──[220R]── Segment g
                            Q7 (Pin  7) ──[220R]── Segment dp (khong dung)

Digit select (common cathode qua NPN transistor, vd 2N2222):
GPIO 19 ──[1kR]── Base (NPN) ── Collector ── Common Cathode Digit 1 (hang chuc)
                                 Emitter ──── GND
GPIO 26 ──[1kR]── Base (NPN) ── Collector ── Common Cathode Digit 2 (hang don vi)
                                 Emitter ──── GND
```

### 74HC595 Pinout (DIP-16)
```
        ┌──U──┐
   Q1  1│     │16  VCC (3.3V)
   Q2  2│     │15  Q0
   Q3  3│     │14  DS   ← GPIO 5
   Q4  4│ 74  │13  OE   ← GND
   Q5  5│ HC  │12  STCP ← GPIO 13
   Q6  6│ 595 │11  SHCP ← GPIO 6
   Q7  7│     │10  MR   ← 3.3V
  GND  8│     │ 9  Q7'  (daisy-chain, khong dung)
        └─────┘
```

## Config (config/config.yaml)

| Section | Cac key | Mo ta |
|---------|---------|-------|
| `cameras.gate` | enabled, device_id, resolution | Camera cong (bat/tat) |
| `cameras.overview` | enabled, device_id, resolution | Camera toan canh (bat/tat) |
| `servo` | enabled, pin, open_angle, close_angle, hold_time | Dieu khien barrier |
| `display` | enabled, data_pin, clock_pin, latch_pin, dig1_pin, dig2_pin | LED 74HC595 |
| `parking` | total_spots, mode | So cho + che do (all/whitelist) |
| `detection` | motion_threshold, spot_occupied_threshold, check_interval | Nguong phat hien |
| `recognition` | backend, detect_model, ocr_model | OCR config (tesseract/onnx) |
| `storage` | plates_dir, log_file | Duong dan luu tru |
| `web` | enabled, host, port | Web dashboard (bat/tat) |
| `debug` | enabled, test_images, fps | Debug mode: anh test thay camera |
| `direction` | line_a_y, line_b_y, min_contour_area | Virtual lines cho huong di |

## Quy uoc code

- Ngon ngu: Python 3.11+
- Coding style: PEP 8
- Tat ca module co the chay doc lap de test (`if __name__ == "__main__"`)
- Thread-safe: dung `threading.Lock` khi doc/ghi CSV tu nhieu thread
- Logging: dung module `logging` cua Python, ghi vao `logs/app.log`
- Config: doc tu `config/config.yaml` bang PyYAML
- Khong dung SQLite, chi dung CSV voi module `csv` cua Python
- GPIO: dung `gpiozero` lam chinh, fallback stub khi khong co hardware
- Camera: dung `cv2.VideoCapture` trong thread rieng, auto-reconnect khi mat ket noi
- OCR: dung Tesseract + pytesseract, nhieu phuong phap preprocessing, ho tro bien 1+2 dong
- AI inference: ONNX Runtime cho YOLOv8n model (optional)
- Cai dat: `pip install --break-system-packages` tren Pi 5 (Bookworm)

## Quy uoc dat ten

- File: snake_case (vd: `camera_manager.py`)
- Class: PascalCase (vd: `CameraStream`, `DatabaseManager`)
- Function/method: snake_case (vd: `read_frame()`, `open_barrier()`)
- Hang so: UPPER_SNAKE_CASE (vd: `MOTION_THRESHOLD`)
- CSV columns: snake_case

## Tech Stack (toi uu cho Pi 5)

| Tang | Cong nghe | Cai dat |
|------|-----------|---------|
| Image Processing | OpenCV 4.10 | apt (python3-opencv) |
| OCR Engine | Tesseract 5.5 + vie lang pack | apt |
| OCR Python | pytesseract | pip |
| AI Inference | ONNX Runtime (optional) | pip |
| GPIO | gpiozero (co san tren Pi OS) | apt |
| LED Display | 74HC595 + gpiozero | GPIO truc tiep, khong can driver |
| Web Dashboard | Flask | pip |
| Config | PyYAML | apt + pip |
| Data | CSV (built-in) | - |
| Camera | OpenCV VideoCapture | - |

## Luu y quan trong

- Moi thao tac doc/ghi CSV phai co lock (threading.Lock) vi nhieu thread cung truy cap
- Camera co auto-reconnect: 30 fail lien tiep -> thu reconnect 3 lan
- Servo phai dong barrier ve vi tri close khi ket thuc
- Log tat ca hanh dong quan trong (xe vao, xe ra, loi, ...)
- Anh bien so luu voi ten: `{timestamp}_{plate_number}.jpg`
- Web dashboard polling: status/spots moi 2s, log moi 5s
- Tat ca component co the bat/tat doc lap trong config.yaml (enabled: true/false)
- Debug mode: doi `debug.enabled: true` de dung anh test thay camera
