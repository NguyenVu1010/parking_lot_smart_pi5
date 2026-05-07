# PLsm - He thong bai do xe thong minh

## Moi truong phat trien

Thu muc nay duoc mount truc tiep voi Raspberry Pi 5 qua SSHFS - code edit tren
may local nhung chay truc tiep tren Pi 5. Moi thay doi file co hieu luc ngay.
SSH: `ssh pi5@raspberrypi.local` | IP: `192.168.1.26`
Doc `logs/app.log` de theo doi hoat dong he thong dang chay tren Pi.

## Tong quan

He thong bai do xe thong minh chay tren Raspberry Pi 5 voi **2 cong vat ly
doc lap song song** (gate_in vao + gate_out ra). Moi cong = 1 cum cum cong
(`GateCluster`) gom servo + IR + 2 LED, kem 1 camera USB rieng + 1 plate
scanner + 1 IR trigger handler. Tat ca event-driven qua IR sensor (KHONG
polling thread cho gate).

Component:
- **3 USB camera** doc lap, bat/tat tu config: `gate_in`, `gate_out`, `overview`
- **2 GateCluster** qua `MultiGateController`: moi cum servo PWM + IR FC-51 +
  LED do (closed) + LED xanh (open). gate_in giu safety_hold (khong dong khi
  IR trigger - tranh ket xe); gate_out tat (xe chi ra)
- **2 OnDemandPlateScanner** (1 cho gate_in, 1 cho gate_out) - chup + OCR
  on-demand khi IR trigger
- **2 IRTriggerHandler** (action=`IN`/`OUT`) - glue: scan -> mode check ->
  cluster.open() (auto-close hold_time)
- **HC595Display** (LED 7 doan qua chuoi 74HC595 daisy-chain, 3 GPIO) hien
  so cho trong
- **LCD I2C 16x2** (HD44780 + PCF8574, optional - text chi tiet)
- Recognizer VN voi 3 backend (default: **Yolov5Recognizer** PyTorch + 2
  nano model .pt; alternatives: TesseractRecognizer, ONNXRecognizer)
