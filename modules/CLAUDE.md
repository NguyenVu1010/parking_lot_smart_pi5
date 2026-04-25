# Modules - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua tat ca module xu ly cua he thong PLsm. Moi module la 1 **subdir
rieng**, co `base.py` (abstract base class) + 1 hoac nhieu concrete impl. Mo hinh
nay giup de mo rong: them backend moi chi can them file ke thua base.

## Cau truc tong quan

```
modules/
├── __init__.py                # re-export public API tat ca module
├── camera_manager/            # nguon hinh anh
├── direction_detector/        # phat hien huong xe (IN/OUT)
├── parking_detector/          # phat hien cho do trong/da do
├── servo_controller/          # dieu khien servo (API: name + angle)
├── led_7_segment/             # LED 7-segment qua 74HC595 daisy-chain
├── plate_recognition/         # OCR bien so (Tesseract / ONNX)
└── web_ui/                    # Flask dashboard
```

Moi subdir co:
- `__init__.py`: re-export public API
- `base.py`: abstract base class (ABC)
- 1+ concrete impl file
- `CLAUDE.md`: huong dan rieng cho module do

## Cac module

### `camera_manager/`
- `BaseCamera` (ABC): `read()`, `release()`, `resolution`
- `USBCamera(BaseCamera)`: OpenCV VideoCapture trong daemon thread, auto-reconnect
- `MockCamera(BaseCamera)`: cycle qua anh trong thu muc, dung cho debug mode

### `direction_detector/`
- `BaseDirectionDetector` (ABC): `detect(frame) -> "IN"|"OUT"|None`, `reset()`
- `MOG2DirectionDetector(BaseDirectionDetector)`: BackgroundSubtractorMOG2 + 2 virtual line

### `parking_detector/`
- `BaseParkingDetector` (ABC): `detect(frame) -> list[dict]`, `count_free()` (static)
- `EdgeParkingDetector(BaseParkingDetector)`: Canny edge density trong moi ROI

### `servo_controller/` (API: ten + goc)
- `BaseServoController` (ABC): `__init__(name)`, `set_angle(angle)`, `current_angle`, `cleanup()`
- `PWMServoController(BaseServoController)`: gpiozero.AngularServo, stub khi khong co hardware
- `BarrierServo(PWMServoController)`: them `open_barrier()`/`close_barrier()` + auto-close timer

### `led_7_segment/` (74HC595 daisy-chain backend)
- `BaseLEDDisplay` (ABC): `show_number(n)`, `clear()`, `cleanup()`, `is_available()`
- `HC595Display(BaseLEDDisplay)`: chuoi 74HC595 daisy-chain, static display
  (moi digit 1 chip rieng, khong multiplex). Chi 3 GPIO DATA/CLK/LOAD.
  Ho tro common anode (default voi UHMXE-595-2) + reverse_order.

### `plate_recognition/`
- `BasePlateRecognizer` (ABC): `_detect_plate()`, `_read_plate()` + pipeline `recognize()`
- `ContourPlateDetector`: tim vung bien so bang contour analysis (shared)
- `TesseractRecognizer(BasePlateRecognizer)`: Tesseract OCR
- `ONNXRecognizer(BasePlateRecognizer)`: YOLOv8n + CRNN
- `create_recognizer(backend, **kwargs)`: factory

### `web_ui/`
- `create_web_app(db, cam_gate, cam_overview, servo, config, gate_pipeline, recognizer) -> Flask`
- 14+ REST API + 3 MJPEG streams + dashboard HTML/CSS/JS
- Chay nhu daemon thread trong ParkTerm

## Quy tac code chung

- Moi module subdir PHAI co `base.py` voi abstract base class
- Concrete class PHAI ke thua base, co the chay doc lap (`if __name__ == "__main__"`)
- Tat ca class PHAI nhan config qua constructor (khong hardcode)
- Dung `logging` module, KHONG dung `print()` trong production
- Thread-safe: moi shared state phai co lock
- Graceful degradation: stub mode khi khong co hardware (gpiozero missing/no pin factory)
- Public method KHONG raise (cho hardware modules) - tra False/None va log
- Docstring cho moi class va public method

## Mo rong them backend

1. Tao file moi trong subdir tuong ung (vd `modules/camera_manager/rtsp_camera.py`)
2. Ke thua abstract base (`BaseCamera`, `BaseDirectionDetector`, ...)
3. Implement cac abstract method
4. Dang ky vao `__init__.py` cua subdir
5. Cap nhat `modules/__init__.py` neu can re-export
6. Cap nhat `CLAUDE.md` cua subdir
7. Them test trong `tests/`
