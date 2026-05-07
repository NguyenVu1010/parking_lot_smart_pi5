# PLsm - He thong bai do xe thong minh (2-gate)

## Moi truong phat trien

Thu muc nay duoc mount voi Raspberry Pi 5 qua SSHFS. Code edit tren may local
nhung chay truc tiep tren Pi 5. SSH: `ssh pi5@raspberrypi.local` |
IP: `192.168.1.26` | Web: `http://192.168.1.26:5000` | Log: `logs/app.log`.

## Tong quan

He thong bai do xe thong minh chay tren Raspberry Pi 5 voi **2 cong vat ly
doc lap song song**:

- **Cong VAO (`gate_in`)**: 1 USB cam + servo barrier + IR FC-51 + LED do/xanh
- **Cong RA (`gate_out`)**: 1 USB cam + servo + IR + LED do/xanh
- **Camera toan canh (`overview`)** (optional): theo doi 10 cho do.
  Vung ROI cua moi cho do la **polygon (>=3 dinh)** - cau hinh truc tiep
  qua web (tab "Map editor"): cham diem de ve, keo dinh de chinh.
- **LED 7 doan** qua chuoi 74HC595 daisy-chain (3 GPIO du chuoi N module) -
  hien so cho trong
- **LCD I2C 16x2** (HD44780 + PCF8574, optional): hien text chi tiet

Hoat dong **event-driven**: IR sensor cua moi cong trigger -> handler scan
plate -> kiem tra mode (`all` hoac `whitelist`) -> `cluster.open()`
(auto-close sau hold_time). KHONG dung MOG2 direction detect (he cu 1-cong);
KHONG can polling thread cho gate.

Backend OCR: **Yolov5Recognizer** PyTorch + 2 nano model `.pt` (default).
Alternatives: Tesseract, ONNX Runtime. Ho tro bien 1 dong va 2 dong.

CSV tren the nho SD (KHONG dung SQLite). 10 cho do (A1-A5, B1-B5).
Web Flask qua LAN voi MJPEG cho ca 2 cong, manual control per-gate, debug
modal hien YOLO bbox + OCR. Auto retention xoa log + anh cu.

**Graceful degradation**: cam/servo/LED/IR/LCD chay stub khi thieu hardware.

## Kien truc luong

```
                 gate_in (VAO)                     gate_out (RA)
                 -------------                     -------------
USB cam (device 0)                               USB cam (device 2)
       │                                                │
IR sensor (xe toi)                               IR sensor (xe toi)
       │ (gpiozero callback)                            │ (gpiozero callback)
GateCluster._on_ir_triggered                     GateCluster._on_ir_triggered
       │                                                │
IRTriggerHandler(action="IN")                    IRTriggerHandler(action="OUT")
   - cooldown 3s                                    - cooldown 3s
   - OnDemandPlateScanner                           - OnDemandPlateScanner
   - mode check (all|whitelist)                     - mode check
   - DB log_entry("IN")                             - DB log_entry("OUT")
   - cluster.open()                                 - cluster.open()
        servo + LED xanh                                servo + LED xanh
        + Timer(hold_time) -> auto close                + Timer(hold_time) -> auto close


   ParkingThread (poll 2s):  cam_overview -> EdgeParkingDetector -> spots CSV
                                          -> HC595Display.show_number(free)
   WebThread:                Flask 0.0.0.0:5000 (REST + 4 MJPEG stream)
   RetentionThread:          interval 24h -> xoa log + anh > 30 ngay
```

## Cau truc thu muc

