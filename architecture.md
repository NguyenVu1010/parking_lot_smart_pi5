# PLsm — Tài liệu Kiến trúc Chi tiết

> Phiên bản: 2026-05-06 · Branch: `master` · Hardware target: Raspberry Pi 5 (Bookworm 64-bit)
>
> Tài liệu này mô tả **kiến trúc tổng thể, công nghệ và mọi luồng dữ liệu / luồng điều khiển** của hệ thống PLsm. Đọc xong sẽ hiểu được: phần cứng nào nói chuyện với module nào, thread nào chạy gì, mỗi event đi qua những lớp nào và mỗi quyết định kỹ thuật ra đời từ ràng buộc gì.

---

## 1. Tóm tắt

**PLsm** là một hệ thống bãi đỗ xe thông minh chạy hoàn toàn trên **một Raspberry Pi 5 đơn lẻ**, quản lý **2 cổng vật lý độc lập song song** (`gate_in` + `gate_out`) cộng với 1 camera toàn cảnh giám sát chỗ trống.

Triết lý thiết kế:

| Nguyên tắc | Hiện thực hóa |
|---|---|
| **Event-driven > Polling** | IR sensor + `gpiozero` callback thay vì poll loop cho gate. Chỉ 3 thread polling cố định: parking detector, web, retention. |
| **Graceful degradation** | Mọi I/O hardware đều có stub mode khi thiếu device. App vẫn boot và tự nhận thiết bị khi cắm vào sau. Public hardware method KHÔNG raise. |
| **Modular subsystem + ABC** | Mỗi `modules/<name>/` có `base.py` (ABC) + 1+ concrete impl. Thêm backend = thêm file kế thừa, không sửa file cũ. |
| **Live reload từ web** | Spots polygon, threshold, mode whitelist, retention — sửa trên dashboard có hiệu lực ngay, không restart. Persist qua `runtime_overrides.json` + `parking_map.json`. |
| **CSV thay vì SQLite** | Database là 3 file CSV trong `data/`. Thread-safe qua một `threading.Lock`. Tránh phụ thuộc DB engine, dễ debug + dễ backup. |
| **Stable USB camera mapping** | udev rule map `KERNELS=="X-Y.Z"` → `/dev/cam_<role>` symlink. Survival reboot/hotplug. |

---

## 2. Topology phần cứng

```
                            ┌───────────────────────────────┐
                            │     Raspberry Pi 5 (4 GB)     │
                            │      Bookworm 64-bit          │
                            │      ARM Cortex-A76 quad      │
                            │      2.4 GHz · NEON SIMD      │
                            └───────────────┬───────────────┘
                                            │
                  ┌─────────────────────────┼─────────────────────────┐
                  │                         │                         │
        ┌─────────▼─────────┐     ┌─────────▼─────────┐     ┌─────────▼──────────┐
        │  GATE_IN cluster  │     │ GATE_OUT cluster  │     │   OVERVIEW path    │
        │ (BCM 17/18/22/23) │     │ (BCM 12/16/20/21) │     │                    │
        ├───────────────────┤     ├───────────────────┤     ├────────────────────┤
        │ Servo SG90 ←PWM18 │     │ Servo SG90 ←PWM12 │     │ USB cam toàn cảnh  │
        │ FC-51 IR  →GPIO17 │     │ FC-51 IR  →GPIO16 │     │ /dev/cam_overview  │
        │ LED đỏ    ←GPIO22 │     │ LED đỏ    ←GPIO20 │     │ (qua udev)         │
        │ LED xanh  ←GPIO23 │     │ LED xanh  ←GPIO21 │     │                    │
        │ USB cam_gate_in   │     │ USB cam_gate_out  │     │                    │
        └───────────────────┘     └───────────────────┘     └────────────────────┘

                    ┌──────────────────────────────────────────────┐
                    │     74HC595 daisy-chain (3 GPIO shared)      │
                    │   DATA←GPIO5  CLK←GPIO6  LOAD←GPIO13         │
                    │   N digit LED 7-seg static (không multiplex) │
                    └──────────────────────────────────────────────┘

                    ┌──────────────────────────────────────────────┐
                    │     LCD HD44780 + PCF8574 I²C (optional)     │
                    │     SDA←GPIO2  SCL←GPIO3                     │
                    └──────────────────────────────────────────────┘

                    ┌──────────────────────────────────────────────┐
                    │     LAN: Flask 0.0.0.0:5000 (web dashboard)  │
                    └──────────────────────────────────────────────┘
```

### 2.1 GPIO map (BCM + chân vật lý BOARD)

| Cụm / Thiết bị | BCM | BOARD pin | Vai trò |
|----------------|-----|-----------|---------|
| `gate_in` servo | 18 | 12 | Hardware PWM0 |
| `gate_in` IR FC-51 OUT | 17 | 11 | active LOW |
| `gate_in` LED đỏ (closed) | 22 | 15 | |
| `gate_in` LED xanh (open) | 23 | 16 | |
| `gate_out` servo | 12 | 32 | PWM0 alt |
| `gate_out` IR FC-51 OUT | 16 | 36 | |
| `gate_out` LED đỏ | 20 | 38 | |
| `gate_out` LED xanh | 21 | 40 | |
| 74HC595 DATA | 5 | 29 | shared chuỗi |
| 74HC595 CLK | 6 | 31 | shared |
| 74HC595 LOAD | 13 | 33 | shared |
| LCD I²C SDA (optional) | 2 | 3 | I2C-1 SDA |
| LCD I²C SCL (optional) | 3 | 5 | I2C-1 SCL |

Quy tắc tránh xung đột: I²C (BCM 2, 3), UART (BCM 14, 15), 74HC595 (BCM 5, 6, 13). Servo nên dùng chân hỗ trợ hardware PWM (BCM 12, 13, 18, 19) để jitter thấp.

### 2.2 Đấu nối 74HC595 daisy-chain

```
Pi GPIO            Module 1 (gần Pi)         Module 2 (xa Pi)
-------            -----------------         ----------------
GPIO 5  (DATA)  ─> DATA      Q7' (out) ────> DATA      Q7' (không nối)
GPIO 6  (CLK)   ─> CLK       CLK       ────> CLK
GPIO 13 (LOAD)  ─> LOAD      LOAD      ────> LOAD
5V              ─> VCC                 ────> VCC
GND             ─> GND                 ────> GND
```

Bit-bang MSB-first qua `gpiozero.DigitalOutputDevice`. Static (không multiplex thread). Module UHMXE-595-2 là common anode → `common_anode: true` (driver invert byte trước khi shift).

---

## 3. Tech Stack

