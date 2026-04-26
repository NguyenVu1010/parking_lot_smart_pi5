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
- **IR sensor FC-51** (cam bien tiem can) trigger luong scan tu dong khi xe vao
- Nhan dien bien so VN voi 3 backend (default: **Yolov5Recognizer** PyTorch + 2
  nano model .pt; alternatives: TesseractRecognizer, ONNXRecognizer). Ho tro
  bien 1 dong va 2 dong
- Trigger-based plate scanner (`OnDemandPlateScanner`): goi 1 lan -> 1 ket qua,
  dung cho HTTP API + IR sensor + button GPIO
- Phat hien cho trong/da do bang xu ly anh (edge detection trong ROI)
- Luu tru CSV tren the nho SD (khong dung SQLite)
- 10 cho do (A1-A5, B1-B5), co che do whitelist + cho tat ca vao
- 1 camera cong quan ly ca VAO va RA (phat hien huong di)
- Web dashboard Flask truy cap qua LAN (http://192.168.1.26:5000) voi
  realtime IR status, button manual trigger, debug modal hien YOLO bbox + OCR
- Che do debug: dung anh test thay camera that
- Graceful degradation: ca camera/servo/LED/IR/LCD chay stub mode khi thieu
  hardware -> app chay binh thuong, tu nhan thiet bi khi cam vao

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
├── modules/                     # Moi module = 1 subdir voi base.py (ABC) + impl
│   ├── CLAUDE.md
│   ├── __init__.py
│   ├── camera_manager/          # BaseCamera + USBCamera + MockCamera
│   ├── direction_detector/      # BaseDirectionDetector + MOG2DirectionDetector
│   ├── parking_detector/        # BaseParkingDetector + EdgeParkingDetector
│   ├── servo_controller/        # BaseServoController + PWMServoController + BarrierServo
│   ├── led_7_segment/           # BaseLEDDisplay + HC595Display (74HC595 daisy-chain)
│   ├── plate_recognition/       # BasePlateRecognizer + Contour + Tesseract + ONNX + YOLOv5 (default)
│   ├── plate_scanner/           # BasePlateScanner + OnDemandPlateScanner + IRTriggerHandler
│   ├── gate_cluster/            # GateCluster (servo + IR sensor + 2 LED) + MultiGateController
│   ├── lcd_display/             # I2CLCD (HD44780 + PCF8574) - optional
│   └── web_ui/                  # Flask dashboard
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
│   ├── generate_test_images.py  # Tao anh test voi bien so gia
│   ├── test_hc595_hardware.py   # Hardware test HC595 (9 pattern, CLI)
│   ├── setup_yolov5_pi5.sh      # Cai torch CPU + yolov5 cho YOLOv5 backend
│   └── compare_recognizers.py   # So sanh 3 backend tren 1 anh / thu muc
├── tests/
│   ├── test_db.py               # Database (5 tests)
│   ├── test_detection.py        # Direction + parking (7 tests)
│   ├── test_hardware.py         # Servo + LED smoke (6 tests)
│   ├── test_plate.py            # Plate recognition (6 tests)
│   ├── test_pipeline.py         # Pipeline integration (9 tests)
│   ├── test_led_hc595.py        # HC595 driver robustness + protocol (16 tests)
│   ├── test_camera.py           # USBCamera graceful + MockCamera (7 tests)
│   ├── test_plate_scanner.py    # OnDemandPlateScanner trigger flow (12 tests)
│   ├── test_yolov5_recognizer.py # Yolov5Recognizer + helpers (11 tests)
│   ├── test_ir_trigger.py       # IRTriggerHandler logic (14 tests)
│   ├── test_lcd.py              # I2CLCD protocol (4 tests)
│   ├── test_servo.py            # Servo + multi controller (29 tests)
│   └── test_gate_cluster.py     # GateCluster + IR + LED (multi tests)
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
Chup + nhan dien bien so (default Yolov5Recognizer):
  - YOLOv5n nano detect plate region (.pt)
  - YOLOv5n nano detect chars + parser 1-dong/2-dong
    |
Kiem tra quyen vao:
  - mode "all": chi can con cho trong
  - mode "whitelist": kiem tra vehicles.csv
    |
Mo/Dong servo barrier (tu dong dong sau hold_time giay)
    |
Ghi parking_log.csv + luu anh bien so vao data/plates/
```

**LUONG TRIGGER-BASED (moi)** - khi co IR sensor / button GPIO / HTTP trigger:
```
IR sensor activated (xe vao tam)
    |
IRTriggerHandler.__call__()
    |
Cooldown check (default 3s) -> bo qua neu trigger qua nhanh
    |
OnDemandPlateScanner.scan_now() -> camera.read() + recognize()
    |
Mode check: "all" hoac "whitelist" (db.is_whitelisted)
    |
Allowed -> db.log_entry + barrier.open_barrier()
Denied  -> log warning, KHONG mo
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
HC595Display.show_number(free) hien so cho trong (static, daisy-chain)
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
| `/api/plate/scan` | POST | Trigger scan qua scanner: camera + recognize + DB log + b64. Query `?action=IN\|OUT&log=true\|false` |
| `/api/plate/scan/debug` | POST | Detailed debug: raw frame + tat ca YOLO bbox (threshold 0.10) + 4 OCR attempts trace |
| `/api/plate/recent` | GET | Danh sach bien so da doc gan day |
| `/api/ir/status` | GET | Trang thai IR sensor (enabled, available, triggered_now) + stats handler |
| `/api/ir/trigger` | POST | Manual trigger IR handler tu web (test luong khong can IR vat ly). Tra 429 neu cooldown |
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
| 74HC595 CLK | GPIO 6 | Shift clock (shared qua chuoi) |
| 74HC595 LOAD | GPIO 13 | Storage clock / latch (shared) |
| IR sensor FC-51 OUT | GPIO 17 | Cam bien tiem can (active LOW) |

Chi 3 GPIO du dieu khien toan bo chuoi bao nhieu module cung duoc.

## So do dau noi 74HC595 daisy-chain (module UHMXE-595-2, common anode)

Moi module connector 5 chan (VCC/GND/DATA/CLK/LOAD). Module 1 DATA noi Pi;
module 2 DATA noi Q7' (serial out) cua module 1. CLK va LOAD shared.

```
Pi GPIO           Module 1 (gan Pi)         Module 2 (xa Pi)
-------           -----------------         ----------------
GPIO 5  (DATA) ─> DATA     Q7' (out) ─────> DATA     Q7' (ko noi)
GPIO 6  (CLK)  ─> CLK      CLK       ─────> CLK
GPIO 13 (LOAD) ─> LOAD     LOAD      ─────> LOAD
5V             ─> VCC                ─────> VCC
GND            ─> GND                ─────> GND
```

Driver bit-bang MSB first qua `gpiozero.DigitalOutputDevice`. **Static display** -
moi `show_number` shift `num_digits` byte + pulse LOAD, KHONG multiplex.

**Common anode**: module UHMXE-595-2 la CA. Config mac dinh `common_anode: true`.
Neu mua phai module CC, set `false` trong config.

**reverse_order**: set `true` neu thu tu trai-phai bi dao sau khi dau noi
(do internal wiring cua module).

### 74HC595 Pinout (DIP-16) - tham khao
```
        ┌──U──┐
   Q1  1│     │16  VCC (5V)
   Q2  2│     │15  Q0
   Q3  3│     │14  DS   ← DATA (tu Pi / chip truoc)
   Q4  4│ 74  │13  OE   ← GND (active LOW)
   Q5  5│ HC  │12  STCP ← LOAD
   Q6  6│ 595 │11  SHCP ← CLK
   Q7  7│     │10  MR   ← VCC (active LOW, tie HIGH)
  GND  8│     │ 9  Q7'  → DATA cua chip sau (daisy)
        └─────┘
```

## Config (config/config.yaml)

| Section | Cac key | Mo ta |
|---------|---------|-------|
| `cameras.gate` | enabled, device_id, resolution | Camera cong (bat/tat) |
| `cameras.overview` | enabled, device_id, resolution | Camera toan canh (bat/tat) |
| `servo` | enabled, pin, open_angle, close_angle, hold_time | Dieu khien barrier |
| `led_7_segment` | enabled, data_pin, clock_pin, load_pin, num_digits, common_anode, reverse_order | LED 74HC595 daisy-chain |
| `parking` | total_spots, mode | So cho + che do (all/whitelist) |
| `detection` | motion_threshold, spot_occupied_threshold, check_interval | Nguong phat hien |
| `recognition` | backend, detect_model, ocr_model, ocr_conf | OCR config (tesseract/onnx/yolov5 - default: yolov5) |
| `storage` | plates_dir, log_file | Duong dan luu tru |
| `web` | enabled, host, port | Web dashboard (bat/tat) |
| `debug` | enabled, test_images, fps | Debug mode: anh test thay camera |
| `direction` | line_a_y, line_b_y, min_contour_area | Virtual lines cho huong di |
| `gate` | continuous_detection, default_action | Bat/tat GatePipeline cu (motion-based) |
| `gate.ir_sensor` | enabled, pin, invert, bounce_time, cooldown | IR sensor FC-51 trigger flow |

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
- OCR: 3 backend - Yolov5Recognizer (default, PyTorch), TesseractRecognizer, ONNXRecognizer. Tat ca ho tro bien 1+2 dong
- Setup YOLOv5 backend tren Pi 5: `bash tools/setup_yolov5_pi5.sh` (cai torch CPU + yolov5 package)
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
| AI Inference (ONNX) | ONNX Runtime (optional, cho ONNXRecognizer) | pip |
| AI Inference (PyTorch) | torch CPU + yolov5 (default Yolov5Recognizer) | pip via tools/setup_yolov5_pi5.sh |
| GPIO | gpiozero (co san tren Pi OS) | apt |
| LED Display | 74HC595 + gpiozero | GPIO truc tiep, khong can driver |
| Web Dashboard | Flask | pip |
| Config | PyYAML | apt + pip |
| Data | CSV (built-in) | - |
| Camera | OpenCV VideoCapture | - |

## Luu y quan trong

- Moi thao tac doc/ghi CSV phai co lock (threading.Lock) vi nhieu thread cung truy cap
- Camera co auto-reconnect: 30 fail lien tiep -> thu reconnect 3 lan. KHONG raise khi init thieu device, thread thu open lai moi 5s (graceful, cho cam vao se tu nhan)
- Servo phai dong barrier ve vi tri close khi ket thuc
- Log tat ca hanh dong quan trong (xe vao, xe ra, loi, ...)
- Anh bien so luu voi ten: `{timestamp}_{plate_number}.jpg`
- Web dashboard polling: status/spots moi 2s, ir/status moi 1.5s, log moi 5s
- Tat ca component co the bat/tat doc lap trong config.yaml (enabled: true/false)
- Debug mode: doi `debug.enabled: true` de dung anh test thay camera
- **PHAI dung `venv/bin/python main.py`** chu khong phai system python - yolov5/torch chi cai trong venv. Dashboard hien banner do canh bao neu recognizer khong load duoc.

## Cai dat & Chay

```bash
# 1. Setup co ban (system pkg + tesseract)
bash setup.sh

# 2. Cai YOLOv5 backend (DEFAULT) - bat buoc cho default config
bash tools/setup_yolov5_pi5.sh   # cai torch CPU + yolov5 + verify

# 3. Chay (LUON dung venv python)
./venv/bin/python main.py
# hoac
source venv/bin/activate && python main.py

# 4. Web dashboard
http://localhost:5000           # local
http://192.168.1.26:5000        # tu LAN khac
```
