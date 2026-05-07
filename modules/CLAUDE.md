# Modules - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua tat ca module xu ly. Moi module la 1 **subdir rieng**, co
`base.py` (ABC) + 1+ concrete impl. Mo hinh nay giup de mo rong: them backend
moi chi can them file ke thua base.

## Cau truc tong quan

```
modules/
├── __init__.py                  # re-export public API
├── camera_manager/              # nguon hinh anh (gate_in, gate_out, overview)
├── direction_detector/          # MOG2 (LEGACY - khong dung trong default 2-gate)
├── parking_detector/            # cho do trong/da do (canny edge ROI)
├── servo_controller/            # servo (PWMServoController + BarrierServo + MultiServoController)
├── led_7_segment/               # LED 7-segment qua 74HC595 daisy-chain
├── plate_recognition/           # Tesseract / ONNX / YOLOv5 + factory
├── plate_scanner/               # OnDemandPlateScanner + IRTriggerHandler
├── gate_cluster/                # GateCluster (servo + IR + 2 LED) + MultiGateController
├── lcd_display/                 # I2CLCD HD44780 + PCF8574 (optional)
└── web_ui/                      # Flask dashboard cho 2 cong
```

Moi subdir co: `__init__.py`, `base.py` (ABC), 1+ concrete impl, `CLAUDE.md`.

## Cac module

### `camera_manager/`
- `BaseCamera` (ABC): `read()`, `release()`, `resolution`
- `USBCamera(BaseCamera)`: OpenCV VideoCapture trong daemon thread, auto-reconnect
  (30 fail -> retry 3 lan), KHONG raise khi init thieu device
- `MockCamera(BaseCamera)`: cycle qua anh trong thu muc, dung cho debug mode

### `direction_detector/` (LEGACY)
- `BaseDirectionDetector` + `MOG2DirectionDetector`. Dung khi he chi co
  1 camera cong va can phan biet IN/OUT bang motion direction.
  **Khong active trong default 2-gate config** (moi cong da co cam rieng).

### `parking_detector/`
- `BaseParkingDetector`: `detect(frame) -> list[dict]`, `count_free()` (static)
- `EdgeParkingDetector`: Canny edge density trong moi ROI

### `servo_controller/`
- `BaseServoController` (ABC)
- `PWMServoController(BaseServoController)`: gpiozero.AngularServo, stub khi
  khong co hardware
- `BarrierServo(PWMServoController)`: them `open_barrier()`/`close_barrier()` +
  auto-close timer (set hold_time=0 khi compose vao GateCluster)
- `MultiServoController`: quan ly N servo theo ten

### `led_7_segment/`
- `BaseLEDDisplay` (ABC)
- `HC595Display(BaseLEDDisplay)`: chuoi 74HC595 daisy-chain, static (khong
  multiplex). 3 GPIO DATA/CLK/LOAD du dieu khien chuoi N module. Common
  anode (UHMXE-595-2) + reverse_order option.

### `plate_recognition/`
- `BasePlateRecognizer` + `ContourPlateDetector` (shared)
- `TesseractRecognizer` / `ONNXRecognizer` / `Yolov5Recognizer` (default)
- `create_recognizer(backend, **kwargs)` factory. `Yolov5Recognizer` reuse
  model + threading.Lock cho inference, ho tro 1+2 dong bien VN.

### `plate_scanner/`
- `BasePlateScanner` (ABC) + `ScanResult` dataclass
- `OnDemandPlateScanner`: trigger-based, gop camera + recognizer + DB log
- `IRTriggerHandler`: glue logic IR -> scan -> mode check -> open gate.
  Duck-typed, accept `GateCluster.open()` hoac `BarrierServo.open_barrier()`.

### `gate_cluster/`
- `BaseGateCluster` (ABC) + `GateCluster` concrete (servo + IR + 2 LED)
- `IRSensor`, `StatusLED` (component classes)
- `MultiGateController`: quan ly N cum cong theo ten. He PLsm dung 2 cum:
  `gate_in` (vao, safety_hold_on_obstacle=True) + `gate_out` (ra, =False)

### `lcd_display/` (optional)
- `BaseLCDDisplay` + `I2CLCD`: HD44780 qua PCF8574 backpack, 2 GPIO (SDA+SCL).
  Stub khi smbus/smbus2 khong co.

### `web_ui/`
- `create_web_app(db, cameras, gates, config, recognizer, scanners,
  ir_handlers, retention, plates_dir) -> Flask`
- `cameras`: dict {`gate_in`, `gate_out`, `overview`}
- `gates`: `MultiGateController`
- `scanners`, `ir_handlers`: dict {`gate_in`, `gate_out`}
- 30+ REST endpoint (per-gate + chung) + 5 MJPEG stream + dashboard.
  Back-compat alias cho endpoint cu (`/video/gate`, `/api/barrier/*`,
  `/api/ir/status|trigger`).

## Quy tac code chung

- Module subdir PHAI co `base.py` voi ABC
- Concrete class PHAI ke thua base, chay doc lap (`if __name__ == "__main__"`)
- Class nhan config qua constructor (KHONG hardcode)
- `logging`, KHONG `print()` trong production
- Thread-safe: shared state phai co lock (Lock / RLock)
- Graceful degradation: stub mode khi thieu hardware
- Public hardware method KHONG raise - tra False/None va log
- Docstring cho moi class va public method

## Mo rong them backend

1. Tao file moi trong subdir tuong ung (vd `modules/camera_manager/rtsp_camera.py`)
2. Ke thua abstract base
3. Implement abstract method
4. Dang ky vao `__init__.py` cua subdir
5. Cap nhat `modules/__init__.py` neu can re-export
6. Cap nhat `CLAUDE.md` cua subdir
7. Them test trong `tests/`