| Tầng | Công nghệ | Ghi chú |
|------|-----------|---------|
| OS | Raspberry Pi OS Bookworm 64-bit | Linux 6.x, Python 3.11+, `--break-system-packages` cho pip |
| Image processing | OpenCV 4.10 (`opencv-python-headless`) | Không cần X11 (chạy headless) |
| OCR engine (fallback) | Tesseract 5.5 + `tesseract-ocr-vie` | Cài qua apt |
| OCR Python bindings | `pytesseract` | Wraps tesseract CLI |
| AI inference (default) | `torch` CPU + `yolov5` package | 2 model nano `.pt` (~7 MB total). Cài qua `setup.sh` (phase yolov5 — community wheel cho aarch64 Bookworm) |
| AI inference (alt) | `onnxruntime` | YOLOv8n + CRNN |
| AI parking classifier | MobileNetV3-Small TorchScript | 4.5 MB · 64×64 input · ImageNet pretrained → fine-tune |
| GPIO abstraction | `gpiozero` 2.x + `RPi.GPIO` backend | Stub mode tự động khi không có hardware |
| Web framework | `Flask` 3.x (threaded, `use_reloader=False`) | Không có ORM, không session, không auth |
| Frontend | Vanilla JS + SVG (no React/Vue) | Giữ nhẹ, chạy trên Pi5 mà không build step |
| Config | `PyYAML` (config.yaml) + JSON (parking_map.json + runtime_overrides.json) | |
| Storage | 3 file CSV (`vehicles.csv`, `parking_log.csv`, `parking_spots.csv`) + thư mục `data/plates/` | KHÔNG dùng SQLite |
| Logging | `logging.handlers.RotatingFileHandler` (2 MB × 5 backup) → `logs/app.log` + console | Format: `time | level | thread | logger | msg` |
| Camera I/O | OpenCV `VideoCapture` USB (UVC) | Optional `picamera2` cho CSI camera |
| Process supervision | systemd `parking_lot.service` (`Restart=always`, `TimeoutStopSec=30s`) | Cài qua `setup.sh --systemd` (unit inline, không có `.service` file riêng) |
| Camera port pinning | udev rule `SUBSYSTEM=="video4linux", KERNELS=="X-Y.Z", SYMLINK+="cam_<role>"` | Cài qua `setup.sh --udev` (interactive wizard) |

---

## 4. Cấu trúc thư mục

```
parking_lot_smart_pi5/
├── architecture.md               ← (file này)
├── CLAUDE.md                     ← project instructions cho AI agent
├── readme.md                     ← user-facing doc
├── main.py                       ← entry point: ParkTerm().run()
├── park_term.py                  ← Orchestrator (~545 LOC, 3 lớp con)
├── requirements.txt
├── setup.sh                      ← all-in-one: apt + pip + yolov5 + udev + systemd + verify
├── run_tests.sh                  ← chạy 15 file test
├── .claude/settings.json
│
├── config/
│   ├── CLAUDE.md
│   ├── config.yaml               ← cameras + gates + led + parking + recognition + ...
│   └── parking_map.json          ← ROI 10 chỗ đỗ (polygon, image-space px của overview cam)
│
├── modules/                      ← 10 module subsystem
│   ├── __init__.py
│   ├── CLAUDE.md
│   ├── camera_manager/           ← BaseCamera + USBCamera + MockCamera
│   ├── direction_detector/       ← MOG2 (LEGACY · không dùng trong default 2-gate)
│   ├── parking_detector/         ← BaseParkingDetector + EdgeParkingDetector + CNNParkingDetector
│   ├── servo_controller/         ← BasePWMServoController + BarrierServo + MultiServoController
│   ├── led_7_segment/            ← BaseLEDDisplay + HC595Display
│   ├── plate_recognition/        ← Tesseract + ONNX + YOLOv5 + ContourPlateDetector + factory
│   ├── plate_scanner/            ← OnDemandPlateScanner + IRTriggerHandler
│   ├── gate_cluster/             ← GateCluster (servo + IR + 2 LED) + IRSensor + StatusLED + MultiGateController
│   ├── lcd_display/              ← I2CLCD HD44780 + PCF8574 (optional)
│   └── web_ui/                   ← Flask dashboard (server.py + templates/ + static/)
│
├── database/
│   ├── CLAUDE.md
│   ├── db_manager.py             ← thread-safe CSV CRUD (1 Lock)
│   └── retention.py              ← RetentionScheduler (daemon thread)
│
├── data/
│   ├── vehicles.csv              ← whitelist
│   ├── parking_log.csv           ← log vào/ra
│   ├── parking_spots.csv         ← trạng thái chỗ
│   ├── runtime_overrides.json    ← override config từ web (atomic write)
│   ├── plates/                   ← ảnh biển số đã crop ({timestamp}_{plate}.jpg)
│   ├── test_images/              ← ảnh test cho debug mode
│   ├── training/                 ← {empty,occupied}/ — dataset training CNN
│   └── models/                   ← 3 model .pt
│       ├── LP_detector_nano_61.pt    (~3.7 MB · YOLOv5n detect)
│       ├── LP_ocr_nano_62.pt         (~4.0 MB · YOLOv5n OCR ký tự)
│       └── parking_classifier.pt     (4.5 MB · MobileNetV3-Small TorchScript)
│           + parking_classifier_meta.json (norm + classes + val_acc)
│
├── tools/                        ← CLI tools (chạy tay)
│   ├── CLAUDE.md
│   ├── generate_synthetic_parking_data.py
│   ├── train_parking_classifier.py
│   ├── generate_test_images.py
│   ├── compare_recognizers.py
│   ├── test_hc595_hardware.py
│   ├── test_lcd_hardware.py
│   ├── test_gate_cluster_hardware.py
│   └── test_gate_scenarios.py
│
├── tests/                        ← 15 file pytest-style (chạy bằng python3 trực tiếp)
│   └── test_*.py                 ← ~200 tests, đều chạy được không cần hardware (stub mode)
│
└── logs/
    └── app.log                   ← rotating (2 MB × 5 backup)
```

---

## 5. Tổng quan luồng (event-driven, KHÔNG polling cho gate)

```
                 gate_in (cổng VÀO)                 gate_out (cổng RA)
                 -----------------                  ------------------
USB cam_gate_in  (USBCamera daemon thread)          USB cam_gate_out (USBCamera daemon thread)
       │                                                    │
IR sensor trigger (xe tới)                          IR sensor trigger (xe tới)
       │ (gpiozero callback thread, debounce 20 ms)         │
GateCluster._on_ir_triggered  fan-out               GateCluster._on_ir_triggered  fan-out
       │  (gọi tất cả callback đã đăng ký qua on_obstacle)  │
IRTriggerHandler(action="IN")                       IRTriggerHandler(action="OUT")
   ├─ cooldown 3 s (debounce mềm)                       ├─ cooldown 3 s
   ├─ scanner.scan_now() ──────────────╮                ├─ scanner.scan_now() ──────────────╮
   │   ↓                               │                │   ↓                               │
   │   cam.read() → recognizer.recognize() (YOLOv5: ~0.5–1 fps trên Pi5, lock)              │
   │   ↓                               │                │   ↓                               │
   │   ScanResult(plate, conf, b64,    │                │   ScanResult(...)                 │
   │              image_path)          │                │                                   │
   ├─ mode check: "all" | "whitelist" (db.is_whitelisted)                                   │
   ├─ db.log_entry("IN", plate, image_path)             ├─ db.log_entry("OUT", ...)         │
   └─ cluster.open()                                    └─ cluster.open()
       └─ servo → open_angle, LED xanh on, Timer(hold_time) → auto-close
                                                             └─ close: nếu IR còn trigger →
                                                                       block + retry sau 1 s
                                                                       (chỉ với gate_in vì
                                                                        safety_hold=True)

                        Song song (3 thread polling):
        ┌──────────────────────────────────────────────────────────────────────────┐
        │ ParkingThread (poll 2 s):                                                │
        │     cam_overview.read() → detector.detect(frame) →                       │
        │     for spot: db.update_spot(id, occupied) → count_free →                │
        │     HC595Display.show_number(free)                                       │
        │                                                                          │
        │ WebThread:                                                               │
        │     Flask 0.0.0.0:5000 (REST + 4 MJPEG stream + dashboard) — request-driven  │
        │                                                                          │
        │ RetentionThread (daemon, poll 24 h):                                     │
        │     db.clear_log(older_than=keep_days) +                                 │
        │     db.clear_plates_dir(older_than=keep_days)                            │
        └──────────────────────────────────────────────────────────────────────────┘

                        Cleanup khi exit (SIGINT/SIGTERM):
                            stop_event.set() → join threads (5 s timeout) →
                            MultiGateController.cleanup() (cancel timer, servo về close,
                                                           LED off, IR detach) →
                            cameras.release() → display.cleanup()
```