```
parking_lot_smart_pi5/
├── CLAUDE.md                     # Mo ta toan bo du an cho AI assistant
├── readme.md                     # File nay - user-facing doc
├── main.py                       # Entry point -> ParkTerm().run()
├── park_term.py                  # Orchestrator: 2-gate IR-driven + Parking + Web
├── requirements.txt
├── setup.sh                      # All-in-one: apt + pip + yolov5 + udev camera + systemd
├── run_tests.sh                  # 14 file test (~100+ tests)
├── config/
│   ├── CLAUDE.md
│   ├── config.yaml               # cameras (3) + gates (2) + led + parking + recognition
│   └── parking_map.json          # Toa do ROI 10 cho do
├── modules/                      # 10 module: subdir + base.py (ABC) + impl
│   ├── camera_manager/           # BaseCamera + USBCamera + MockCamera
│   ├── direction_detector/       # MOG2 (LEGACY, khong dung default)
│   ├── parking_detector/         # EdgeParkingDetector
│   ├── servo_controller/         # PWMServoController + BarrierServo + MultiServoController
│   ├── led_7_segment/            # HC595Display (74HC595 daisy-chain)
│   ├── plate_recognition/        # Tesseract + ONNX + YOLOv5 + factory
│   ├── plate_scanner/            # OnDemandPlateScanner + IRTriggerHandler
│   ├── gate_cluster/             # GateCluster (servo+IR+2LED) + MultiGateController
│   ├── lcd_display/              # I2CLCD (HD44780 + PCF8574, optional)
│   └── web_ui/                   # Flask dashboard cho 2 cong
├── database/
│   ├── db_manager.py             # CSV CRUD, thread-safe
│   └── retention.py              # RetentionScheduler
├── data/
│   ├── vehicles.csv              # Whitelist
│   ├── parking_log.csv           # Log vao/ra
│   ├── parking_spots.csv         # Trang thai cho
│   ├── plates/                   # Anh bien so da crop
│   ├── test_images/              # Anh test cho debug mode
│   └── models/                   # YOLOv5 nano models (.pt)
├── tools/
│   ├── generate_synthetic_parking_data.py  # Sinh data train CNN parking detector
│   ├── train_parking_classifier.py         # Train MobileNetV3-Small
│   ├── generate_test_images.py             # Anh test bien so cho debug mode
│   ├── compare_recognizers.py
│   ├── test_hc595_hardware.py
│   ├── test_lcd_hardware.py
│   ├── test_gate_cluster_hardware.py
│   └── test_gate_scenarios.py
├── tests/                        # 14 file, ~100+ tests
│   ├── test_db.py
│   ├── test_retention.py
│   ├── test_camera.py
│   ├── test_detection.py
│   ├── test_hardware.py
│   ├── test_servo.py
│   ├── test_led_hc595.py
│   ├── test_lcd.py
│   ├── test_gate_cluster.py
│   ├── test_ir_trigger.py
│   ├── test_plate.py
│   ├── test_plate_scanner.py
│   ├── test_yolov5_recognizer.py
│   └── test_pipeline.py
└── logs/
    └── app.log                   # RotatingFileHandler (2MB x 5 backup)
```

## Threads chay song song

| Thread | Role | Cycle |
|--------|------|-------|
| gpiozero callback (gate_in IR) | scan + open gate_in | event-driven |
| gpiozero callback (gate_out IR) | scan + open gate_out | event-driven |
| ParkingThread | overview cam -> spots -> HC595 LED | poll 2s |
| WebThread | Flask REST + 4 MJPEG stream | request-driven |
| RetentionThread | xoa log + anh cu | poll 24h |
| GateCluster Timer | auto-close sau hold_time | one-shot |
| USBCamera reader (per cam) | doc frame, auto-reconnect | continuous |

## Web Dashboard API

### Per-gate
| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/` | GET | Dashboard HTML |
| `/api/status` | GET | Tong hop: free/total, mode, gates dict, cameras, recognizer |
| `/api/gates` | GET | List ca 2 gate + state |
| `/api/gates/<name>/open\|close\|toggle` | POST | Dieu khien 1 gate cu the |
| `/api/gates/<name>/status` | GET | State + IR + scanner |
| `/api/plate/scan?gate=...&action=IN\|OUT&log=true` | POST | Scan tu cam tuong ung + log |
| `/api/plate/scan/debug?gate=...` | POST | YOLO bbox + 4 OCR attempt trace |
| `/api/ir/<name>/status` | GET | IR + handler stats |
| `/api/ir/<name>/trigger` | POST | Manual fire (test khi ko co IR vat ly) |
| `/video/gate_in`, `/video/gate_out` | GET | MJPEG raw |
| `/video/gate_in/detect`, `/video/gate_out/detect` | GET | MJPEG + bbox |
| `/video/overview` | GET | MJPEG cam toan canh |

### Chung
| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/api/spots`, `/api/log`, `/api/active` | GET | - |
| `/api/vehicles`, `/api/vehicles/<plate>` | GET / POST / DELETE | Whitelist |
| `/api/mode` | GET / PUT | Apply cho ca 2 ir_handlers |
| `/api/plate/recent` | GET | Co them field `gate` per entry |
| `/api/store/status\|clear` | GET / POST | Quan ly retention + clear |
| `/api/store/retention/run` | POST | Force retention 1 lan |
| `/plates/<filename>` | GET | Serve anh |
| `/api/snapshot/<cam>` | GET | 1 JPEG frame (cho map editor canvas) |
| `/api/parking-map` | GET / PUT | Spots polygon + threshold (live reload) |
| `/api/parking-map/preview` | GET | Detect 1 lan, tra `edge_count` per spot |
| `/api/detection/threshold` | GET / PUT | Threshold runtime + persist |