- Phat hien cho trong/da do bang xu ly anh (Canny edge density trong ROI)
- Luu tru CSV tren the nho SD (KHONG dung SQLite)
- 10 cho do (A1-A5, B1-B5), che do whitelist hoac cho tat ca vao
- Web dashboard Flask qua LAN (http://192.168.1.26:5000) voi MJPEG stream
  cho **ca 2 cong**, manual control per-gate, debug modal hien YOLO bbox + OCR
- Retention scheduler: tu dong xoa log + anh bien so cu hon N ngay
- Che do debug: dung anh test thay camera that
- **Graceful degradation**: ca camera/servo/LED/IR/LCD chay stub mode khi
  thieu hardware -> app chay binh thuong, tu nhan thiet bi khi cam vao

## Kien truc luong (event-driven, KHONG polling)

```
                 gate_in (cong VAO)               gate_out (cong RA)
                 -----------------                ------------------
USB cam_gate_in (device 0)                       USB cam_gate_out (device 2)
       │                                                │
IR sensor trigger (xe toi)                       IR sensor trigger (xe toi)
       │ (gpiozero callback thread)                     │ (gpiozero callback thread)
GateCluster._on_ir_triggered fan-out             GateCluster._on_ir_triggered fan-out
       │                                                │
IRTriggerHandler(action="IN")                    IRTriggerHandler(action="OUT")
   - cooldown 3s                                    - cooldown 3s
   - OnDemandPlateScanner(cam_gate_in)              - OnDemandPlateScanner(cam_gate_out)
   - mode check: all | whitelist                    - mode check
   - DB log_entry("IN")                             - DB log_entry("OUT")
   - cluster.open()  --> servo + LED xanh on        - cluster.open()  --> servo + LED xanh on
                         + auto-close timer                              + auto-close timer
                                  │                                                │
                                  └─────────── Cleanup khi exit ──────────────────┘
                                          (MultiGateController.cleanup())

         Song song:
           ParkingThread (polling 2s):  cam_overview -> EdgeParkingDetector
                                          -> spots CSV -> HC595Display.show_number
           WebThread:                    Flask 0.0.0.0:5000 (REST + MJPEG)
           RetentionThread (daemon):     interval 24h -> xoa log + anh > 30 ngay
```

## Cau truc thu muc

```
parking_lot_smart_pi5/
├── CLAUDE.md                     # File nay - mo ta toan bo du an
├── readme.md                     # User-facing doc
├── main.py                       # Entry point -> ParkTerm().run()
├── park_term.py                  # Orchestrator: 2-gate IR-driven + ParkingThread + WebThread
├── requirements.txt              # Python deps (Pi 5 Bookworm)
├── setup.sh                      # System setup (apt + pip --break-system-packages)
├── run_tests.sh                  # Chay 14 file test (~100+ tests)
├── .claude/settings.json
├── config/
│   ├── CLAUDE.md
│   ├── config.yaml               # cameras (3) + gates (2) + led + parking + recognition + ...
│   └── parking_map.json          # ROI 10 cho do (A1-A5, B1-B5) - polygon
│                                  #   {id, label, polygon: [[x,y],...] >=3 dinh}
│                                  #   (back-compat: x1/y1/x2/y2 auto-upgrade 4-vertex)
├── modules/                      # 10 module: subdir voi base.py (ABC) + impl
│   ├── __init__.py
│   ├── CLAUDE.md
│   ├── camera_manager/           # BaseCamera + USBCamera + MockCamera
│   ├── direction_detector/       # MOG2 (LEGACY - khong dung trong default 2-gate)
│   ├── parking_detector/         # BaseParkingDetector + EdgeParkingDetector
│   ├── servo_controller/         # BaseServoController + PWMServoController
│   │                             #   + BarrierServo + MultiServoController
│   ├── led_7_segment/            # BaseLEDDisplay + HC595Display (74HC595 daisy-chain)
│   ├── plate_recognition/        # Tesseract + ONNX + YOLOv5 + factory
│   ├── plate_scanner/            # BasePlateScanner + OnDemandPlateScanner
│   │                             #   + IRTriggerHandler
│   ├── gate_cluster/             # GateCluster (servo+IR+2LED) + IRSensor + StatusLED
│   │                             #   + MultiGateController
│   ├── lcd_display/              # I2CLCD (HD44780 + PCF8574, optional)
│   └── web_ui/                   # Flask dashboard cho 2 cong
├── database/
│   ├── CLAUDE.md
│   ├── __init__.py
│   ├── db_manager.py             # CSV CRUD, thread-safe lock
│   └── retention.py              # RetentionScheduler
├── data/
│   ├── vehicles.csv              # Whitelist
│   ├── parking_log.csv           # Log vao/ra
│   ├── parking_spots.csv         # Trang thai cho
│   ├── plates/                   # Anh bien so da crop
│   ├── test_images/              # Anh test cho debug mode
│   └── models/                   # YOLOv5 nano models (.pt)
│       ├── LP_detector_nano_61.pt
│       └── LP_ocr_nano_62.pt
├── tools/                        # CLI tools (chay tay)
│   ├── CLAUDE.md
│   ├── generate_synthetic_parking_data.py
│   ├── train_parking_classifier.py
│   ├── generate_test_images.py
│   ├── compare_recognizers.py
│   ├── test_hc595_hardware.py
│   ├── test_lcd_hardware.py
│   ├── test_gate_cluster_hardware.py
│   └── test_gate_scenarios.py
│   # Setup yolov5 + udev camera + systemd da gom vao setup.sh o root
├── tests/                        # 14 file, ~100+ tests
│   └── ... (xem `run_tests.sh`)
└── logs/
    └── app.log                   # RotatingFileHandler (2MB x 5 backup)
```

## Threads chinh (chay song song trong `park_term.py`)

| Thread | Role | Cycle |
|--------|------|-------|
| **gpiozero callback (gate_in.IR)** | IR trigger -> handler IN -> scan + open gate_in | event-driven |
| **gpiozero callback (gate_out.IR)** | IR trigger -> handler OUT -> scan + open gate_out | event-driven |
| **ParkingThread** | overview cam -> spots -> HC595 LED | poll `check_interval` (2s) |
| **WebThread** | Flask 0.0.0.0:5000 (REST + 4 MJPEG stream) | request-driven |
| **RetentionThread** (daemon) | Xoa log + anh cu > keep_days | poll `interval_hours` (24h) |
| **GateCluster auto-close Timer** | sau hold_time tu dong dong gate | one-shot |
| **USBCamera reader** (1 per cam, daemon) | doc frame VideoCapture, auto-reconnect | continuous |

KHONG co GatePipeline polling thread - cong hoat dong fully event-driven
qua IR sensor + handler.

## Web Dashboard API

### Endpoint chinh (per-gate)

| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/` | GET | Dashboard HTML |
| `/api/status` | GET | Tong hop: free/total spots, mode, **gates** dict (state/IR per gate), cameras, recognizer |
| `/api/gates` | GET | List 2 gate + state + obstacle |
| `/api/gates/<name>/open\|close\|toggle` | POST | Dieu khien 1 gate cu the |
| `/api/gates/<name>/status` | GET | State + IR + scanner san sang |
| `/api/plate/scan?gate=gate_in\|gate_out&action=IN\|OUT&log=true` | POST | Scan tu cam tuong ung + log + b64 |
| `/api/plate/scan/debug?gate=...` | POST | Detailed scan: raw frame + tat ca YOLO bbox + 4 OCR attempt |
| `/api/ir/<name>/status` | GET | IR + handler stats cua 1 gate |
| `/api/ir/<name>/trigger` | POST | Manual fire handler (test khi ko co IR vat ly) |
| `/video/gate_in`, `/video/gate_out` | GET | MJPEG stream raw |
| `/video/gate_in/detect`, `/video/gate_out/detect` | GET | MJPEG + bbox annotated |
| `/video/overview` | GET | MJPEG cam toan canh |

### Endpoint chung (khong gan voi gate)

| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/api/spots`, `/api/log`, `/api/active` | GET | Spot/log/active |
| `/api/vehicles` | GET / POST | Whitelist (xem / them) |
| `/api/vehicles/<plate>` | DELETE | Xoa khoi whitelist |
| `/api/mode` | GET / PUT | Doc / doi mode (apply cho ca 2 ir_handlers) |
| `/api/plate/recent` | GET | Bien so doc gan day (dong moi entry co `gate`) |
| `/api/store/status\|clear` | GET / POST | Quan ly retention + clear log/plates |
| `/api/store/retention/run` | POST | Force retention chay 1 lan |
| `/plates/<filename>` | GET | Serve anh bien so |

### Back-compat alias (tro ve gate_in)

`/api/barrier/open|close`, `/api/ir/status`, `/api/ir/trigger`,
`/video/gate`, `/video/gate/detect`. Dashboard cu van work.

## Database (CSV files)

KHONG dung SQLite. `DatabaseManager` boc `threading.Lock`.

| File | Cot |
|------|-----|
| `data/vehicles.csv` | `plate_number, owner_name, registered_at` |
| `data/parking_log.csv` | `plate_number, action, image_path, timestamp` |
| `data/parking_spots.csv` | `id, label, is_occupied, x1, y1, x2, y2, updated_at` |

`RetentionScheduler` xoa log + anh > `retention.keep_days` ngay.

## GPIO Pin Assignment (BCM, lieu ke kem BOARD pin)

Dat trong `config/config.yaml` -> doi tu config khong sua code.

| Cum / Thiet bi | BCM | BOARD | Ghi chu |
|----------------|-----|-------|---------|
| **gate_in** servo | 18 | pin 12 | Hardware PWM0 |
| **gate_in** IR FC-51 OUT | 17 | pin 11 | active LOW |
| **gate_in** LED do (closed) | 22 | pin 15 | |
| **gate_in** LED xanh (open) | 23 | pin 16 | |
| **gate_out** servo | 12 | pin 32 | PWM0 alt |
| **gate_out** IR FC-51 OUT | 16 | pin 36 | |
| **gate_out** LED do | 20 | pin 38 | |
| **gate_out** LED xanh | 21 | pin 40 | |
| 74HC595 DATA | 5 | pin 29 | shared chuoi daisy |
| 74HC595 CLK | 6 | pin 31 | shared |
| 74HC595 LOAD | 13 | pin 33 | shared |
| LCD I2C SDA (optional) | 2 | pin 3 | I2C-1 SDA |
| LCD I2C SCL (optional) | 3 | pin 5 | I2C-1 SCL |

## So do dau noi 74HC595 daisy-chain

```
Pi GPIO           Module 1 (gan Pi)         Module 2 (xa Pi)
-------           -----------------         ----------------
GPIO 5  (DATA) ─> DATA     Q7' (out) ─────> DATA     Q7' (ko noi)
GPIO 6  (CLK)  ─> CLK      CLK       ─────> CLK
GPIO 13 (LOAD) ─> LOAD     LOAD      ─────> LOAD
5V             ─> VCC                ─────> VCC
GND            ─> GND                ─────> GND
```

Bit-bang MSB qua `gpiozero.DigitalOutputDevice`. Static, KHONG multiplex.
Module UHMXE-595-2 la common anode -> `common_anode: true`.

## Config (`config/config.yaml`)

| Section | Key | Mo ta |
|---------|-----|-------|
| `cameras.gate_in` | enabled, device_id, resolution | Cam cong VAO. `device_id` = int (vd 0) HOAC str path (vd `/dev/cam_gate_in`) |
| `cameras.gate_out` | enabled, device_id, resolution | Cam cong RA |
| `cameras.overview` | enabled, device_id, resolution | Cam toan canh |
| `gates.gate_in` | enabled, servo_pin, ir_pin, red_led_pin, green_led_pin, open_angle, close_angle, hold_time, ir_invert, ir_bounce_time, safety_hold_on_obstacle, cooldown | Cum cong VAO |
| `gates.gate_out` | (cac key tuong tu) | Cum cong RA. `safety_hold_on_obstacle: false` (xe ra khong can check) |
| `led_7_segment` | enabled, data_pin, clock_pin, load_pin, num_digits, common_anode, reverse_order | HC595 daisy-chain |
| `parking` | total_spots, mode | So cho + che do (all/whitelist) |
| `detection` | backend (edge\|cnn), spot_occupied_threshold (edge), cnn_model, cnn_confidence, cnn_image_size, check_interval | ParkingPipeline (overview cam). `cnn` backend = MobileNetV3 binary classifier - robust voi anh sang/bong/uot |
| `recognition` | backend, detect_model, ocr_model, ocr_conf | OCR (default `yolov5`) |
| `storage` | plates_dir, log_file | Duong dan |
| `retention` | enabled, keep_days, interval_hours | Auto clear log + anh cu |
| `web` | enabled, host, port | Flask dashboard |
| `debug` | enabled, test_images, fps | Debug mode |

## Pattern modules - subdir + abstract base

Moi `modules/<name>/`:
- `base.py`: ABC - hop dong API
- 1+ file concrete impl ke thua base
- `__init__.py`: re-export public
- `CLAUDE.md`: huong dan rieng

Mo rong = them file ke thua base, KHONG sua impl cu.

## Tech Stack (toi uu cho Pi 5)

| Tang | Cong nghe | Cai dat |
|------|-----------|---------|
| Image Processing | OpenCV 4.10 (headless) | apt python3-opencv hoac pip opencv-python-headless |
| OCR Engine (fallback) | Tesseract 5.5 + vie lang pack | apt |
| OCR Python (fallback) | pytesseract | pip |
| AI Inference (default) | torch CPU + yolov5 | pip via `setup.sh` (phase yolov5) |
| AI Inference (alt) | ONNX Runtime | pip |
| GPIO | gpiozero | apt |
| LED 7-doan | 74HC595 daisy-chain (bit-bang MSB, static) | GPIO truc tiep |
| LCD (optional) | HD44780 + PCF8574 I2C, smbus/smbus2 | apt python3-smbus / pip smbus2 |
| Web | Flask | pip |
| Config | PyYAML | apt + pip |
| Data | CSV (built-in) | - |
| Camera | OpenCV VideoCapture (USB) | - |

## Quy uoc code

- Python 3.11+, PEP 8
- Moi module chay doc lap (`if __name__ == "__main__"`)
- Thread-safe: `threading.Lock` / `RLock` cho shared state
- Logging chuan, KHONG `print()` trong production
- Khong SQLite - CSV
- GPIO: `gpiozero`, fallback stub khi thieu hardware
- Public hardware method KHONG raise - tra False/None va log
- Cai dat tren Pi 5 Bookworm: `pip install --break-system-packages`

## Quy uoc dat ten

- File: snake_case
- Class: PascalCase (`USBCamera`, `GateCluster`, `IRTriggerHandler`)
- Function/method: snake_case
- Hang so: UPPER_SNAKE_CASE
- ABC: prefix `Base` (`BaseCamera`, `BaseGateCluster`)

## Cai dat & Chay

```bash
# 1. All-in-one (apt + pip + yolov5 + verify, prompt udev + systemd)
bash setup.sh

# 2. Chay
python3 main.py

# 3. Web
http://192.168.1.26:5000
```

Sub-phase: `--minimal` (skip udev/systemd), `--skip-apt/--skip-yolo`,
`--udev / --udev-show / --udev-uninstall`, `--systemd / --systemd-uninstall`.

## Luu y quan trong

- Moi op CSV PHAI co lock (threading.Lock)
- Camera auto-reconnect: 30 fail -> retry 3 lan, KHONG raise khi init thieu device
- GateCluster cleanup: cancel auto-close timer + servo ve close + LED off
- Anh bien so luu: `{timestamp}_{plate_number}.jpg`
- Polling dashboard: status/spots 2s, ir/status 1.5s, log 5s
- Tat ca component bat/tat doc lap qua `enabled: true/false`
- Debug mode: `debug.enabled: true` -> 2 cam thay bang test image cycler
- Mo rong: tao file moi ke thua `base.py`, KHONG sua impl cu
- Recognizer load fail -> log error + banner do tren web. Kiem tra:
  (1) deps cai dat (yolov5 + torch)
  (2) model file ton tai (`data/models/*.pt`)
  (3) chay dung Python (system hoac venv tuy noi cai deps)

## Deploy + bao mat

`setup.sh` la 1 file lam tat ca (apt + pip + YOLOv5 + udev camera + systemd
+ verify). Idempotent.

- **Full setup (interactive)**: `bash setup.sh` -> cai apt+pip+yolov5,
  prompt cai udev + systemd.
- **Fix cong USB camera (RECOMMENDED)**: `sudo bash setup.sh --udev`
  -> sinh `/etc/udev/rules.d/99-parking-cameras.rules` map USB physical port
  (KERNELS path) -> `/dev/cam_gate_in / cam_gate_out / cam_overview` symlinks.
  Reboot/hotplug an toan, khong shuffle role. `--udev-show` xem trang thai,
  `--udev-uninstall` go bo. Cam vao cong sai -> symlink khong xuat hien ->
  app warn + camera o pending mode.
- **Auto-start**: `sudo bash setup.sh --systemd` cai service unit
  (inline trong setup.sh, Restart=always, TimeoutStopSec=30s du cho cleanup
  barrier + LED + camera). Go bo: `sudo bash setup.sh --systemd-uninstall`.
- **Bao mat**: Web Flask KHONG co auth tren cac endpoint thay doi state:
  `/api/gates/*/open|close|toggle`, `/api/barrier/*`, `/api/mode` PUT,
  `/api/vehicles` POST/DELETE, `/api/store/clear`, `/api/ir/*/trigger`.
  **Deploy CHI trong LAN tin cay.** Khi expose ra ngoai: dung reverse proxy
  (nginx/Caddy + basic auth + HTTPS), VPN (WireGuard/Tailscale), hoac
  implement Flask-Login + CSRF token (chua co).
- `direction_detector` (MOG2) module van con nhung KHONG dung trong default
  2-gate config; co the giu lam alternative cho he 1-gate kieu cu.