---

## 6. Threads chính (chạy đồng thời trong `park_term.py`)

| # | Thread | Vai trò | Chu kỳ | Tạo bởi |
|---|--------|---------|--------|---------|
| 1 | **MainThread** | bootstrap + wait stop_event | 1 s sleep | Python runtime |
| 2 | **ParkingThread** | overview cam → detector → spots → HC595 LED | poll `detection.check_interval` (default 2 s) | `ParkTerm.run()` |
| 3 | **WebThread** | Flask 0.0.0.0:5000 (REST + MJPEG stream + dashboard) | request-driven | `ParkTerm.run()` |
| 4 | **RetentionScheduler** (daemon) | xoá log + ảnh cũ > `keep_days` | poll `interval_hours` (default 24 h) | `RetentionScheduler.start()` |
| 5 | **USBCamera-{id}** (daemon, 3 thread) | đọc frame `VideoCapture`, auto-reconnect | continuous | `USBCamera.__init__` |
| 6 | **gpiozero IR callback** (2 thread) | IR trigger → `GateCluster._on_ir_triggered` → handler | event-driven | `gpiozero.DigitalInputDevice` runtime |
| 7 | **GateCluster auto-close Timer** (one-shot) | sau `hold_time` → `close()` | Timer | `GateCluster.open()` |

> Tổng: **~7 thread cố định** + 1 thread tạo tạm khi gate mở. Không có pipeline polling cho gate — toàn bộ flow gate là event-driven qua `gpiozero` callback.

### 6.1 Mô hình concurrency

| Shared resource | Lock | Note |
|-----------------|------|------|
| 3 file CSV (vehicles, log, spots) | `DatabaseManager._lock` (1 Lock duy nhất) | Mọi public method acquire trước khi đọc/ghi |
| `parking_detector.spots_config` + `threshold` | `_lock` (Lock) | Snapshot dưới lock; CV/CNN chạy ngoài lock để không block live update |
| `GateCluster._state` + timer | `_lock` (RLock) + `_timer_lock` (Lock) | RLock cho phép `close()` gọi `is_obstacle()` cùng thread |
| YOLOv5 model inference | `Yolov5Recognizer._lock` | PyTorch model KHÔNG inherently thread-safe |
| `OnDemandPlateScanner.scan_now` | `_lock` | Serialize concurrent scan (HTTP + IR cùng lúc) |
| Recent plates ring buffer | `_recent_lock` (web_ui module-level) | Insert đầu, pop cuối khi > MAX_RECENT |
| `runtime_overrides.json` write | `_overrides_lock` | Atomic: tmp file + `os.replace` |

### 6.2 Thread-safety guarantees

1. **DB**: 1 Lock global cho tất cả CSV. Đơn giản, đủ nhanh ở mức 10 chỗ đỗ + vài event/phút.
2. **Detector live reload**: `update_spots()` swap `self.spots_config` dưới lock; `detect()` snapshot dưới lock rồi chạy CV/CNN ngoài lock → web update không block parking thread.
3. **GateCluster cleanup idempotent**: `_closed_flag` đảm bảo gọi `cleanup()` 2 lần không crash.
4. **USBCamera**: `read()` trả `frame.copy()` để caller mutate không race với writer thread.
5. **Recognizer**: Lock quanh `model(...)` — quan trọng vì có 2 IR handler + web `/api/plate/scan` cùng request một recognizer.

---

## 7. Module-by-module

### 7.1 `modules/camera_manager/` — Nguồn hình ảnh

```
BaseCamera (ABC)
 ├─ resolution: tuple[int,int]
 ├─ read() → np.ndarray | None  (non-blocking, latest frame)
 └─ release()

USBCamera(BaseCamera)
 │   device_id: int | str  (path /dev/cam_gate_in cũng OK)
 │   _try_open_capture: KHÔNG raise nếu device chưa cắm
 │   daemon thread: continuous cap.read() → frame buffer
 │   auto-reconnect: 30 fail liên tiếp → 3 lần thử với backoff → pending mode
 │   pending mode: thử open lại mỗi 5 s — graceful khi cắm cam sau khi app start
 └─ read() trả copy của latest frame (Lock)

MockCamera(BaseCamera)
 │   images_dir: cycle qua tất cả .jpg/.png/.bmp
 │   fps: tốc độ cycle
 └─ Drop-in replacement cho USBCamera trong debug mode
```

### 7.2 `modules/parking_detector/` — Phát hiện chỗ trống

ABC `BaseParkingDetector` định nghĩa `detect(frame) → list[dict]` + `count_free(results) → int` (static).

**Schema spot chính thức** (image-space pixel của overview cam):
```python
{
  "id": int,                                         # unique
  "label": str,                                      # "A1".."B5"
  "polygon": [[x,y], [x,y], [x,y], ...],             # >=3 đỉnh
  "x1": int, "y1": int, "x2": int, "y2": int,        # bbox auto-tính sau validate
}
```

**Backward compat**: spot chỉ có `x1/y1/x2/y2` → tự động upgrade thành 4-vertex polygon CW từ top-left khi `validate_spots()` chạy.

#### 7.2.1 `EdgeParkingDetector` (default fallback)

Pipeline:
```
frame BGR → cvtColor → GaussianBlur(5,5) → cho mỗi spot:
  bbox crop → Canny(50,150) → fillPoly mask theo polygon (loại edge ngoài polygon nhưng trong bbox)
  → countNonZero(masked_edges) → so sánh với threshold (default 50)
```

Ưu điểm: nhẹ (~10 ms / 10 spot trên Pi5), không cần model. Phù hợp nền đồng nhất.

Nhược điểm: nhạy với bóng / nắng / vạch sơn / lá rụng. Phải tune threshold theo site.

#### 7.2.2 `CNNParkingDetector` (recommended sau khi train)

MobileNetV3-Small (ImageNet pretrained, fine-tune binary `empty/occupied`).

Pipeline:
```
frame BGR → cho mỗi spot:
  bbox crop → fillPoly mask → fill ngoài polygon bằng mean(inside) (tránh bias vùng đen)
  → resize 64×64 → BGR2RGB → / 255 → normalize ImageNet stats
→ stack → torch tensor [N, 3, 64, 64]
→ model.forward (TorchScript, no_grad) → softmax → P(occupied)
→ is_occupied = P > confidence_threshold (default 0.5)
```

Performance:
- Laptop CPU: ~17 ms / 10 spots batch (steady-state)
- Pi5 CPU FP32: ~30–50 ms / 10 spots (estimated)
- RAM: ~30–50 MB

Robustness: model load fail → `detect()` trả mọi spot `is_occupied=False, model_status="not_loaded"`. Web hiển thị banner đỏ.

Live reload: `update_spots()` + `update_threshold()` atomic swap dưới lock. Inference chạy ngoài lock.

#### 7.2.3 Factory

```python
from modules.parking_detector import create_detector
det = create_detector("edge", spots_config=spots, threshold=50)
det = create_detector("cnn",  spots_config=spots,
                              model_path="data/models/parking_classifier.pt",
                              confidence_threshold=0.5, image_size=64)
```

CNN import lazy (chỉ load `torch` khi user chọn `backend: cnn`) → dev không cần torch nếu chỉ dùng edge.

### 7.3 `modules/gate_cluster/` — Cụm cổng

**Compose pattern**: `GateCluster` = `BarrierServo` + `IRSensor` + `StatusLED`.