Back-compat alias: `/api/barrier/open|close`, `/api/ir/status`,
`/api/ir/trigger`, `/video/gate`, `/video/gate/detect` -> tro ve gate_in.

### Tab Map editor (cau hinh ROI + threshold qua web, khong restart)

Tab thu 4 trong dashboard. **2 mode**:

- **Edit** (default): click polygon de chon -> keo cham tron tai dinh (vertex
  handles) de keo dinh; keo than polygon de di chuyen ca vung. Nut `x` xoa
  spot. Phim Delete xoa spot dang chon.
- **Ve vung moi (cham diem)**: bam tung diem tren snapshot -> Hoan tat
  (Enter / double-click / nut). ESC de huy. Toi thieu 3 dinh.

Threshold tuner: slider 1-500 + nut **Preview live** -> chay detect 1 lan,
hien `edge_count` thuc te per spot ngay trong bang -> biet threshold bao
nhieu la dung. **Persist** checkbox: ghi `data/runtime_overrides.json`
de giu sau restart (KHONG sua `config.yaml` -> giu nguyen comment).

## Database (CSV)

| File | Cot |
|------|-----|
| `data/vehicles.csv` | `plate_number,owner_name,registered_at` |
| `data/parking_log.csv` | `plate_number,action,image_path,timestamp` |
| `data/parking_spots.csv` | `id,label,is_occupied,x1,y1,x2,y2,updated_at` |

## GPIO Pin Assignment (BCM kem BOARD pin)

Doi tu `config/config.yaml`, khong sua code.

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

## Config (`config/config.yaml`)

| Section | Mo ta |
|---------|-------|
| `cameras.gate_in/gate_out/overview` | enabled, device_id (int OR `/dev/cam_<role>` symlink), resolution per cam |
| `gates.gate_in/gate_out` | enabled, servo_pin, ir_pin, red_led_pin, green_led_pin, open_angle, close_angle, hold_time, ir_invert, ir_bounce_time, safety_hold_on_obstacle, cooldown |
| `led_7_segment` | enabled, data_pin, clock_pin, load_pin, num_digits, common_anode, reverse_order |
| `parking` | total_spots, mode (all\|whitelist) |
| `detection` | spot_occupied_threshold, check_interval |
| `recognition` | backend (yolov5\|onnx\|tesseract), detect_model, ocr_model, ocr_conf |
| `storage` | plates_dir, log_file |
| `retention` | enabled, keep_days, interval_hours |
| `web` | enabled, host, port |
| `debug` | enabled, test_images, fps |

## Cai dat & Chay

### One-shot setup (Pi 5 Bookworm)

`setup.sh` lam tat ca trong 1 file: apt deps + pip + YOLOv5 (torch CPU) +
udev camera mapping + systemd auto-start + verify. Idempotent.

```bash
bash setup.sh
# -> tu dong: apt + pip + yolov5 + verify imports
# -> hoi: cai udev camera mapping? [y/N]      (can sudo, huong dan neu chua)
# -> hoi: cai systemd auto-start?     [y/N]

# Cac phase rieng le (chay khi can):
sudo bash setup.sh --udev               # CHI map cong USB camera (interactive wizard)
bash setup.sh --udev-show               # xem mapping camera hien tai (khong can sudo)
sudo bash setup.sh --udev-uninstall     # go udev rule
sudo bash setup.sh --systemd            # CHI cai/restart systemd
sudo bash setup.sh --systemd-uninstall  # go systemd
sudo bash setup.sh --systemd --user pi5 # override user (default = $SUDO_USER)

# Skip flag:
bash setup.sh --minimal                 # apt+pip+yolov5, KHONG hoi udev/systemd
bash setup.sh --skip-yolo               # khong cai YOLOv5 (dung tesseract/onnx)
bash setup.sh --skip-apt --skip-yolo    # chi pip (nhanh khi re-setup)
```

