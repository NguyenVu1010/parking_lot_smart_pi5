# Module web_ui - Huong dan cho sub-agent

## Pham vi
Web dashboard Flask cho he thong PLsm 2-gate. Chay nhu daemon thread
(WebThread) trong ParkTerm. Truy cap: `http://192.168.1.26:5000`.

## Cau truc
```
web_ui/
├── __init__.py                 # export create_web_app, add_recent_plate, get_recent_plates
├── server.py                   # Flask app + REST API + MJPEG streams
├── templates/dashboard.html    # Single-page dashboard
├── static/app.js               # Vanilla JS (no framework)
├── static/style.css            # CSS variables, grid layout
└── CLAUDE.md
```

## Public API

### `create_web_app(db, cameras=None, gates=None, config=None, recognizer=None, scanners=None, ir_handlers=None, retention=None, plates_dir=None) -> Flask`

| Param | Kieu | Mo ta |
|-------|------|-------|
| `db` | `DatabaseManager` | bat buoc |
| `cameras` | `dict[str, BaseCamera]` | keys: `"gate_in"`, `"gate_out"`, `"overview"` |
| `gates` | `MultiGateController` | 2 cum cong (gate_in, gate_out) |
| `config` | `dict` | full config tu yaml |
| `recognizer` | `BasePlateRecognizer` | shared cho ca 2 scanner |
| `scanners` | `dict[str, OnDemandPlateScanner]` | keys: `"gate_in"`, `"gate_out"` |
| `ir_handlers` | `dict[str, IRTriggerHandler]` | keys: `"gate_in"`, `"gate_out"` |
| `retention` | `RetentionScheduler\|None` | optional |
| `plates_dir` | `str\|None` | absolute path |

### `add_recent_plate(plate_number, confidence, image_path="", gate=None)` / `get_recent_plates(limit=20)`
Shared thread-safe list cua bien so doc gan day. `gate` field (NEW) cho biet
plate doc tu cong nao.

## Endpoints

### Per-gate
| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/api/status` | GET | Tong hop: `gates` dict (state/IR per gate) |
| `/api/gates` | GET | List 2 gate + state |
| `/api/gates/<name>/open\|close\|toggle` | POST | Dieu khien 1 gate |
| `/api/gates/<name>/status` | GET | State + IR + scanner |
| `/api/plate/scan?gate=...&action=IN\|OUT&log=true` | POST | Scan tu cam tuong ung |
| `/api/plate/scan/debug?gate=...` | POST | Detailed YOLO + 4 OCR trace |
| `/api/ir/<name>/status\|trigger` | GET / POST | Per-gate IR |
| `/video/gate_in`, `/video/gate_out` | GET | MJPEG raw |
| `/video/gate_in/detect`, `/video/gate_out/detect` | GET | MJPEG + bbox |
| `/video/overview` | GET | MJPEG overview cam |

### Chung
| Route | Method | Chuc nang |
|-------|--------|-----------|
| `/` | GET | Dashboard HTML |
| `/api/spots`, `/api/log`, `/api/active` | GET | - |
| `/api/vehicles`, `/api/vehicles/<plate>` | GET / POST / DELETE | Whitelist |
| `/api/mode` | GET / PUT | Apply cho ca 2 ir_handlers |
| `/api/plate/recent` | GET | Co `gate` field |
| `/api/store/status\|clear` | GET / POST | Quan ly retention + clear log/plates |
| `/api/store/retention/run` | POST | Force retention 1 lan |
| `/plates/<filename>` | GET | Serve anh |

### Back-compat alias (route to gate_in)
- `/api/barrier/open\|close` -> `/api/gates/gate_in/open\|close`
- `/api/ir/status` -> top-level fields = gate_in (kem `gates` dict day du)
- `/api/ir/trigger` -> `/api/ir/gate_in/trigger`
- `/video/gate`, `/video/gate/detect` -> `/video/gate_in[/detect]`

## Quy tac
- KHONG dung framework JS (React, Vue ...) - giu nhe cho Pi 5
- API tra JSON, error format `{success: false, error: "..."}`
- MJPEG: JPEG quality 70%, sleep 0.05s giua frames (~20 FPS)
- Plate scan: detect chay moi 0.5s cho annotated feed (tranh qua tai CPU)
- Flask `threaded=True`, `use_reloader=False`
- KHONG auth tren cac endpoint thay doi state -> deploy chi trong LAN tin cay