```
BaseGateCluster (ABC)
 ├─ open() → bool
 ├─ close() → bool
 ├─ is_obstacle() → bool
 ├─ on_obstacle(callback) → bool   (subscribe IR event, fan-out)
 └─ cleanup()

GateCluster(BaseGateCluster)
 │   constructor pin map (servo_pin, ir_pin, red_led_pin, green_led_pin)
 │   safety_hold_on_obstacle: True (gate_in) | False (gate_out)
 │   open():
 │     cancel timer cũ
 │     servo → open_angle, LED đỏ off, LED xanh on
 │     state = OPEN
 │     start Timer(hold_time, _auto_close)
 │   close():
 │     cancel timer
 │     if safety_hold_on_obstacle and is_obstacle():
 │       block, schedule retry sau 1 s, return False
 │     servo → close_angle, LED xanh off, LED đỏ on
 │     state = CLOSED
 │   _on_ir_triggered (gọi từ gpiozero callback):
 │     fan-out tất cả callback đã đăng ký qua on_obstacle()
 │   cleanup: idempotent, cancel + join timer, then off LED, servo close, IR detach

MultiGateController
 │   add(cluster) raise nếu trùng tên
 │   open(name) / close(name) / toggle(name) / open_all() / close_all()
 │   cleanup() idempotent: gọi cleanup từng cluster, fault 1 cụm không block cụm khác
```

### 7.4 `modules/plate_scanner/` — Trigger-based scanner

```
ScanResult (dataclass)
 │   success, plate_number, confidence, image_path
 │   frame_b64, plate_b64 (cho UI)
 │   error: "no_camera" | "no_frame" | "no_plate" | "recognizer_error: ..."
 └─ to_dict()

BasePlateScanner (ABC) → scan_now(action, log_to_db) → ScanResult

OnDemandPlateScanner
 │   __init__(camera, recognizer, db, encode_jpeg, jpeg_quality)
 │   thread-safe (Lock serialize concurrent scan_now)
 │   scan_now: cam.read() → recognizer.recognize() → optional db.log_entry → ScanResult
 │   KHÔNG raise — luôn trả ScanResult với error nếu fail

IRTriggerHandler   ← glue logic, dùng cho cả 2 cổng
 │   __init__(scanner, barrier, db, mode, action, cooldown=3.0)
 │   barrier: duck-typed (GateCluster.open() | BarrierServo.open_barrier())
 │   __call__() → trigger():
 │       cooldown check
 │       scan_now(log_to_db=False)   ← log SAU khi check whitelist
 │       no_plate → log + skip
 │       mode "all" → allowed
 │       mode "whitelist" → db.is_whitelisted(plate) → allowed
 │       allowed → db.log_entry + barrier.open()
 │       optional notify_callback(summary)
 │   stats: {triggers, scans_ok, opened, denied, no_plate}
```

### 7.5 `modules/plate_recognition/` — Nhận diện biển số

```
BasePlateRecognizer (ABC)
 ├─ _detect_plate(frame) → np.ndarray | None
 ├─ _read_plate(plate_img) → (text, confidence) | None
 ├─ read_plate(plate_img) → public alias delegate
 └─ recognize(frame) → dict | None  (full pipeline + save crop)

ContourPlateDetector (shared, fallback)
 │   2-pass: 4-vertex contour trước, bbox fallback sau
 │   area: 0.2%–8% frame, aspect 1.5–6.0
 └─ detect_with_bbox(frame) → (crop, (x,y,w,h))

TesseractRecognizer
 │   PSM auto: 6 (block/2 dòng) | 7 (1 dòng) theo aspect ratio
 │   _preprocess: 4 ảnh (Otsu, CLAHE+Otsu, Adaptive, Inverted+Dilate)
 │   ~50 MB RAM
 └─ recognize: ~200–500 ms / frame

ONNXRecognizer
 │   YOLOv8n detect + CRNN OCR (ONNX)
 └─ ~200 ms / frame Pi5

Yolov5Recognizer (DEFAULT)
 │   2 model PyTorch nano (.pt):
 │     LP_detector_nano_61.pt  (~3.7 MB) — phát hiện vùng biển số
 │     LP_ocr_nano_62.pt       (~4.0 MB) — phát hiện ký tự
 │   threading.Lock cho inference (PyTorch không thread-safe)
 │   deskew (CLAHE + Hough lines + rotate) + parse_plate_from_chars (1 dòng / 2 dòng VN)
 │   thiếu deps/model → log error, _available=False, recognize() trả None
 │   Pi5: ~0.5–1 fps full pipeline, ~600 MB RAM với 2 model
 └─ Setup: bash setup.sh (phase yolov5)

create_recognizer(backend, **kwargs)  ← factory, raise ValueError nếu sai
```

### 7.6 `modules/servo_controller/`

```
BaseServoController (ABC) → name + set_angle()
 │
 ├─ PWMServoController
 │   gpiozero.AngularServo (stub khi không có hardware)
 │   set_angle: clamp + apply + update _current_angle
 │   cleanup: detach pin
 │
 └─ BarrierServo(PWMServoController)
     open_barrier(): set_angle(open) + Timer(hold_time, close)
     close_barrier(): set_angle(close) + cancel timer
     hold_time=0 khi compose vào GateCluster (cluster tự manage timer)
```

### 7.7 `modules/led_7_segment/`

```
BaseLEDDisplay (ABC) → show_number / clear / cleanup / is_available

HC595Display
 │   3 GPIO: DATA, CLK, LOAD (shared toàn chuỗi)
 │   num_digits = tổng digit của chuỗi (1 module = 2, 2 module = 4)
 │   show_number(n): encode → shift `num_digits` byte MSB-first → pulse LOAD
 │   common_anode=True → invert byte trước shift (UHMXE-595-2)
 │   reverse_order: đảo thứ tự display vs vật lý chuỗi
 │   API: show_number, show_hex, show_text, show_dashes, show_error,
 │        write_segments(segments, pos), clear, cleanup
 │   Robustness: input coerce (None/NaN/Inf/str/bool/overflow → log + False)
 │              auto-degrade sau N lỗi liên tiếp → _available=False
 │              GPIOPinInUse → stub mode, không crash
 │              RLock + timeout 1 s (thread-safe khi nhiều thread show_number)
 │
 │   Test: tests/test_led_hc595.py có FakeChain mô phỏng đúng 74HC595
 │         (CLK rising edge → shift, LOAD rising edge → SR→QR)
```

### 7.8 `modules/web_ui/` — Flask dashboard

Flask app duy nhất, threaded (`threaded=True`, `use_reloader=False`). Phục vụ:
- HTML dashboard (vanilla JS + SVG, no framework)
- REST API (JSON)
- 5 MJPEG stream (raw + annotated)

Chi tiết endpoint xem section 9.

### 7.9 `modules/lcd_display/` (optional)

`I2CLCD`: HD44780 + PCF8574 backpack qua I²C-1 (SDA=BCM 2, SCL=BCM 3). Dùng `smbus`/`smbus2`. Stub mode khi thiếu. Hiển thị text chi tiết bổ sung cho LED 7-seg (tùy chọn).

### 7.10 `modules/direction_detector/` (LEGACY)

`MOG2DirectionDetector`: phát hiện hướng IN/OUT bằng background subtraction MOG2 — dành cho hệ **1 cổng / 1 camera** kiểu cũ. **KHÔNG active trong default 2-gate config** (mỗi cổng đã có camera riêng nên không cần phân biệt hướng). Giữ lại để tham khảo / fallback cho thiết kế khác.

---

## 8. Tầng dữ liệu

### 8.1 CSV files (KHÔNG dùng SQLite)

