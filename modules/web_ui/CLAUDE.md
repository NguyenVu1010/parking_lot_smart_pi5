# Module web_ui - Huong dan cho sub-agent

## Pham vi
Web dashboard Flask cho he thong PLsm. Chay nhu daemon thread (WebThread) trong
ParkTerm orchestrator. Truy cap: `http://192.168.1.26:5000`.

## Cau truc
```
web_ui/
├── __init__.py                 # export create_web_app, add_recent_plate, get_recent_plates
├── server.py                   # Flask app + REST API + MJPEG streams
├── templates/dashboard.html    # Single-page dashboard (dark theme)
├── static/app.js               # Vanilla JS (no framework)
├── static/style.css            # CSS variables, grid layout
└── CLAUDE.md
```

## Public API

### `create_web_app(db, cam_gate, cam_overview, servo, config, gate_pipeline, recognizer) -> Flask`
Factory tao Flask app voi references den shared components.
- `cam_gate`, `cam_overview`: `BaseCamera` (optional)
- `servo`: `BarrierServo` (optional)
- `recognizer`: `BasePlateRecognizer` (optional)

### `add_recent_plate(plate_number, confidence, image_path="")` / `get_recent_plates(limit=20)`
Shared thread-safe list cua bien so da doc gan day. Goi tu bat ky thread nao.

## Endpoints

| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/` | GET | Dashboard HTML |
| `/api/status` | GET | Tong hop trang thai |
| `/api/spots` | GET | Trang thai cho do |
| `/api/log` | GET | Lich su vao/ra |
| `/api/active` | GET | Xe dang trong bai |
| `/api/vehicles` | GET/POST | Whitelist |
| `/api/vehicles/<plate>` | DELETE | Xoa whitelist |
| `/api/barrier/open\|close` | POST | Mo/dong barrier |
| `/api/mode` | GET/PUT | Doc/doi che do |
| `/api/plate/scan` | POST | Chup + OCR |
| `/api/plate/recent` | GET | Bien so gan day |
| `/video/gate` | GET | MJPEG gate raw |
| `/video/gate/detect` | GET | MJPEG gate + bbox |
| `/video/overview` | GET | MJPEG overview |
| `/plates/<filename>` | GET | Serve anh bien so |

## Quy tac
- KHONG dung framework JS (React, Vue ...) - giu nhe cho Pi 5
- API tra JSON, error co format `{success: false, error: "..."}`
- MJPEG stream: JPEG quality 70%, ~20 FPS, sleep 0.05s giua frames
- Plate scan: detect chay moi 0.5s cho annotated feed (tranh qua tai CPU)
- Flask `threaded=True`, `use_reloader=False` (chay trong thread)