### Chay manual (test truoc khi cai systemd)

```bash
python3 main.py
# Web: http://192.168.1.26:5000  (hoac http://localhost:5000)
# Ctrl+C de stop
```

### Fix cong USB vat ly cho moi camera (KHUYEN NGHI cho production)

`/dev/video0/2/4` shuffle khi reboot/hotplug -> dan toi camera "lan role".
Pi 5 co 4 cong USB vat ly (2x USB 3.0 + 2x USB 2.0), moi cong co duong
kernel path **on dinh**. Phase `--udev` cua `setup.sh` sinh udev rule
fix cong USB -> symlink role:

```bash
sudo bash setup.sh --udev
# Quy trinh interactive:
# - Rut tat ca camera ra
# - Cam tung camera vao cong ban muon dung lam gate_in / gate_out / overview
# - Script doc KERNELS path, sinh /etc/udev/rules.d/99-parking-cameras.rules
# - Symlink xuat hien: /dev/cam_gate_in / cam_gate_out / cam_overview

bash setup.sh --udev-show          # xem mapping hien tai (khong can sudo)
sudo bash setup.sh --udev-uninstall  # go bo rule
```

Sau khi setup, `config/config.yaml` da default tro toi symlink:
```yaml
cameras:
  gate_in.device_id:  /dev/cam_gate_in
  gate_out.device_id: /dev/cam_gate_out
  overview.device_id: /dev/cam_overview
```

Reboot, hotplug, doi thu tu cam -> mapping van dung. Cam camera vao cong khac
=> symlink khong xuat hien => app log warning + camera o pending mode (de
phat hien sai cong vat ly som).

> **Tip**: dat label vat ly tren cong USB cua Pi (`IN`, `OUT`, `OVR`) ngay sau
> khi setup, de sau nay biet cong nao gan voi role nao.

### CNN parking detector (backend `cnn` - khuyen nghi cho production)

Phat hien o do qua MobileNetV3-Small binary classifier per polygon ROI.
**Robust voi anh sang/bong/uot** (vs Canny edge dependency manh vao lighting).
Pi5 CPU: ~30-50ms / 10 spots, RAM ~30MB.

#### Tao starter model

```bash
# 1. Sinh data tong hop (~8MB, 2000 anh 64x64)
python3 tools/generate_synthetic_parking_data.py

# 2. Train MobileNetV3-Small (~20s laptop CPU, val acc ~98%)
python3 tools/train_parking_classifier.py
# -> data/models/parking_classifier.pt          (TorchScript ~4.5MB)
# -> data/models/parking_classifier_meta.json   (norm + val_acc + confusion)

# 3. Bat backend cnn trong config
# config/config.yaml:
#   detection:
#     backend: cnn   <-- doi tu "edge"
```

#### Site-specific tuning (improve accuracy ngay tren site)

Synthetic data train tot ~98% val acc nhung **chua thay du anh thuc tu site**.
Cach lay site-specific data:

1. Mo dashboard tab **Map editor** -> ve polygon cho 10 cho do
2. Chup snapshot luc bai trong tat ca -> save bang URL `/api/snapshot/overview`
3. Crop polygon ROIs tu snapshot (1 anh/o) -> luu vao `data/training/empty/site_*.jpg`
4. Lap lai luc bai day -> luu vao `data/training/occupied/`
5. Train lai: `python3 tools/train_parking_classifier.py`
6. Restart app -> `data/models/parking_classifier.pt` reload

Kha khoang 100-300 anh/class la du de model adapt voi camera goc + lighting cu the.

#### Deploy len Pi5

```bash
# Tu laptop, copy starter model + meta sang Pi5
scp data/models/parking_classifier.* pi5@raspberrypi.local:~/parking_lot_smart_pi5/data/models/

# Tren Pi5
ssh pi5@raspberrypi.local
cd ~/parking_lot_smart_pi5
sudo systemctl restart parking_lot
sudo journalctl -u parking_lot -f | grep -i "cnn\|parking_detector"
# Expect: "CNNParkingDetector: model loaded ... val_acc=0.9867"
```

### Cai systemd auto-start (KHUYEN NGHI cho production)