| File | Cột | Use case |
|------|-----|----------|
| `data/vehicles.csv` | `plate_number, owner_name, registered_at` | Whitelist cho mode `whitelist` |
| `data/parking_log.csv` | `plate_number, action, image_path, timestamp` | Log mọi event IN/OUT. `get_active_vehicles()` = plate có action cuối cùng = "IN" |
| `data/parking_spots.csv` | `id, label, is_occupied, x1, y1, x2, y2, updated_at` | Trạng thái 10 chỗ — `ParkingThread` cập nhật mỗi 2 s |

`is_occupied` lưu dạng string `"0"/"1"`. Timestamps `%Y-%m-%d %H:%M:%S`. Mọi thao tác đi qua `DatabaseManager` (bọc một `threading.Lock`).

### 8.2 Cấu hình

| File | Format | Mục đích |
|------|--------|----------|
| `config/config.yaml` | YAML | Cấu hình tĩnh (pin, resolution, backend, threshold, retention, web port…) |
| `config/parking_map.json` | JSON | ROI 10 chỗ đỗ — polygon image-space px của overview cam |
| `data/runtime_overrides.json` | JSON | Override config từ web — atomic write (tmp + `os.replace`). Format: `{"detection": {"spot_occupied_threshold": 65}}` — merge vào `config` khi `ParkTerm._apply_overrides()` chạy lúc boot. Cho phép persist thay đổi từ dashboard mà không sửa `config.yaml` (giữ comment + git diff sạch). |

### 8.3 Models

| File | Loại | Size | Chú thích |
|------|------|------|-----------|
| `data/models/LP_detector_nano_61.pt` | YOLOv5n PyTorch | ~3.7 MB | Phát hiện vùng biển số |
| `data/models/LP_ocr_nano_62.pt` | YOLOv5n PyTorch | ~4.0 MB | Phát hiện ký tự trên biển số |
| `data/models/parking_classifier.pt` | MobileNetV3-Small TorchScript | 4.5 MB | Binary empty/occupied · `torch.jit.trace` |
| `data/models/parking_classifier_meta.json` | JSON | <1 KB | norm_mean/std, classes, image_size, val_acc, confusion |

### 8.4 Ảnh biển số

Lưu vào `data/plates/{timestamp}_{plate_number}.jpg`. Auto-cleanup bởi `RetentionScheduler` khi `mtime` > `keep_days`.

---

## 9. Web Dashboard API

Flask trên `0.0.0.0:5000`, chạy như daemon thread. **KHÔNG có auth** trên các endpoint thay đổi state — deploy CHỈ trong LAN tin cậy.

### 9.1 REST endpoint per-gate

| Route | Method | Chức năng |
|-------|--------|-----------|
| `/` | GET | Dashboard HTML (single-page, vanilla JS) |
| `/api/status` | GET | Tổng hợp: `free/total spots`, mode, **`gates`** dict (state + IR per gate), cameras, recognizer |
| `/api/gates` | GET | List 2 gate + state + obstacle |
| `/api/gates/<name>/open\|close\|toggle` | POST | Điều khiển 1 gate |
| `/api/gates/<name>/status` | GET | State + IR + scanner ready |
| `/api/plate/scan?gate=gate_in\|gate_out&action=IN\|OUT&log=true` | POST | Scan từ cam tương ứng + log + b64 |
| `/api/plate/scan/debug?gate=...` | POST | Detailed: raw frame + tất cả YOLO bbox + 4 OCR attempt |
| `/api/ir/<name>/status` | GET | IR + handler stats của 1 gate |
| `/api/ir/<name>/trigger` | POST | Manual fire handler (test khi không có IR vật lý) |
| `/video/gate_in`, `/video/gate_out` | GET | MJPEG raw |
| `/video/gate_in/detect`, `/video/gate_out/detect` | GET | MJPEG + bbox annotated (detect chạy mỗi 0.5 s để tiết kiệm CPU) |
| `/video/overview` | GET | MJPEG overview cam + polygon overlay |

### 9.2 Endpoint chung

| Route | Method | Chức năng |
|-------|--------|-----------|
| `/api/spots`, `/api/log`, `/api/active` | GET | Spots / log gần đây / xe đang trong bãi |
| `/api/vehicles` | GET / POST | Whitelist (xem / thêm) |
| `/api/vehicles/<plate>` | DELETE | Xoá khỏi whitelist |
| `/api/mode` | GET / PUT | Đọc / đổi mode (apply cho cả 2 ir_handlers) |
| `/api/plate/recent` | GET | Biển số đọc gần đây (mỗi entry có `gate`) |
| `/api/store/status\|clear` | GET / POST | Quản lý retention + clear log/plates |
| `/api/store/retention/run` | POST | Force retention chạy 1 lần |
| `/api/parking_map` | GET / PUT | Đọc / cập nhật polygon spots (live reload + persist `parking_map.json`) |
| `/api/detection/threshold` | PUT | Đổi threshold (live reload + persist `runtime_overrides.json`) |
| `/plates/<filename>` | GET | Serve ảnh biển số |

### 9.3 Back-compat alias (route to gate_in)

`/api/barrier/open|close`, `/api/ir/status`, `/api/ir/trigger`, `/video/gate`, `/video/gate/detect` — đều route vào `gate_in` để dashboard cũ vẫn work.

### 9.4 MJPEG specs

- JPEG quality 70 %
- Sleep 0.05 s giữa frames (~20 fps)
- Detect chạy mỗi 0.5 s cho annotated feed (tránh quá tải CPU khi mở dashboard nhiều tab)

### 9.5 Frontend

- Vanilla JS (no React/Vue) → không build step → chạy trực tiếp trên Pi5
- SVG-based polygon editor cho parking map (click thêm vertex, drag để di chuyển, double-click/Enter finish, ESC cancel)
- `viewBox` + `preserveAspectRatio="none"` để autoscale theo kích thước stream
- `getScreenCTM().inverse()` cho coord transform (screen → SVG space)
- Polling: `/api/status` 2 s, `/api/ir/<name>/status` 1.5 s, `/api/log` 5 s, `/api/plate/recent` 3 s

---

## 10. Detection pipelines (chi tiết)

### 10.1 Parking detection (overview cam → spots)

```
ParkingThread loop (interval=2s):
    frame ← cam_overview.read()           # USBCamera daemon thread đã có frame mới nhất
    if frame is None: sleep(0.5); continue

    results ← detector.detect(frame)      # Edge | CNN, snapshot config under lock
        for spot in results:
            db.update_spot(spot["id"], spot["is_occupied"])

    free ← BaseParkingDetector.count_free(results)
    if free changed:
        log + display.show_number(free)

    sleep(interval)
```

#### 10.1.1 EdgeParkingDetector (per spot)

```
gray ← cvtColor(frame, BGR2GRAY)
blurred ← GaussianBlur(gray, (5,5), 0)
for spot:
    bbox ← clamp(polygon_xy_min, polygon_xy_max, frame.shape)
    roi ← blurred[y1:y2, x1:x2]
    edges ← Canny(roi, 50, 150)
    poly_local ← polygon - (x1, y1)         # convert to roi-space
    mask ← zeros(roi.shape); fillPoly(mask, [poly_local], 255)
    masked ← bitwise_and(edges, mask)
    edge_count ← countNonZero(masked)
    is_occupied ← edge_count > threshold
```

#### 10.1.2 CNNParkingDetector (batch)

```
for spot:
    bbox ← clamp polygon
    roi ← frame[y1:y2, x1:x2]                 # BGR
    poly_local ← polygon - (x1, y1)
    mask ← zeros(roi.shape[:2]); fillPoly(mask, [poly_local], 255)
    mean_inside ← cv2.mean(roi, mask)
    masked ← roi.copy(); masked[mask==0] = mean_inside
    resized ← cv2.resize(masked, (64, 64), INTER_AREA)
    rgb ← cvtColor(resized, BGR2RGB)
    rois.append(rgb)

batch ← stack(rois) / 255.0 → normalize(ImageNet) → transpose [N,3,H,W]
tensor ← torch.from_numpy(batch).contiguous().to(device)
with torch.no_grad():
    logits ← model(tensor)                    # [N, 2]
    probs ← softmax(logits, dim=1)
    p_occupied ← probs[:, 1].cpu().numpy()
is_occupied ← p_occupied > threshold/100      # threshold lưu int 0..100
```

