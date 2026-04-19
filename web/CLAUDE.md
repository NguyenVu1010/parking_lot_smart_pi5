# Web - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua web dashboard Flask cho he thong PLsm.
Chay nhu 1 daemon thread (WebThread) trong ParkTerm orchestrator.
Truy cap: http://192.168.1.26:5000 (hoac http://raspberrypi.local:5000)

## Files

### server.py
- `create_web_app(db, cam_gate, cam_overview, servo, config, gate_pipeline, recognizer)` -> Flask app
- 14+ REST API endpoints (xem CLAUDE.md goc)
- MJPEG streaming: raw feed + annotated feed (plate detection overlay)
- Plate scan: chup frame -> OCR -> tra ve ket qua + anh base64
- `add_recent_plate()` / `get_recent_plates()`: shared list, thread-safe
- Flask `threaded=True`, `use_reloader=False` (chay trong thread)

### templates/dashboard.html
- Single-page dashboard, dark theme
- Sections: status cards, camera feeds, plate scan, parking grid, barrier control, log, whitelist
- Toggle: "Nhan dien bien so" (chuyen sang /video/gate/detect)
- Toggle: "Tu dong scan" (polling /api/plate/scan moi 3s)

### static/style.css
- CSS variables cho dark theme
- CSS Grid layout, responsive (mobile-friendly)
- Color coding: xanh=trong, do=da do, cam=xe trong bai

### static/app.js
- Vanilla JS, khong framework
- Polling: status+spots moi 2s, log moi 5s
- Functions: scanPlate(), toggleAutoScan(), toggleDetect(), addVehicle(), removeVehicle()
- MJPEG camera feeds tu dong qua <img src="/video/gate">

## Quy tac
- KHONG dung framework JS (React, Vue...) - giu nhe cho Pi 5
- API tra ve JSON, error co format `{success: false, error: "..."}`
- MJPEG stream: JPEG quality 70%, ~20 FPS, sleep 0.05s giua frames
- Plate scan: detect chay moi 0.5s cho annotated feed (tranh qua tai CPU)
