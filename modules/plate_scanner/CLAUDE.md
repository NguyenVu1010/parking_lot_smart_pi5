# Module plate_scanner - Huong dan cho sub-agent

## Pham vi
Trigger-based plate scanner + IR handler. Goi 1 lan -> 1 ket qua. KHONG
chay continuous loop. Dung trong he 2-gate: 1 scanner per cong + 1 IR
handler per cong.

## Cau truc
```
plate_scanner/
├── __init__.py            # export BasePlateScanner, ScanResult,
│                            OnDemandPlateScanner, IRTriggerHandler
├── base.py                # BasePlateScanner (ABC) + ScanResult dataclass
├── on_demand_scanner.py   # OnDemandPlateScanner - gop camera + recognizer + DB
├── ir_trigger.py          # IRTriggerHandler - glue IR -> scan -> mode -> open
└── CLAUDE.md
```

## Class chinh

### `ScanResult` (dataclass)
- `success: bool` - True neu camera + recognizer chay xong (ke ca khong tim plate)
- `plate_number: str | None`
- `confidence: float`
- `image_path: str | None`
- `frame_b64, plate_b64: str | None` - base64 JPEG cho UI
- `error: str | None` - vd `no_camera`, `no_frame`, `no_plate`, `recognizer_error: ...`
- `to_dict() -> dict` - format chuan cho JSON response

### `BasePlateScanner` (ABC)
- `scan_now(action="IN", log_to_db=True) -> ScanResult` (abstract)
- `is_available() -> bool` (default True)

### `OnDemandPlateScanner(BasePlateScanner)`
- `__init__(camera, recognizer, db=None, encode_jpeg=True, jpeg_quality=80)`
- Thread-safe via `threading.Lock` (serialize concurrent scan_now)
- Internal: `camera.read()` -> `recognizer.recognize()` -> optional
  `db.log_entry()` -> `ScanResult`

### `IRTriggerHandler`
- `__init__(scanner, barrier=None, db=None, mode="all", action="IN", cooldown=3.0, notify_callback=None)`
- `barrier` duck-typed:
  - `GateCluster.open()` (default trong 2-gate)
  - `BarrierServo.open_barrier()` (back-compat)
  - bat ky object co `.open()` hoac `.open_barrier()`
- `__call__()` / `trigger(source="ir_sensor")` -> dict summary hoac None
  (None = bo qua boi cooldown)
- Flow:
  1. Cooldown check
  2. `scanner.scan_now(action, log_to_db=False)` (log sau khi check whitelist)
  3. Khong plate -> log + summary, KHONG mo
  4. Mode=`all` -> mo
  5. Mode=`whitelist` -> kiem tra `db.is_whitelisted` -> mo neu OK
  6. Allowed: `db.log_entry` + `gate.open()`
  7. Optional `notify_callback(summary)`
- `stats` (property): dict `{triggers, scans_ok, opened, denied, no_plate}`

## Vi du - he 2-gate

```python
from modules.plate_scanner import OnDemandPlateScanner, IRTriggerHandler
from modules.gate_cluster import GateCluster, MultiGateController
from modules.camera_manager import USBCamera
from modules.plate_recognition import create_recognizer
from database.db_manager import DatabaseManager

cam_in  = USBCamera(device_id=0, resolution=(1280, 720))
cam_out = USBCamera(device_id=2, resolution=(1280, 720))
rec = create_recognizer("yolov5")
db  = DatabaseManager(); db.init_db()

gates = MultiGateController([
    GateCluster(name="gate_in",  servo_pin=18, ir_pin=17, red_led_pin=22, green_led_pin=23,
                safety_hold_on_obstacle=True),
    GateCluster(name="gate_out", servo_pin=12, ir_pin=16, red_led_pin=20, green_led_pin=21,
                safety_hold_on_obstacle=False),
])

# 1 scanner + 1 handler PER cong
scanner_in  = OnDemandPlateScanner(camera=cam_in,  recognizer=rec, db=db)
scanner_out = OnDemandPlateScanner(camera=cam_out, recognizer=rec, db=db)

handler_in  = IRTriggerHandler(scanner=scanner_in,  barrier=gates.get("gate_in"),
                                db=db, mode="whitelist", action="IN")
handler_out = IRTriggerHandler(scanner=scanner_out, barrier=gates.get("gate_out"),
                                db=db, mode="all", action="OUT")

# Wire: IR cua moi cum -> handler tuong ung
gates.get("gate_in").on_obstacle(handler_in)
gates.get("gate_out").on_obstacle(handler_out)
# Bay gio xe toi cong -> IR trigger -> handler scan + mo gate tu dong
```

## Quy tac mo rong
- Backend moi (`BurstPlateScanner`, `RemotePlateScanner`...) tao file moi ke
  thua `BasePlateScanner`
- Phai thread-safe: nhieu trigger source co the ban song song (HTTP + IR)
- KHONG raise tu `scan_now()` - phai return `ScanResult(success=False, error=...)`
- Encode JPEG la optional (param `encode_jpeg`) de tiet kiem CPU

## Khac biet voi recognizer

| Module | Input | Output | Use case |
|--------|-------|--------|----------|
| `plate_recognition.recognize()` | 1 frame numpy | dict {plate, conf, image_path} | Library API |
| `plate_scanner.scan_now()` | (none) | ScanResult voi b64 + DB log | Trigger-based, gop cam + DB |
| `IRTriggerHandler.__call__()` | (none) | summary dict | Glue IR -> scan -> mode -> open gate |