Workflow training (CNN):
1. `python3 tools/generate_synthetic_parking_data.py` — sinh 2000 ảnh tổng hợp (1000/class) trong `data/training/{empty,occupied}/`. Augmentation: brightness, gamma, shadow, jpeg artifacts, vạch sơn random.
2. `python3 tools/train_parking_classifier.py` — train MobileNetV3-Small (ImageNet pretrained), 8 epoch (3 freeze + 5 unfreeze 0.1× lr), cosine LR, batch 64. Heavy aug: HFlip, VFlip, Rotation 15°, Affine, ColorJitter, GaussianBlur, RandomErasing. Replace classifier `Linear(576,256) → Hardswish → Dropout(0.3) → Linear(256,2)`. Export TorchScript via `torch.jit.trace`.
3. ~21 s laptop CPU → val_acc 98.67 % trên synthetic.
4. Site-specific: thay synthetic bằng ảnh thực từ site (crop polygon ROI từ snapshot + label) → re-train.

### 10.2 Plate recognition pipeline (YOLOv5 default)

```
recognize(frame):
    detect_results ← LP_detector_model(frame)         # YOLOv5n nano
    if no plate detected:
        return None
    plate_crop ← largest bbox crop
    plate_crop ← deskew(plate_crop)                   # CLAHE + Hough lines + rotate
    ocr_results ← LP_ocr_model(plate_crop)            # YOLOv5n nano detect chars
    text ← parse_plate_from_chars(ocr_results)        # 1-dòng | 2-dòng VN, sort theo x
    save crop → data/plates/{timestamp}_{text}.jpg
    return {plate: text, confidence, image_path}
```

Lock toàn bộ pipeline (`threading.Lock`) vì PyTorch model không thread-safe. Pi5: ~0.5–1 fps. Khi 2 IR cùng trigger, scan thứ 2 chờ scan thứ 1 release lock — chấp nhận được vì cooldown 3 s/handler.

---

## 11. Configuration system

### 11.1 Hierarchy

```
config/config.yaml         (static, version-controlled, có comment)
        ↓
data/runtime_overrides.json (dynamic, written từ web, atomic merge)
        ↓
self._config (in-memory dict tại runtime, sau ParkTerm._apply_overrides)
```

Format `runtime_overrides.json`:
```json
{
  "detection": {"spot_occupied_threshold": 65},
  "parking": {"mode": "whitelist"}
}
```

`_apply_overrides()` chạy trong `ParkTerm.__init__` — merge nông từng section vào `self._config`. Nếu file corrupt → log warning + bỏ qua.

### 11.2 `enabled` flags độc lập

Mỗi component có `enabled: true/false` trong `config.yaml`:
- `cameras.gate_in.enabled` / `cameras.gate_out.enabled` / `cameras.overview.enabled`
- `gates.gate_in.enabled` / `gates.gate_out.enabled`
- `led_7_segment.enabled`
- `web.enabled`
- `retention.enabled`
- `debug.enabled` (debug mode dùng test image cycler)

Khi tắt 1 component, hệ thống bỏ qua + log warning. Ví dụ hợp lệ:
- Chỉ 1 cổng (`gate_in.enabled=true`, `gate_out.enabled=false`): chỉ vào, không xử lý ra
- Không overview cam: không ParkingPipeline, HC595 chỉ cập nhật khi DB đổi qua API/web

---

## 12. Lifecycle

### 12.1 Boot sequence (`ParkTerm.run()`)

```
1. _load_yaml(config.yaml) + _load_json(parking_map.json)
2. _setup_logging (RotatingFileHandler 2 MB × 5 + StreamHandler stdout)
3. _apply_overrides(runtime_overrides.json) → merge nông vào self._config
4. signal.signal(SIGINT, SIGTERM) → stop_event.set
5. _init_components:
   a. DatabaseManager.init_db (tạo CSV nếu thiếu) + init_spots(parking_map)
   b. _init_cameras (3 USBCamera daemon thread → pending mode nếu device chưa cắm)
   c. HC595Display (nếu enabled)
   d. _init_recognizer (Yolov5Recognizer load 2 model .pt; thiếu → _available=False, banner đỏ)
   e. _init_gates: tạo 2 GateCluster, wire scanner + IRTriggerHandler vào on_obstacle
   f. _init parking_detector (factory edge|cnn) + ParkingPipeline (overview cam)
   g. RetentionScheduler.start (daemon, đợi 60 s rồi chạy vòng đầu)
   h. create_web_app + chuẩn bị Flask
6. Initial display: db.get_free_spots_count → HC595.show_number
7. Spawn ParkingThread + WebThread (đều daemon)
8. while not stop_event: sleep(1)
```

### 12.2 Shutdown sequence (`_cleanup`)

```
1. retention.stop (join 5 s)
2. for cam in cameras: cam.release (join thread 5 s, release VideoCapture)
3. gates.cleanup:
   for cluster in gates:
     cancel + join auto-close timer (1 s)
     LED off + cleanup
     servo về close_angle + detach
     IR detach
4. display.cleanup (DATA/CLK/LOAD detach + clear shift register)
5. join MainThread waiting threads (5 s timeout)
```

`TimeoutStopSec=30s` trong systemd unit cho phép cleanup hoàn tất (servo về close + LED off + camera release + 5 join).

### 12.3 Failure modes (graceful degradation)

| Failure | Hành vi |
|---------|---------|
| Camera chưa cắm khi boot | `USBCamera` log warning, set `_available=False`, thread retry mỗi 5 s. Khi cắm vào — auto nhận, không cần restart |
| Camera mất kết nối khi đang chạy | 30 fail liên tiếp → 3 lần thử reconnect với backoff → pending mode |
| Recognizer model thiếu / load fail | `_available=False`, mọi `recognize()` trả None, banner đỏ trên web, log error chi tiết (kiểm tra deps + model file + venv path) |
| CNN model thiếu / load fail | `detect()` trả mọi spot `is_occupied=False, model_status="not_loaded"` |
| CNN backend init fail | Fallback sang `EdgeParkingDetector` (log error) |
| GPIO không có hardware | `gpiozero.PinFactoryFallback` warning suppressed; mọi component vào stub mode (no-op public methods) |
| `GPIOPinInUse` | LED/servo vào stub mode, không crash app |
| CSV corrupt timestamp | `clear_log` keep entry (không strict) |
| `runtime_overrides.json` corrupt | Log warning + bỏ qua, dùng config.yaml nguyên gốc |
| Retention scheduler crash | Catch + log + tiếp tục vòng sau |

---

## 13. Deployment

### 13.1 Setup script (`bash setup.sh`) — all-in-one

`setup.sh` ở root repo gộp 5 phase trong 1 file (apt + pip + yolov5 + udev + systemd + verify). Idempotent. Service unit + udev wizard inline (không cần file `.service` riêng).

**Phase flag**:
- (mặc định) full setup: chạy phase 1-3 + verify, prompt phase 4 (udev) + phase 5 (systemd)
- `--minimal` — chỉ phase 1-3 (skip prompt udev/systemd)
- `--skip-apt` / `--skip-pip` / `--skip-yolo` — skip phase tương ứng
- `--udev` / `--udev-show` / `--udev-uninstall` — chỉ chạy udev wizard
- `--systemd` / `--systemd-uninstall` — chỉ chạy systemd
- `--user <name>` — override user cho systemd (default `$SUDO_USER`)

