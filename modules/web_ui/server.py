"""Flask web server for PLsm parking dashboard - 2-gate architecture.

Provides REST API, MJPEG camera streams (per gate), plate scanning, and dashboard.
Designed to run as a daemon thread inside ParkTerm orchestrator.

Component refs (passed via create_web_app kwargs):
    - cameras    : dict {"gate_in", "gate_out", "overview"} -> BaseCamera
    - gates      : MultiGateController (2 cum: gate_in + gate_out)
    - scanners   : dict {"gate_in", "gate_out"} -> OnDemandPlateScanner
    - ir_handlers: dict {"gate_in", "gate_out"} -> IRTriggerHandler

Back-compat: cac route cu (`/api/barrier/*`, `/video/gate`, `/api/ir/*`,
`/api/plate/scan` khong query) van work, default tro ve gate_in.
"""

import base64
import json
import logging
import os
import tempfile
import threading
import time

import cv2
from datetime import datetime
from pathlib import Path
from modules.parking_detector.base import extract_polygon_roi, extract_polygon_natural
from flask import (Flask, Response, jsonify, render_template, request,
                   send_from_directory)

logger = logging.getLogger(__name__)

# BASE_DIR = repo root (3 levels up: web_ui/server.py -> web_ui -> modules -> root)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLATES_DIR = os.path.join(BASE_DIR, "data", "plates")

# Shared recent plate detections (thread-safe)
_recent_plates = []
_recent_lock = threading.Lock()
MAX_RECENT = 50