```bash
sudo bash setup.sh --systemd
# Hoac chi dinh user: sudo bash setup.sh --systemd --user pi5

# Quan ly:
sudo systemctl status parking_lot         # trang thai
sudo systemctl restart parking_lot        # restart
sudo systemctl stop parking_lot           # stop
sudo journalctl -u parking_lot -f         # live log (Ctrl+C de thoat)
tail -f logs/app.log                      # app log

# Go bo:
sudo bash setup.sh --systemd-uninstall
```

Service unit duoc inline trong `setup.sh` (khong can file `.service` rieng).
`Restart=always` + `RestartSec=5` -> tu khoi dong khi crash hoac mat dien
reboot. Stop dung `SIGTERM` voi `TimeoutStopSec=30s` du cho
`ParkTerm._cleanup()` dong barrier + tat LED + release camera.

## Test

```bash
bash run_tests.sh   # 15 file, ~188 tests, tat ca PASS tren may dev (stub)
```

## Tech Stack

| Tang | Cong nghe | Cai dat |
|------|-----------|---------|
| Image Processing | OpenCV 4.10 (headless) | apt python3-opencv |
| OCR Engine fallback | Tesseract 5.5 + vie lang pack | apt |
| OCR Python fallback | pytesseract | pip |
| AI Inference (default) | torch CPU + yolov5 | `setup.sh` (phase yolov5) |
| AI Inference (alt) | ONNX Runtime | pip |
| GPIO | gpiozero | apt |
| LED | 74HC595 daisy-chain (bit-bang MSB, static) | GPIO truc tiep |
| LCD (optional) | HD44780 + PCF8574 I2C | apt python3-smbus / pip smbus2 |
| Web | Flask | pip |
| Config | PyYAML | apt + pip |
| Data | CSV (built-in) | - |
| Camera | OpenCV VideoCapture USB | - |

## Quy uoc code

- Python 3.11+, PEP 8
- Module chay doc lap (`if __name__ == "__main__"`)
- `threading.Lock` / `RLock` cho shared state
- `logging` chuan, KHONG `print()`
- KHONG SQLite - CSV
- `gpiozero`, fallback stub khi thieu hardware
- Public hardware method KHONG raise - tra False/None va log
- Pi 5 Bookworm: `pip install --break-system-packages`

## Quy uoc dat ten

- File: snake_case
- Class: PascalCase (`USBCamera`, `GateCluster`, `IRTriggerHandler`)
- Function: snake_case
- Hang so: UPPER_SNAKE_CASE
- ABC: prefix `Base` (`BaseCamera`, `BaseGateCluster`)

## Luu y quan trong

- Op CSV PHAI co lock (threading.Lock)
- Camera auto-reconnect: 30 fail -> retry 3, KHONG raise khi init thieu device
- GateCluster cleanup: cancel auto-close timer + servo close + LED off
- Anh: `{timestamp}_{plate_number}.jpg`
- Polling dashboard: status/spots 2s, ir/status 1.5s, log 5s
- Tat ca component bat/tat doc lap qua `enabled: true/false`
- Debug mode: 2 cam thay bang test image cycler
- Mo rong: tao file moi ke thua `base.py`, KHONG sua impl cu
- Recognizer load fail -> log error + banner do tren web

## Bao mat khi deploy

**CHI deploy trong LAN tin cay.** Web Flask KHONG co authentication tren cac
endpoint thay doi state:
- `/api/gates/<name>/open|close|toggle` (mo barrier)
- `/api/barrier/open|close` (legacy alias, mo gate_in)
- `/api/mode` PUT (doi mode all/whitelist)
- `/api/vehicles` POST + `/api/vehicles/<plate>` DELETE (sua whitelist)
- `/api/store/clear` POST (xoa log, anh, spots, vehicles)
- `/api/ir/<name>/trigger` (force trigger handler)

Bat ky ai vao 192.168.1.26:5000 deu mo duoc barrier. Khi can expose ra ngoai:
- Dung reverse proxy (nginx/Caddy) co basic auth + HTTPS, hoac
- Bo Flask sau VPN (WireGuard/Tailscale), hoac
- Implement Flask-Login + CSRF token (chua co - ngoai scope)

## Notes

- `direction_detector` (MOG2) module van con nhung KHONG dung trong default
  2-gate config; co the giu lam alternative cho he 1-gate kieu cu