**Phase 1 (apt)** — cài: `python3-opencv`, `python3-numpy`, `python3-yaml`, `python3-picamera2`, `python3-smbus`, `python3-gpiozero`, `tesseract-ocr` + `tesseract-ocr-vie`, `libatlas-base-dev`, `libcamera-dev`, `libtesseract-dev`, ...

**Phase 2 (pip)** — `sudo pip install --break-system-packages --timeout 300 --retries 5 -r requirements.txt`. opencv đã skip trong requirements (apt đã cài) → tránh tải wheel 29 MB từ PyPI dễ timeout.

**Phase 3 (yolov5)** — `pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision` + `pip install yolov5>=7.0.13`. Verify model `.pt` files tồn tại.

### 13.2 USB camera port pinning (`setup.sh --udev`)

Interactive 3-mode:
- **setup** (`sudo bash setup.sh --udev`): rút tất cả cam → cắm lần lượt từng cam vào cổng USB muốn dùng cho mỗi role → script đọc `KERNELS` path → ghi `/etc/udev/rules.d/99-parking-cameras.rules`
- `--udev-show`: xem mapping hiện tại (không cần sudo)
- `--udev-uninstall`: xóa rule

Rule format:
```
SUBSYSTEM=="video4linux", KERNELS=="1-1.4:1.0", ATTR{index}=="0", SYMLINK+="cam_gate_in"
SUBSYSTEM=="video4linux", KERNELS=="1-1.3:1.0", ATTR{index}=="0", SYMLINK+="cam_gate_out"
SUBSYSTEM=="video4linux", KERNELS=="1-1.2:1.0", ATTR{index}=="0", SYMLINK+="cam_overview"
```

`KERNELS=="X-Y.Z:I.F"` match đường vật lý của port USB → symlink survival reboot/hotplug. `ATTR{index}=="0"` chỉ symlink node frame chính (UVC cam thường tạo 2 node `/dev/video*` per device — node 0 capture, node 1 metadata). Khi cắm cam vào cổng sai → symlink không xuất hiện → app warn + camera ở pending mode (USBCamera retry mỗi 5s).

### 13.3 Auto-start (`setup.sh --systemd`)

Service unit được render và viết trực tiếp vào `/etc/systemd/system/parking_lot.service` từ heredoc trong `setup.sh::write_service_unit()`:

```ini
[Unit]
Description=PLsm - He thong bai do xe thong minh (2-gate)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=<TARGET_USER>
Group=<TARGET_USER>
WorkingDirectory=<REPO_DIR>
ExecStart=/usr/bin/python3 main.py
Restart=always
RestartSec=5
KillSignal=SIGTERM
TimeoutStopSec=30
StandardOutput=journal
StandardError=journal
SyslogIdentifier=parking_lot
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=<REPO_DIR>/data <REPO_DIR>/logs
SupplementaryGroups=gpio video i2c

[Install]
WantedBy=multi-user.target
```

`Restart=always` + `TimeoutStopSec=30` đảm bảo crash recovery + đủ thời gian cleanup hardware. `SupplementaryGroups=gpio video i2c` cấp quyền truy cập `/dev/gpiomem`, `/dev/video*`, `/dev/i2c-*` mà không cần root. Gỡ: `sudo bash setup.sh --systemd-uninstall`.

> **Lưu ý**: `ExecStart` dùng `/usr/bin/python3` (system Python). Nếu có venv local từ máy dev (vd `venv/bin/python3`), service sẽ KHÔNG dùng — phải cài `torch` + `yolov5` vào system Python qua `setup.sh` phase yolov5.

### 13.4 Bảo mật

Web Flask **KHÔNG có auth** trên các endpoint thay đổi state:
- `/api/gates/*/open|close|toggle`, `/api/barrier/*`
- `/api/mode` PUT
- `/api/vehicles` POST/DELETE
- `/api/store/clear`, `/api/store/retention/run`
- `/api/ir/*/trigger`
- `/api/parking_map` PUT, `/api/detection/threshold` PUT

**Deploy CHỈ trong LAN tin cậy.** Khi expose ra internet, dùng:
- Reverse proxy (nginx/Caddy) + basic auth + HTTPS
- VPN (WireGuard / Tailscale)
- Hoặc implement Flask-Login + CSRF token (chưa có)

---

## 14. Testing

`run_tests.sh` chạy 15 file. Tất cả test chạy được trên máy dev (không cần hardware) nhờ stub mode.

| # | File | Phạm vi |
|---|------|---------|
| 1 | `test_db.py` | CRUD CSV, thread-safe Lock, monkey-patch path |
| 2 | `test_retention.py` | RetentionScheduler stop/start/run_once |
| 3 | `test_camera.py` | USBCamera + MockCamera (graceful degradation) |
| 4 | `test_detection.py` | EdgeParkingDetector + polygon validate + back-compat rect |
| 5 | `test_hardware.py` | GPIO smoke (stub mode) |
| 6 | `test_servo.py` | PWMServoController + BarrierServo + MultiServoController |
| 7 | `test_led_hc595.py` | HC595Display + FakeChain (mô phỏng đúng 74HC595 SR/QR) |
| 8 | `test_lcd.py` | I2CLCD stub mode |
| 9 | `test_gate_cluster.py` | GateCluster compose + safety hold + cleanup idempotent |
| 10 | `test_ir_trigger.py` | IRTriggerHandler cooldown, mode, duck-typed barrier |
| 11 | `test_plate.py` | ContourPlateDetector + Tesseract |
| 12 | `test_plate_scanner.py` | OnDemandPlateScanner + ScanResult |
| 13 | `test_yolov5_recognizer.py` | Yolov5Recognizer (skip nếu thiếu deps/model) |
| 14 | `test_pipeline.py` | Tích hợp ParkingPipeline + concurrent |
| 15 | `test_cnn_detector.py` | CNNParkingDetector: factory, OOB polygon, live update, missing_model_graceful, inference_speed |

Tổng: ~200 test. CI nên chạy `bash run_tests.sh` (set -e).

---

## 15. Extension patterns

### 15.1 Thêm camera backend (vd RTSP)

```python
# modules/camera_manager/rtsp_camera.py
from modules.camera_manager.base import BaseCamera

class RTSPCamera(BaseCamera):
    def __init__(self, url: str, resolution): ...
    def read(self): ...
    def release(self): ...
```

Đăng ký vào `modules/camera_manager/__init__.py`. Nếu cần inject từ config, mở rộng `ParkTerm._init_cameras` để switch theo `cameras.<name>.type`.

### 15.2 Thêm parking detector backend (vd YOLOv8)

```python
# modules/parking_detector/yolo_detector.py
class YoloParkingDetector(BaseParkingDetector):
    @staticmethod
    def validate_spots(spots): return EdgeParkingDetector.validate_spots(spots)
    def detect(self, frame): ...
    def update_spots(...) / update_threshold(...): ...
```

Đăng ký vào `__init__.py::create_detector` (lazy import). Thêm `detection.backend: yolo` trong config + extra args (`yolo_model`, `yolo_conf`).

### 15.3 Thêm plate recognizer backend

`create_recognizer(backend, **kwargs)` factory. Concrete impl kế thừa `BasePlateRecognizer`, implement `_detect_plate` + `_read_plate`. Đăng ký vào `factory.py` + `__init__.py`. Phải thread-safe (Lock quanh inference) và graceful (`_available=False` khi thiếu deps/model).

### 15.4 Thêm gate cluster custom