def add_recent_plate(plate_number, confidence, image_path="", gate=None):
    """Them 1 bien so vao danh sach recent (goi tu bat ky thread nao)."""
    entry = {
        "plate_number": plate_number,
        "confidence": round(confidence, 2),
        "image_path": os.path.basename(image_path) if image_path else "",
        "gate": gate,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with _recent_lock:
        _recent_plates.insert(0, entry)
        if len(_recent_plates) > MAX_RECENT:
            _recent_plates.pop()


def get_recent_plates(limit=20):
    """Lay danh sach bien so gan nhat."""
    with _recent_lock:
        return list(_recent_plates[:limit])


_overrides_lock = threading.Lock()


def _write_overrides(path, section, vals):
    """Atomic merge `vals` into `section` of overrides JSON file.

    Format: {"detection": {"spot_occupied_threshold": 65}, ...}
    Atomic: write to tmp + rename. Khong duoc partial-write neu crash.
    """
    with _overrides_lock:
        data = {}
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = {}
        if not isinstance(data, dict):
            data = {}
        section_data = data.setdefault(section, {})
        if not isinstance(section_data, dict):
            section_data = data[section] = {}
        section_data.update(vals)

        dir_ = os.path.dirname(path) or "."
        os.makedirs(dir_, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(dir=dir_, prefix=".overrides.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, path)
        except Exception:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise


def create_web_app(db, cameras=None, gates=None, config=None,
                   lcd=None, lcd_text_path=None,
                   recognizer=None, scanners=None, ir_handlers=None,
                   retention=None, plates_dir=None,
                   parking_detector=None, parking_map_path=None,
                   overrides_path=None):
    """Factory tao Flask app voi references den shared components.

    Args:
        db: DatabaseManager instance.
        cameras: dict {"gate_in", "gate_out", "overview"} -> BaseCamera.
        gates: MultiGateController quan ly 2 cum cong (gate_in + gate_out).
        config: Full config dict from config.yaml.
        recognizer: BasePlateRecognizer instance for plate scanning.
        scanners: dict {"gate_in", "gate_out"} -> OnDemandPlateScanner.
        ir_handlers: dict {"gate_in", "gate_out"} -> IRTriggerHandler.
        retention: RetentionScheduler instance (or None).
        plates_dir: absolute path to plate images dir.
        parking_detector: EdgeParkingDetector instance - cho phep update spots
            + threshold qua web (live reload, khong restart).
        parking_map_path: absolute path config/parking_map.json - de persist
            khi user save spots tu web editor.
        overrides_path: absolute path data/runtime_overrides.json - de persist
            cac thay doi config tu web (vd threshold) ma khong dung config.yaml.

    Returns:
        Flask app instance.
    """
    cameras = cameras or {}
    scanners = scanners or {}
    ir_handlers = ir_handlers or {}

    app = Flask(
        __name__,
        template_folder=os.path.join(os.path.dirname(__file__), "templates"),
        static_folder=os.path.join(os.path.dirname(__file__), "static"),
    )
    app.config["JSON_AS_ASCII"] = False

    # ----- Helpers -----

    def _resolve_gate_name(default="gate_in"):
        """Lay gate name tu ?gate= query, default gate_in."""
        name = (request.args.get("gate") or default).strip()
        return name

    def _gate_status(name):
        """Tra dict trang thai 1 cum cong."""
        if gates is None or name not in gates:
            return None
        cluster = gates.get(name)
        ir_handler = ir_handlers.get(name)
        return {
            "name": name,
            "state": cluster.state,
            "available": cluster.is_available(),
            "is_obstacle": cluster.is_obstacle(),
            "camera_ready": cameras.get(name) is not None,
            "scanner_ready": scanners.get(name) is not None
                             and scanners[name].is_available(),
            "ir_handler_stats": ir_handler.stats if ir_handler else None,
        }

    # ----- Dashboard -----

    @app.route("/")
    def dashboard():
        return render_template("dashboard.html")

    # ----- API: Status -----

    @app.route("/api/status")
    def api_status():
        spots = db.get_all_spots()
        total = len(spots)
        free = sum(1 for s in spots if s.get("is_occupied", "0") == "0")
        active = db.get_active_vehicles()
        mode = config.get("parking", {}).get("mode", "all") if config else "all"
        gate_names = gates.names() if gates else []
        return jsonify({
            "free_spots": free,
            "total_spots": total,
            "active_vehicles": len(active),
            "mode": mode,
            "cameras": {n: (cameras.get(n) is not None)
                        for n in ("gate_in", "gate_out", "overview")},
            "gates": {n: _gate_status(n) for n in gate_names},
            "recognizer_available":
                recognizer is not None
                and getattr(recognizer, "is_available", lambda: True)(),
        })

    # ----- API: Parking Spots -----

    @app.route("/api/spots")
    def api_spots():
        return jsonify(db.get_all_spots())

    # ----- API: Parking Log -----

    @app.route("/api/log")
    def api_log():
        limit = request.args.get("limit", 30, type=int)
        rows = db.get_log(limit=limit)
        rows.reverse()
        return jsonify(rows)

    # ----- API: Active Vehicles -----

    @app.route("/api/active")
    def api_active():
        return jsonify(db.get_active_vehicles())

    # ----- API: Whitelist CRUD -----

    @app.route("/api/vehicles")
    def api_vehicles_list():
        return jsonify(db.get_all_vehicles())

    @app.route("/api/vehicles", methods=["POST"])
    def api_vehicles_add():
        data = request.get_json(silent=True) or {}
        plate = data.get("plate_number", "").strip().upper()
        owner = data.get("owner_name", "").strip()
        if not plate:
            return jsonify({"success": False, "error": "Thieu bien so"}), 400
        ok = db.add_vehicle(plate, owner)
        if not ok:
            return jsonify({"success": False, "error": "Bien so da ton tai"}), 409
        return jsonify({"success": True})

    @app.route("/api/vehicles/<plate>", methods=["DELETE"])
    def api_vehicles_remove(plate):
        ok = db.remove_vehicle(plate)
        if not ok:
            return jsonify({"success": False, "error": "Khong tim thay"}), 404
        return jsonify({"success": True})

    # ----- API: Gates control (2-gate) -----

    @app.route("/api/gates")
    def api_gates_list():
        """Liet ke tat ca cum cong + state."""
        names = gates.names() if gates else []
        return jsonify({n: _gate_status(n) for n in names})

    @app.route("/api/gates/<name>/open", methods=["POST"])
    def api_gate_open(name):
        if gates is None or name not in gates:
            return jsonify({"success": False, "error": f"Gate '{name}' not found"}), 404
        ok = gates.open(name)
        logger.info("Gate %s opened via web (ok=%s)", name, ok)
        return jsonify({"success": bool(ok), "gate": name, "state": gates.states().get(name)})

    @app.route("/api/gates/<name>/close", methods=["POST"])
    def api_gate_close(name):
        if gates is None or name not in gates:
            return jsonify({"success": False, "error": f"Gate '{name}' not found"}), 404
        ok = gates.close(name)
        logger.info("Gate %s closed via web (ok=%s)", name, ok)
        return jsonify({"success": bool(ok), "gate": name, "state": gates.states().get(name)})

    @app.route("/api/gates/<name>/toggle", methods=["POST"])
    def api_gate_toggle(name):
        if gates is None or name not in gates:
            return jsonify({"success": False, "error": f"Gate '{name}' not found"}), 404
        ok = gates.toggle(name)
        return jsonify({"success": bool(ok), "gate": name, "state": gates.states().get(name)})

    @app.route("/api/gates/<name>/status")
    def api_gate_status(name):
        st = _gate_status(name)
        if st is None:
            return jsonify({"success": False, "error": f"Gate '{name}' not found"}), 404
        return jsonify(st)

    # ----- Back-compat: barrier endpoints (route to gate_in) -----

    @app.route("/api/barrier/open", methods=["POST"])
    def api_barrier_open():
        if gates is None or "gate_in" not in gates:
            return jsonify({"success": False, "error": "gate_in disabled"}), 503
        gates.open("gate_in")
        logger.info("Barrier (gate_in) opened via legacy /api/barrier/open")
        return jsonify({"success": True})

    @app.route("/api/barrier/close", methods=["POST"])
    def api_barrier_close():
        if gates is None or "gate_in" not in gates:
            return jsonify({"success": False, "error": "gate_in disabled"}), 503
        gates.close("gate_in")
        logger.info("Barrier (gate_in) closed via legacy /api/barrier/close")
        return jsonify({"success": True})

    # ----- API: Mode Switch -----

    @app.route("/api/mode", methods=["GET"])
    def api_mode_get():
        mode = config.get("parking", {}).get("mode", "all") if config else "all"
        return jsonify({"mode": mode})

    @app.route("/api/mode", methods=["PUT"])
    def api_mode_set():
        data = request.get_json(silent=True) or {}
        new_mode = data.get("mode", "").strip().lower()
        if new_mode not in ("all", "whitelist"):
            return jsonify({"success": False, "error": "Mode: all hoac whitelist"}), 400
        if config:
            config["parking"]["mode"] = new_mode
        # Update mode tren tat ca IR handler (thay cho gate_pipeline cu)
        for h in ir_handlers.values():
            try:
                h._mode = new_mode
            except Exception:
                pass
        logger.info("Mode changed to '%s' via web (applied to %d handlers)",
                    new_mode, len(ir_handlers))
        return jsonify({"success": True, "mode": new_mode})

    # ----- API: Plate Scan -----

    @app.route("/api/plate/scan", methods=["POST"])
    def api_plate_scan():
        """Scan tu mot cong cu the (?gate=gate_in|gate_out, default gate_in).

        Optional: ?action=IN|OUT (default theo gate), ?log=true|false.
        """
        gate_name = _resolve_gate_name()
        scanner = scanners.get(gate_name)
        cam = cameras.get(gate_name)

        if scanner is not None:
            default_action = "OUT" if gate_name == "gate_out" else "IN"
            action = request.args.get("action", default_action).upper()
            if action not in ("IN", "OUT"):
                action = default_action
            log_to_db = request.args.get("log", "true").lower() != "false"
            result = scanner.scan_now(action=action, log_to_db=log_to_db)
            if result.plate_number:
                add_recent_plate(result.plate_number, result.confidence,
                                 gate=gate_name)
                logger.info("Web scan [%s]: %s (%.2f) action=%s logged=%s",
                            gate_name, result.plate_number, result.confidence,
                            action, result.extra.get("logged"))
            payload = result.to_dict()
            payload["gate"] = gate_name
            status = 200 if result.success else 503
            return jsonify(payload), status

        # ---- Fallback: contour + recognizer (no scanner wired) ----
        if cam is None:
            return jsonify({"success": False, "error": f"Camera {gate_name} disabled"}), 503
        if recognizer is None:
            return jsonify({"success": False, "error": "Recognizer not available"}), 503

        frame = cam.read()
        if frame is None:
            return jsonify({"success": False, "error": "Khong co frame"}), 503

        from modules.plate_recognition import ContourPlateDetector
        detector = ContourPlateDetector()
        detect_result = detector.detect_with_bbox(frame)

        annotated = frame.copy()
        plate_b64 = None
        plate_number = None
        confidence = 0

        if detect_result:
            plate_img, (x, y, w, h) = detect_result
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 255, 0), 3)
            ocr_result = recognizer.read_plate(plate_img)
            if ocr_result:
                plate_number, confidence = ocr_result
                cv2.putText(annotated, f"{plate_number} ({confidence:.0%})",
                            (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX,
                            0.9, (0, 255, 0), 2)
                add_recent_plate(plate_number, confidence, gate=gate_name)
            _, buf = cv2.imencode(".jpg", plate_img)
            plate_b64 = base64.b64encode(buf).decode("ascii")

        _, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
        frame_b64 = base64.b64encode(buf).decode("ascii")

        return jsonify({
            "success": True,
            "gate": gate_name,
            "detected": detect_result is not None,
            "plate_number": plate_number,
            "confidence": round(confidence, 2) if confidence else 0,
            "frame": frame_b64,
            "plate_image": plate_b64,
        })

    @app.route("/api/plate/scan/debug", methods=["POST"])
    def api_plate_scan_debug():
        """Detailed scan tu ?gate=... (default gate_in)."""
        gate_name = _resolve_gate_name()
        cam = cameras.get(gate_name)
        if cam is None:
            return jsonify({"success": False, "error": f"Camera {gate_name} disabled"}), 503
        if recognizer is None:
            return jsonify({"success": False, "error": "Recognizer not available"}), 503

        frame = cam.read()
        if frame is None:
            return jsonify({"success": False, "error": "Khong co frame"}), 503

        ok, raw_buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        raw_b64 = base64.b64encode(raw_buf).decode("ascii") if ok else None

        if hasattr(recognizer, "debug_scan"):
            debug = recognizer.debug_scan(frame)
        else:
            res = recognizer.recognize(frame)
            debug = {
                "available": True,
                "frame_size": [frame.shape[1], frame.shape[0]],
                "detect_count": 1 if res else 0,
                "final_plate": res.get("plate_number") if res else None,
                "final_confidence": res.get("confidence", 0) if res else 0,
                "note": "recognizer khong support debug_scan",
            }

        annotated = frame.copy()
        for box in debug.get("detect_boxes", []):
            color = (0, 255, 0) if box["confidence"] >= 0.5 else (0, 165, 255)
            cv2.rectangle(annotated,
                          (box["xmin"], box["ymin"]),
                          (box["xmax"], box["ymax"]),
                          color, 2)
            cv2.putText(annotated, f"{box['confidence']:.2f}",
                        (box["xmin"], max(0, box["ymin"] - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
        if debug.get("final_plate"):
            cv2.putText(annotated, f"{debug['final_plate']} ({debug['final_confidence']:.0%})",
                        (12, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)

        ok2, ann_buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
        ann_b64 = base64.b64encode(ann_buf).decode("ascii") if ok2 else None

        return jsonify({
            "success": True,
            "gate": gate_name,
            "raw_frame": raw_b64,
            "annotated_frame": ann_b64,
            "debug": debug,
        })

    # ----- API: IR Sensor + Manual Trigger (per-gate) -----

    @app.route("/api/ir/status")
    def api_ir_status_all():
        """Trang thai IR cua tat ca cong (back-compat: cung tra gate_in shape)."""
        out = {}
        for name in (gates.names() if gates else []):
            cluster = gates.get(name)
            handler = ir_handlers.get(name)
            out[name] = {
                "available": cluster.is_available(),
                "triggered_now": cluster.is_obstacle(),
                "stats": handler.stats if handler else None,
            }
        # Legacy shape: top-level fields = gate_in
        gi = out.get("gate_in", {})
        return jsonify({
            "gates": out,
            # legacy
            "enabled": "gate_in" in out,
            "available": gi.get("available", False),
            "triggered_now": gi.get("triggered_now", False),
            "stats": gi.get("stats"),
        })

    @app.route("/api/ir/<name>/status")
    def api_ir_status_one(name):
        if gates is None or name not in gates:
            return jsonify({"success": False, "error": f"Gate '{name}' not found"}), 404
        cluster = gates.get(name)
        handler = ir_handlers.get(name)
        return jsonify({
            "gate": name,
            "available": cluster.is_available(),
            "triggered_now": cluster.is_obstacle(),
            "stats": handler.stats if handler else None,
        })

    def _do_ir_trigger(name):
        handler = ir_handlers.get(name)
        if handler is None:
            return jsonify({"success": False, "error": f"IR handler for '{name}' not configured"}), 503
        summary = handler.trigger(source="manual_web")
        if summary is None:
            return jsonify({
                "success": False,
                "gate": name,
                "error": "cooldown",
                "message": "Trigger bi bo qua boi cooldown - thu lai sau",
            }), 429
        if summary.get("plate"):
            add_recent_plate(summary["plate"], summary.get("confidence", 0),
                             gate=name)
        return jsonify({
            "success": True,
            "gate": name,
            "plate_number": summary.get("plate"),
            "confidence": round(summary.get("confidence", 0), 2),
            "allowed": summary.get("allowed", False),
            "opened": summary.get("opened", False),
            "logged": summary.get("logged", False),
            "error": summary.get("error"),
            "frame": summary.get("frame_b64"),
            "plate_image": summary.get("plate_b64"),
        })

    @app.route("/api/ir/trigger", methods=["POST"])
    def api_ir_trigger_legacy():
        """Back-compat: trigger gate_in (?gate=gate_out de chuyen)."""
        return _do_ir_trigger(_resolve_gate_name())

    @app.route("/api/ir/<name>/trigger", methods=["POST"])
    def api_ir_trigger_one(name):
        return _do_ir_trigger(name)

    @app.route("/api/plate/recent")
    def api_plate_recent():
        limit = request.args.get("limit", 20, type=int)
        return jsonify(get_recent_plates(limit))

    # ----- API: Store management (clear log/plates + retention scheduler) -----

    @app.route("/api/store/status")
    def api_store_status():
        log_count = len(db.get_log(limit=10**9))
        vehicles_count = len(db.get_all_vehicles())
        plates_count = 0
        plates_size_mb = 0.0
        if plates_dir and os.path.isdir(plates_dir):
            for f in os.listdir(plates_dir):
                fp = os.path.join(plates_dir, f)
                if os.path.isfile(fp):
                    plates_count += 1
                    try:
                        plates_size_mb += os.path.getsize(fp) / (1024 * 1024)
                    except OSError:
                        pass
        return jsonify({
            "log_count": log_count,
            "vehicles_count": vehicles_count,
            "plates_count": plates_count,
            "plates_size_mb": round(plates_size_mb, 2),
            "retention_enabled": retention is not None,
            "retention_stats": retention.stats() if retention is not None else None,
        })

    @app.route("/api/store/clear", methods=["POST"])
    def api_store_clear():
        data = request.get_json(silent=True) or {}
        target = (data.get("target") or "").lower()
        otd = data.get("older_than_days")
        if otd is not None:
            try:
                otd = int(otd)
                if otd < 1:
                    return jsonify({"success": False, "error": "older_than_days phai >= 1"}), 400
            except (TypeError, ValueError):
                return jsonify({"success": False, "error": "older_than_days phai la int"}), 400

        result = {"success": True, "target": target, "older_than_days": otd}
        if target == "log":
            result["log_removed"] = db.clear_log(older_than_days=otd)
        elif target == "plates":
            if not plates_dir:
                return jsonify({"success": False, "error": "plates_dir not configured"}), 500
            result["plates_removed"] = db.clear_plates_dir(plates_dir, older_than_days=otd)
        elif target == "spots":
            if otd is not None:
                return jsonify({"success": False, "error": "spots reset khong support older_than_days"}), 400
            result["spots_reset"] = db.reset_spots()
        elif target == "vehicles":
            if otd is not None:
                return jsonify({"success": False, "error": "vehicles clear khong support older_than_days"}), 400
            result["vehicles_removed"] = db.clear_vehicles()
        elif target == "all":
            result["log_removed"] = db.clear_log(older_than_days=otd)
            if plates_dir:
                result["plates_removed"] = db.clear_plates_dir(plates_dir, older_than_days=otd)
            if otd is None:
                result["spots_reset"] = db.reset_spots()
        else:
            return jsonify({"success": False, "error": f"Unknown target '{target}'. Choose log/plates/spots/vehicles/all"}), 400
        logger.warning("store/clear: %s", result)
        return jsonify(result)

    @app.route("/api/store/retention/run", methods=["POST"])
    def api_retention_run():
        if retention is None:
            return jsonify({"success": False, "error": "retention disabled"}), 503
        result = retention.run_once()
        return jsonify({"success": True, **result})

    # ----- API: Snapshot (single JPEG) cho map editor -----

    @app.route("/api/snapshot/<cam_name>")
    def api_snapshot(cam_name):
        """Tra ve 1 frame JPEG tu camera. Dung lam canvas tinh cho map editor.

        Khac /video/<cam>: stream MJPEG lien tuc.
        """
        cam = cameras.get(cam_name)
        if cam is None:
            return jsonify({"success": False, "error": f"Camera '{cam_name}' not available"}), 404
        frame = cam.read()
        if frame is None:
            return jsonify({"success": False, "error": "Khong co frame (camera chua san sang)"}), 503
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            return jsonify({"success": False, "error": "JPEG encode fail"}), 500
        h, w = frame.shape[:2]
        # Headers giup frontend tinh toa do (natural size co the # display size)
        return Response(buf.tobytes(),
                        mimetype="image/jpeg",
                        headers={"X-Frame-Width": str(w), "X-Frame-Height": str(h)})

    # ----- API: Parking map editor -----

    @app.route("/api/parking-map", methods=["GET"])
    def api_parking_map_get():
        """Tra ve current spots config tu detector (live, khong tu file)."""
        if parking_detector is None:
            return jsonify({"success": False, "error": "Parking detector not configured"}), 503
        return jsonify({
            "spots": parking_detector.spots_config,
            "threshold": parking_detector.threshold,
        })

    @app.route("/api/parking-map", methods=["PUT"])
    def api_parking_map_put():
        """Validate + save spots vao parking_map.json + apply len detector ngay.

        Body JSON: {"spots": [{id, label, x1, y1, x2, y2}, ...]}
        """
        if parking_detector is None:
            return jsonify({"success": False, "error": "Parking detector not configured"}), 503
        if not parking_map_path:
            return jsonify({"success": False, "error": "parking_map_path not configured"}), 500

        data = request.get_json(silent=True) or {}
        spots = data.get("spots")
        if spots is None:
            return jsonify({"success": False, "error": "Missing 'spots' field"}), 400

        try:
            count = parking_detector.update_spots(spots)
        except ValueError as e:
            return jsonify({"success": False, "error": f"Invalid spots: {e}"}), 400

        # Persist atomic: write to tmp + rename
        try:
            payload = {"spots": parking_detector.spots_config}
            dir_ = os.path.dirname(parking_map_path)
            fd, tmp_path = tempfile.mkstemp(dir=dir_, prefix=".parking_map.", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2, ensure_ascii=False)
                os.replace(tmp_path, parking_map_path)
            except Exception:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
                raise
        except Exception as e:
            logger.exception("Save parking_map.json fail: %s", e)
            return jsonify({"success": False, "error": f"Save fail: {e}"}), 500

        # Cap nhat DB spots (sync schema neu them/bot spot)
        try:
            db.init_spots(parking_detector.spots_config)
        except Exception as e:
            logger.warning("DB sync sau update map: %s", e)

        logger.info("Parking map updated: %d spots saved + applied", count)
        return jsonify({
            "success": True,
            "count": count,
            "spots": parking_detector.spots_config,
        })

    # ----- API: Detection threshold (live + persist) -----

    @app.route("/api/detection/threshold", methods=["GET"])
    def api_threshold_get():
        if parking_detector is None:
            return jsonify({"success": False, "error": "Parking detector not configured"}), 503
        return jsonify({"threshold": parking_detector.threshold})

    @app.route("/api/detection/threshold", methods=["PUT"])
    def api_threshold_put():
        """Body JSON: {"threshold": 65, "persist": true}. persist=false chi runtime."""
        if parking_detector is None:
            return jsonify({"success": False, "error": "Parking detector not configured"}), 503

        data = request.get_json(silent=True) or {}
        try:
            new_thr = parking_detector.update_threshold(data.get("threshold"))
        except ValueError as e:
            return jsonify({"success": False, "error": str(e)}), 400

        persist = bool(data.get("persist", True))
        if persist and overrides_path:
            try:
                _write_overrides(overrides_path, "detection",
                                 {"spot_occupied_threshold": new_thr})
            except Exception as e:
                logger.warning("Write overrides fail: %s", e)
                return jsonify({"success": True, "threshold": new_thr,
                                "persist_warn": str(e)})

        # Sync vao config dict de /api/parking-map GET tra dung
        if config is not None:
            config.setdefault("detection", {})["spot_occupied_threshold"] = new_thr

        logger.info("Detection threshold updated: %d (persist=%s)", new_thr, persist)
        return jsonify({"success": True, "threshold": new_thr, "persisted": persist})

    # ----- API: Live spot edge_count (cho user tune threshold real-time) -----

    @app.route("/api/parking-map/preview")
    def api_parking_map_preview():
        """Chay detect 1 lan tren overview cam. Tra ve edge_count cua moi spot.

        UI dung de hien thi "spot 5: edge=72 (threshold=65 -> OCCUPIED)"
        khi user keo slider threshold.
        """
        if parking_detector is None:
            return jsonify({"success": False, "error": "Parking detector not configured"}), 503
        cam = cameras.get("overview")
        if cam is None:
            return jsonify({"success": False, "error": "Overview camera not available"}), 503
        frame = cam.read()
        if frame is None:
            return jsonify({"success": False, "error": "No frame"}), 503
        results = parking_detector.detect(frame)
        return jsonify({
            "threshold": parking_detector.threshold,
            "spots": results,
        })

    # ----- API: Training data labeler (CNN parking classifier) -----

    _TRAIN_ROOT = Path("data/training_real")

    @app.route("/api/training/capture", methods=["POST"])
    def api_training_capture():
        if cameras is None or "overview" not in cameras:
            return jsonify({"success": False, "error": "overview camera not configured"}), 503
        if parking_detector is None:
            return jsonify({"success": False, "error": "parking detector not configured"}), 503
        cam = cameras["overview"]
        frame = cam.read()
        if frame is None:
            return jsonify({"success": False, "error": "no frame from overview cam"}), 503
        h, w = frame.shape[:2]
        spots = parking_detector.spots_config
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        out_dir = _TRAIN_ROOT / "_unlabeled"
        out_dir.mkdir(parents=True, exist_ok=True)
        saved = []
        for spot in spots:
            polygon = spot.get("polygon")
            if not polygon:
                polygon = [[spot["x1"], spot["y1"]], [spot["x2"], spot["y1"]],
                           [spot["x2"], spot["y2"]], [spot["x1"], spot["y2"]]]
            crop = extract_polygon_roi(frame, polygon, 64)
            if crop is None:
                continue
            fn = f"{ts}_{int(spot['id']):02d}_{spot['label']}.jpg"
            cv2.imwrite(str(out_dir / fn), crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
            saved.append({"filename": fn, "spot_id": spot["id"], "spot_label": spot["label"]})
        logger.info("training/capture: saved %d crops", len(saved))
        return jsonify({"success": True, "captured": saved, "count": len(saved)})

    @app.route("/api/training/queue", methods=["GET"])
    def api_training_queue():
        unlabeled = _TRAIN_ROOT / "_unlabeled"
        items = []
        if unlabeled.exists():
            for f in sorted(unlabeled.glob("*.jpg")):
                parts = f.stem.rsplit("_", 1)
                spot_label = parts[1] if len(parts) >= 2 else ""
                items.append({"filename": f.name, "spot_label": spot_label})
        empty_count = len(list((_TRAIN_ROOT / "empty").glob("*.jpg"))) if (_TRAIN_ROOT / "empty").exists() else 0
        occ_count = len(list((_TRAIN_ROOT / "occupied").glob("*.jpg"))) if (_TRAIN_ROOT / "occupied").exists() else 0
        return jsonify({"items": items, "empty_count": empty_count, "occupied_count": occ_count})

    @app.route("/api/training/label", methods=["POST"])
    def api_training_label():
        data = request.get_json(silent=True) or {}
        filename = str(data.get("filename", ""))
        label = str(data.get("label", ""))
        if not filename or "/" in filename or ".." in filename or label not in ("empty", "occupied", "skip"):
            return jsonify({"success": False, "error": "invalid input"}), 400
        src = _TRAIN_ROOT / "_unlabeled" / filename
        if not src.exists():
            return jsonify({"success": False, "error": "file not found"}), 404
        if label == "skip":
            src.unlink()
            return jsonify({"success": True, "action": "skipped"})
        dst_dir = _TRAIN_ROOT / label
        dst_dir.mkdir(parents=True, exist_ok=True)
        src.rename(dst_dir / filename)
        return jsonify({"success": True, "action": "moved", "label": label})

    @app.route("/api/training/image/<path:filename>")
    def api_training_image(filename):
        if "/" in filename or ".." in filename:
            return "Invalid", 400
        for sub in ("_unlabeled", "empty", "occupied"):
            f = _TRAIN_ROOT / sub / filename
            if f.exists():
                return send_from_directory(str(f.parent.resolve()), filename)
        return "Not found", 404

    @app.route("/api/training/list", methods=["GET"])
    def api_training_list():
        label = request.args.get("label", "")
        if label not in ("empty", "occupied"):
            return jsonify({"success": False, "error": "label must be empty or occupied"}), 400
        d = _TRAIN_ROOT / label
        files = []
        if d.exists():
            for f in sorted(d.glob("*.jpg"), reverse=True):
                parts = f.stem.rsplit("_", 1)
                spot_label = parts[1] if len(parts) >= 2 else ""
                files.append({"filename": f.name, "spot_label": spot_label})
        return jsonify({"label": label, "files": files, "count": len(files)})

    @app.route("/api/training/delete", methods=["POST"])
    def api_training_delete():
        data = request.get_json(silent=True) or {}
        filename = str(data.get("filename", ""))
        label = str(data.get("label", ""))
        if not filename or "/" in filename or ".." in filename or label not in ("empty", "occupied", "_unlabeled"):
            return jsonify({"success": False, "error": "invalid input"}), 400
        f = _TRAIN_ROOT / label / filename
        if not f.exists():
            return jsonify({"success": False, "error": "file not found"}), 404
        f.unlink()
        logger.info("training/delete: %s/%s", label, filename)
        return jsonify({"success": True, "deleted": filename, "from": label})

    @app.route("/api/training/clear", methods=["POST"])
    def api_training_clear():
        data = request.get_json(silent=True) or {}
        target = str(data.get("target", ""))
        if target not in ("_unlabeled", "empty", "occupied", "all"):
            return jsonify({"success": False, "error": "target must be _unlabeled/empty/occupied/all"}), 400
        targets = ["_unlabeled", "empty", "occupied"] if target == "all" else [target]
        removed = 0
        for sub in targets:
            d = _TRAIN_ROOT / sub
            if not d.exists():
                continue
            for f in d.glob("*.jpg"):
                f.unlink()
                removed += 1
        logger.warning("training/clear: target=%s removed=%d", target, removed)
        return jsonify({"success": True, "target": target, "removed": removed})

    # ----- API: LCD text input -----

    @app.route("/api/lcd/text", methods=["GET"])
    def api_lcd_text_get():
        text = ""
        if lcd_text_path and os.path.exists(lcd_text_path):
            try:
                text = open(lcd_text_path).read().strip()
            except Exception:
                pass
        avail = False
        if lcd is not None:
            try:
                avail = bool(lcd.is_available())
            except Exception as e:
                logger.warning("lcd.is_available exception: %s", e)
                avail = False
        return jsonify({
            "text": text,
            "lcd_available": avail,
            "lcd_obj": str(type(lcd).__name__) if lcd else "None",
        })

    @app.route("/api/lcd/text", methods=["POST"])
    def api_lcd_text_set():
        data = request.get_json(silent=True) or {}
        text = str(data.get("text", "")).strip()
        if len(text) > 16:
            text = text[:16]
        if lcd_text_path:
            try:
                with open(lcd_text_path, "w") as f:
                    f.write(text)
            except Exception as e:
                return jsonify({"success": False, "error": f"persist fail: {e}"}), 500
        if lcd is not None and lcd.is_available():
            try:
                lcd.show_line(0, text)
            except Exception as e:
                return jsonify({"success": False, "error": f"lcd write fail: {e}"}), 500
        return jsonify({"success": True, "text": text})

    # ----- API: Camera FPS control (runtime override) -----

    @app.route("/api/cameras/<name>/fps", methods=["GET"])
    def api_cam_fps_get(name):
        if cameras is None or name not in cameras:
            return jsonify({"success": False, "error": "camera not found"}), 404
        cam = cameras[name]
        fps = cam.get_fps() if hasattr(cam, "get_fps") else None
        return jsonify({"name": name, "fps": fps})

    @app.route("/api/cameras/<name>/fps", methods=["POST"])
    def api_cam_fps_set(name):
        if cameras is None or name not in cameras:
            return jsonify({"success": False, "error": "camera not found"}), 404
        cam = cameras[name]
        if not hasattr(cam, "set_fps"):
            return jsonify({"success": False, "error": "set_fps not supported"}), 501
        data = request.get_json(silent=True) or {}
        try:
            fps = int(data.get("fps", 0))
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "fps must be int"}), 400
        if fps < 1 or fps > 30:
            return jsonify({"success": False, "error": "fps must be 1..30"}), 400
        ok = cam.set_fps(fps)
        return jsonify({"success": ok, "name": name, "fps": cam.get_fps()})

    @app.route("/api/gates/<name>/last_scan", methods=["GET"])
    def api_gate_last_scan(name):
        from modules.web_ui import get_last_scan
        result = get_last_scan(name)
        if result is None:
            return jsonify({"success": True, "result": None})
        return jsonify({"success": True, "result": result})

    # ----- MJPEG Camera Streams (per-gate) -----

    def _mjpeg_gen(camera):
        # Cap o ~30 FPS (~33ms/frame) - khong sleep cung duoc nhung tranh
        # ngon CPU khi browser dong stream nhung connection chua close.
        target_period = 1.0 / 15.0
        last_frame_id = None
        while True:
            frame = camera.read()
            if frame is None:
                time.sleep(0.05)
                continue
            # Skip duplicate (cam reader chua co frame moi)
            fid = id(frame)
            if fid == last_frame_id:
                time.sleep(0.005)
                continue
            last_frame_id = fid
            t0 = time.time()
            ret, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 45])
            if not ret:
                continue
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n"
                   + jpeg.tobytes() + b"\r\n")
            elapsed = time.time() - t0
            if elapsed < target_period:
                time.sleep(target_period - elapsed)

    def _mjpeg_detect_gen(camera):
        from modules.plate_recognition import ContourPlateDetector
        detector = ContourPlateDetector()
        bbox = None
        last_detect = 0

        while True:
            frame = camera.read()
            if frame is None:
                time.sleep(0.1)
                continue

            now = time.time()
            if now - last_detect > 0.5:
                result = detector.detect_with_bbox(frame)
                bbox = result[1] if result else None
                last_detect = now

            if bbox:
                x, y, w, h = bbox
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 3)
                cv2.putText(frame, "PLATE", (x, y - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

            ret, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 45])
            if not ret:
                continue
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n"
                   + jpeg.tobytes() + b"\r\n")
            time.sleep(0.066)

    def _stream_for(name, detect=False):
        cam = cameras.get(name)
        if cam is None:
            return f"Camera {name} disabled", 503
        gen = _mjpeg_detect_gen(cam) if detect else _mjpeg_gen(cam)
        return Response(gen, mimetype="multipart/x-mixed-replace; boundary=frame")

    @app.route("/video/gate_in")
    def video_gate_in():
        return _stream_for("gate_in")

    @app.route("/video/gate_in/detect")
    def video_gate_in_detect():
        return _stream_for("gate_in", detect=True)

    @app.route("/video/gate_out")
    def video_gate_out():
        return _stream_for("gate_out")

    @app.route("/video/gate_out/detect")
    def video_gate_out_detect():
        return _stream_for("gate_out", detect=True)

    # Back-compat: /video/gate -> gate_in
    @app.route("/video/gate")
    def video_gate_legacy():
        return _stream_for("gate_in")

    @app.route("/video/gate/detect")
    def video_gate_detect_legacy():
        return _stream_for("gate_in", detect=True)

    @app.route("/video/overview")
    def video_overview():
        return _stream_for("overview")

    # ----- Serve Plate Images -----

    @app.route("/plates/<path:filename>")
    def serve_plate_image(filename):
        return send_from_directory(PLATES_DIR, filename)

    return app
