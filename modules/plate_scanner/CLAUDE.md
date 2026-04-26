# Module plate_scanner - Huong dan cho sub-agent

## Pham vi
Trigger-based plate scanner. Goi 1 lan -> 1 ket qua. KHONG chay continuous loop.
Dung khi caller co control flow rieng (HTTP request, IR sensor, button GPIO,
CLI command) va chi can scan tai thoi diem cu the.

## Cau truc
```
plate_scanner/
├── __init__.py            # export BasePlateScanner, ScanResult, OnDemandPlateScanner
├── base.py                # BasePlateScanner (ABC) + ScanResult dataclass
├── on_demand_scanner.py   # OnDemandPlateScanner - gop camera + recognizer + DB log
└── CLAUDE.md
```

## Class chinh

### `ScanResult` (dataclass)
- `success: bool` - True neu camera + recognizer chay xong (ke ca khi khong tim thay plate)
- `plate_number: str | None` - chuoi bien so vd "59A1-12345"
- `confidence: float` - 0.0-1.0
- `image_path: str | None` - duong dan anh plate da save
- `frame_b64, plate_b64: str | None` - base64 JPEG cho UI
- `error: str | None` - vd "no_camera", "no_frame", "no_plate", "recognizer_error: ..."
- `to_dict() -> dict` - format chuan cho JSON response

### `BasePlateScanner` (ABC)
- `scan_now(action="IN", log_to_db=True) -> ScanResult` (abstract)
- `is_available() -> bool` (default True)

### `OnDemandPlateScanner(BasePlateScanner)`
- `__init__(camera, recognizer, db=None, encode_jpeg=True, jpeg_quality=80)`
- `camera`: BaseCamera (bat buoc) - co the la USBCamera, MockCamera...
- `recognizer`: BasePlateRecognizer (bat buoc) - vd Yolov5Recognizer
- `db`: DatabaseManager (optional) - neu co va `log_to_db=True`, scan thanh cong se goi `db.log_entry(plate, action, image_path)`
- Thread-safe via `threading.Lock` (serialize concurrent scan_now)
- Internal flow: camera.read() -> recognizer.recognize() -> optional db.log_entry() -> ScanResult

## Vi du

```python
from modules.plate_scanner import OnDemandPlateScanner
from modules.camera_manager import USBCamera
from modules.plate_recognition import create_recognizer
from database.db_manager import DatabaseManager

cam = USBCamera(device_id=0, resolution=(1280, 720))
rec = create_recognizer("yolov5")
db = DatabaseManager()
db.init_db()

scanner = OnDemandPlateScanner(camera=cam, recognizer=rec, db=db)

# Trigger tu HTTP endpoint:
result = scanner.scan_now(action="IN")
print(result.to_dict())

# Trigger tu IR sensor (gate_cluster):
ir_sensor.when_activated = lambda: scanner.scan_now(action="IN")

# Khong log DB, chi return:
result = scanner.scan_now(log_to_db=False)
```

## Quy tac mo rong
- Backend moi (vd `BurstPlateScanner` chup nhieu frame chon best, `RemotePlateScanner` qua RTSP) tao file moi ke thua `BasePlateScanner`
- Phai thread-safe: nhieu trigger source co the ban song song (HTTP + IR sensor)
- KHONG raise tu `scan_now()` - phai return `ScanResult(success=False, error=...)`
- Encode JPEG la optional (param `encode_jpeg`) de tiet kiem CPU khi caller khong can UI

## Khac biet voi modules cu

| Module | Input | Output | Use case |
|--------|-------|--------|----------|
| `plate_recognition.recognize()` | 1 frame numpy | dict {plate, conf, image_path} | Library API, caller tu chuan bi frame |
| `plate_scanner.scan_now()` | (none) | ScanResult voi b64 + DB log | Trigger-based, gop camera + DB |
| `GatePipeline` (park_term) | continuous frames qua MOG2 motion | log + servo control | Auto detect motion, suite cho gate luc xe toi |