Subclass `GateCluster`:
```python
class GateInWithCapacityCheck(GateCluster):
    def __init__(self, db, **kwargs):
        super().__init__(**kwargs)
        self._db = db
    def open(self) -> bool:
        if self._db.get_free_spots_count() <= 0:
            self._led.show_warning()
            return False
        return super().open()
```

### 15.5 Thêm hardware backend (vd MAX7219 LED, PCA9685 servo)

Tạo file mới kế thừa ABC tương ứng. KHÔNG sửa impl cũ.

---

## 16. Quy ước code

| Khía cạnh | Quy ước |
|----------|---------|
| Python | 3.11+, PEP 8 |
| File names | `snake_case` |
| Class | `PascalCase` |
| Function/method | `snake_case` |
| Constant | `UPPER_SNAKE_CASE` |
| ABC | prefix `Base` (`BaseCamera`, `BaseGateCluster`) |
| Module run standalone | mỗi file có `if __name__ == "__main__":` cho hardware test |
| Thread safety | `threading.Lock` / `RLock` cho shared state |
| Logging | `logging`, KHÔNG `print()` trong production |
| Database | CSV (KHÔNG SQLite) |
| GPIO | `gpiozero`, fallback stub khi thiếu hardware |
| Public hardware method | KHÔNG raise → trả `False/None` + log |
| Pi5 install | `pip install --break-system-packages` (Bookworm policy) |
| Comments | hạn chế · chỉ ghi WHY khi không hiển nhiên |

---

## 17. Limits & roadmap

### 17.1 Giới hạn hiện tại

- **Web không auth**: chỉ deploy trong LAN tin cậy
- **CNN model trained trên synthetic data**: val_acc 98.67 % trên synthetic, **chưa verify trên ảnh thực site**. Workflow site-specific tuning đã có nhưng chưa có UI capture từ dashboard
- **Recognizer ~0.5–1 fps trên Pi5**: đủ cho event-driven IR (mỗi cooldown 3 s) nhưng không thể continuous OCR
- **CSV không scale**: 10 chỗ + ~vài event/phút OK; 100+ chỗ hoặc log nhiều năm sẽ chậm
- **Single-Pi**: không có HA / failover. Pi chết = hệ down hoàn toàn

### 17.2 Hướng mở rộng đã có hooks

- **Endpoint capture training data từ dashboard** (chụp + crop polygon ROI 1 click → save vào `data/training/{empty,occupied}/`)
- **Auto re-train trigger** khi đủ N ảnh mới
- **Multi-bãi**: tách database layer thành REST microservice (mỗi Pi là node, central server)
- **Quantize CNN INT8**: giảm latency từ ~50 ms còn ~15 ms trên Pi5
- **Push notification**: webhook khi gate denied / xe lạ vào

---

## 18. Sequence diagrams (chính)

### 18.1 Xe vào cổng VÀO (happy path, mode `whitelist`)

```
Xe                IR sensor       gpiozero      GateCluster   IRTriggerHandler   Scanner        Recognizer    DB         GateCluster
                  (FC-51)         callback      _on_ir_       (gate_in)          (gate_in)      (YOLOv5)                  servo+LED
                                                triggered

approach()──────► HIGH→LOW──────► fire(0.02s)──► fan-out────► __call__()
                                                              cooldown OK
                                                              ─────────────────► scan_now()
                                                                                  read()─────────────────────► (cam_gate_in latest frame)
                                                                                  ◄─── frame
                                                                                  recognize(frame)──────────► detect plate (YOLOv5n)
                                                                                                              ◄── crop bbox
                                                                                                              deskew + parse chars
                                                                                                              ◄── plate text
                                                                                                              save crop /plates/...
                                                                                  ◄── ScanResult
                                                              is_whitelisted(plate)─────────────────────────────► CSV scan
                                                              ◄── True
                                                              db.log_entry("IN", plate, image)──────────────────► append CSV
                                                              cluster.open()────────────────────────────────────────────────► servo→open_angle
                                                                                                                              LED đỏ off + xanh on
                                                                                                                              Timer(5s) → auto-close
park()
…5s…                                                                                                                          Timer fires
                                                                                                                              close():
                                                                                                                                if IR triggered → block
                                                                                                                                else: servo→close, LED đỏ on
```

### 18.2 ParkingThread cập nhật chỗ trống

```
ParkingThread          cam_overview      detector            DB                HC595Display
(loop interval=2s)     (USBCamera        (Edge|CNN)
                        daemon thread)

read()─────────────► [latest frame copy]
                      ◄── frame
detect(frame)────────────────────────────►
                                          snapshot spots+threshold (lock)
                                          for spot:
                                            bbox crop, polygon mask
                                            (Edge) Canny + countNonZero
                                            (CNN) build batch ROI
                                          (CNN) torch.no_grad model.forward
                                          ◄── results
for spot in results:
  update_spot(id, occ)─────────────────────────────────────► CSV update (lock)
free ← count_free
if changed:
  show_number(free)─────────────────────────────────────────────────────────► shift bytes + LOAD
sleep(2s)
```

### 18.3 Xe vào cổng (mode `whitelist`, plate KHÔNG có trong whitelist → DENIED)

```
… (flow giống 18.1 tới scan_now → ScanResult với plate text)

IRTriggerHandler:
  is_whitelisted(plate)──► CSV scan ──► False
  stats.denied += 1
  log warning
  notify_callback(summary)
  ─── KHÔNG gọi cluster.open() ───
  ─── KHÔNG db.log_entry ───   (chỉ log khi allowed=True)
```

### 18.4 Manual control từ dashboard

```
Browser            Flask /api/gates/gate_in/open    MultiGateController    GateCluster.open()
                                                                          → servo → LED → Timer
fetch POST ──────► route_open(name="gate_in") ───► open("gate_in") ─────► open()
                   ◄── jsonify({success: True})                            ◄── True
```

### 18.5 Live reload polygon từ web map editor

```
Browser SVG editor       Flask /api/parking_map (PUT)        EdgeParkingDetector       parking_map.json
                         (body: {spots: [...]})              (held by ParkTerm)         (file)

drag vertex ──save────►  validate JSON
                         detector.update_spots(new_spots)─►  validate_spots (raise nếu sai)
                                                              swap self.spots_config (lock)
                                                              return count
                         atomic write parking_map.json ──────────────────────────────────► tmp + os.replace
                         ◄── jsonify({success, count})
                         (next ParkingThread tick dùng spots mới)
```

---

## 19. Tham khảo nhanh

| Câu hỏi | File |
|---------|------|
| Toàn bộ orchestrator + threads | `park_term.py` |
| Mọi cấu hình | `config/config.yaml` + `config/parking_map.json` |
| Pin assignment thực tế | `config/config.yaml` (gates section) |
| Schema spot polygon | `modules/parking_detector/edge_detector.py::validate_spots` |
| IR → scan → open logic | `modules/plate_scanner/ir_trigger.py::trigger` |
| Gate state machine | `modules/gate_cluster/gate_cluster.py::open/close/_on_ir_triggered` |
| Camera reader thread | `modules/camera_manager/usb_camera.py::_update` |
| 74HC595 protocol | `modules/led_7_segment/hc595_display.py` + `segments.py` |
| Web API + MJPEG | `modules/web_ui/server.py` |
| Database CRUD | `database/db_manager.py` |
| Auto-cleanup logic | `database/retention.py` |
| Synthetic dataset | `tools/generate_synthetic_parking_data.py` |
| Training CNN | `tools/train_parking_classifier.py` |
| udev camera mapping | `setup.sh --udev` (phase `phase_udev` trong setup.sh) |
| systemd unit | `setup.sh --systemd` (heredoc trong `write_service_unit()` — không có `.service` file riêng) |
| Per-module guidelines | `modules/<name>/CLAUDE.md` |
