"""Flask web server for PLsm parking dashboard.

Provides REST API, MJPEG camera streams, plate scanning, and a dashboard.
Designed to run as a daemon thread inside ParkTerm orchestrator.
"""

import base64
import logging
import os
import threading
import time

import cv2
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


def add_recent_plate(plate_number, confidence, image_path=""):
    """Them 1 bien so vao danh sach recent (goi tu bat ky thread nao)."""
    entry = {
        "plate_number": plate_number,
        "confidence": round(confidence, 2),
        "image_path": os.path.basename(image_path) if image_path else "",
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


def create_web_app(db, cam_gate=None, cam_overview=None,
                   servo=None, config=None, gate_pipeline=None,
                   recognizer=None, scanner=None,
                   ir_sensor=None, ir_handler=None,
                   retention=None, plates_dir=None):
    """Factory tao Flask app voi references den shared components.

    Args:
        db: DatabaseManager instance.
        cam_gate: BaseCamera for gate camera (or None).
        cam_overview: BaseCamera for overview camera (or None).
        servo: BarrierServo instance (or None).
        config: Full config dict from config.yaml.
        gate_pipeline: GatePipeline instance for runtime mode switching.
        recognizer: BasePlateRecognizer instance for plate scanning.

    Returns:
        Flask app instance.
    """
    app = Flask(
        __name__,
        template_folder=os.path.join(os.path.dirname(__file__), "templates"),
        static_folder=os.path.join(os.path.dirname(__file__), "static"),
    )
    app.config["JSON_AS_ASCII"] = False

    _detect_cache = {"bbox": None, "last_scan": 0}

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
        return jsonify({
            "free_spots": free,
            "total_spots": total,
            "active_vehicles": len(active),
            "mode": mode,
            "gate_camera": cam_gate is not None,
            "overview_camera": cam_overview is not None,
            "scanner_ready": scanner is not None and scanner.is_available(),
            "ir_sensor_enabled": ir_sensor is not None,
            "ir_sensor_available": ir_sensor is not None and ir_sensor.is_available(),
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

    # ----- API: Barrier Control -----

    @app.route("/api/barrier/open", methods=["POST"])
    def api_barrier_open():
        if servo is None:
            return jsonify({"success": False, "error": "Servo disabled"}), 503
        servo.open_barrier()
        logger.info("Barrier opened via web")
        return jsonify({"success": True})

    @app.route("/api/barrier/close", methods=["POST"])
    def api_barrier_close():
        if servo is None:
            return jsonify({"success": False, "error": "Servo disabled"}), 503
        servo.close_barrier()
        logger.info("Barrier closed via web")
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
        if gate_pipeline:
            gate_pipeline._mode = new_mode
        logger.info("Mode changed to '%s' via web", new_mode)
        return jsonify({"success": True, "mode": new_mode})

    # ----- API: Plate Scan -----

    @app.route("/api/plate/scan", methods=["POST"])
    def api_plate_scan():
        # Uu tien scanner moi (gop camera + recognizer + DB log).
        # Fallback contour+recognizer cho backward-compat neu scanner=None.
        if scanner is not None:
            # Optional query params: ?action=IN|OUT&log=true|false
            action = request.args.get("action", "IN").upper()
            if action not in ("IN", "OUT"):
                action = "IN"
            log_to_db = request.args.get("log", "true").lower() != "false"
            result = scanner.scan_now(action=action, log_to_db=log_to_db)
            if result.plate_number:
                add_recent_plate(result.plate_number, result.confidence)
                logger.info("Web scan: %s (%.2f) action=%s logged=%s",
                            result.plate_number, result.confidence,
                            action, result.extra.get("logged"))
            status = 200 if result.success else 503
            return jsonify(result.to_dict()), status

        # ---- Fallback path (scanner chua wire) ----
        if cam_gate is None:
            return jsonify({"success": False, "error": "Camera gate disabled"}), 503
        if recognizer is None:
            return jsonify({"success": False, "error": "Recognizer not available"}), 503

        frame = cam_gate.read()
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
                add_recent_plate(plate_number, confidence)
                logger.info("Web scan: %s (%.2f)", plate_number, confidence)

            _, buf = cv2.imencode(".jpg", plate_img)
            plate_b64 = base64.b64encode(buf).decode("ascii")

            _detect_cache["bbox"] = (x, y, w, h)
        else:
            _detect_cache["bbox"] = None

        _, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
        frame_b64 = base64.b64encode(buf).decode("ascii")

        return jsonify({
            "success": True,
            "detected": detect_result is not None,
            "plate_number": plate_number,
            "confidence": round(confidence, 2) if confidence else 0,
            "frame": frame_b64,
            "plate_image": plate_b64,
        })

    @app.route("/api/plate/scan/debug", methods=["POST"])
    def api_plate_scan_debug():
        """Detailed scan: tra ve raw frame + tat ca YOLO detect + OCR attempts.

        Dung khi recognize() fail va can biet recognizer "thay" gi:
        - Detect bbox count (ke ca conf thap 0.1)
        - OCR attempt cho 4 variant deskew + char count + avg conf
        - Raw + annotated frame b64 cho UI
        """
        if cam_gate is None:
            return jsonify({"success": False, "error": "Camera gate disabled"}), 503
        if recognizer is None:
            return jsonify({"success": False, "error": "Recognizer not available"}), 503

        frame = cam_gate.read()
        if frame is None:
            return jsonify({"success": False, "error": "Khong co frame"}), 503

        # Encode raw frame
        ok, raw_buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        raw_b64 = base64.b64encode(raw_buf).decode("ascii") if ok else None

        # Goi debug_scan neu recognizer ho tro, fallback sang recognize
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
                "note": "recognizer khong support debug_scan, hien output thong qua recognize() only",
            }

        # Annotate frame voi bbox + plate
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
            "raw_frame": raw_b64,
            "annotated_frame": ann_b64,
            "debug": debug,
        })

    # ----- API: IR Sensor + Manual Trigger -----

    @app.route("/api/ir/status")
    def api_ir_status():
        """Trang thai IR sensor + thong ke handler."""
        return jsonify({
            "enabled": ir_sensor is not None,
            "available": ir_sensor is not None and ir_sensor.is_available(),
            "triggered_now": ir_sensor.is_triggered() if ir_sensor is not None else False,
            "pin": ir_sensor.pin if ir_sensor is not None else None,
            "stats": ir_handler.stats if ir_handler is not None else None,
        })

    @app.route("/api/ir/trigger", methods=["POST"])
    def api_ir_trigger_manual():
        """Manually trigger IR handler flow tu web (test khi khong co IR vat ly).

        Goi same handler nhu IR sensor activated -> scan + check whitelist + open barrier.
        Respect cooldown.
        """
        if ir_handler is None:
            return jsonify({"success": False, "error": "IR handler not configured"}), 503
        summary = ir_handler.trigger(source="manual_web")
        if summary is None:
            return jsonify({
                "success": False,
                "error": "cooldown",
                "message": "Trigger bi bo qua boi cooldown - thu lai sau",
            }), 429
        # Cap nhat recent plates list
        if summary.get("plate"):
            add_recent_plate(summary["plate"], summary.get("confidence", 0))
        return jsonify({
            "success": True,
            "plate_number": summary.get("plate"),
            "confidence": round(summary.get("confidence", 0), 2),
            "allowed": summary.get("allowed", False),
            "opened": summary.get("opened", False),
            "logged": summary.get("logged", False),
            "error": summary.get("error"),
            "frame": summary.get("frame_b64"),
            "plate_image": summary.get("plate_b64"),
        })

    @app.route("/api/plate/recent")
    def api_plate_recent():
        limit = request.args.get("limit", 20, type=int)
        return jsonify(get_recent_plates(limit))

    # ----- API: Store management (clear log/plates + retention scheduler) -----

    @app.route("/api/store/status")
    def api_store_status():
        """Trang thai retention + so luong record + plate images."""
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
        """Manual clear store. Body JSON: {target: "log|plates|spots|vehicles|all", older_than_days: int|null}.

        - target=log: xoa parking_log.csv
        - target=plates: xoa anh trong plates_dir
        - target=spots: reset spots ve trang thai trong (is_occupied='0')
        - target=vehicles: xoa whitelist - DANGER
        - target=all: log + plates + spots (KHONG xoa vehicles)
        - older_than_days: null -> xoa SACH; >=1 -> chi xoa cu hon N ngay
        """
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
        """Trigger retention scheduler chay 1 lan ngay (skip waiting interval)."""
        if retention is None:
            return jsonify({"success": False, "error": "retention disabled"}), 503
        result = retention.run_once()
        return jsonify({"success": True, **result})

    # ----- MJPEG Camera Streams -----

    def _mjpeg_gen(camera):
        while True:
            frame = camera.read()
            if frame is None:
                time.sleep(0.1)
                continue
            ret, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if not ret:
                continue
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n"
                   + jpeg.tobytes() + b"\r\n")
            time.sleep(0.05)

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

            ret, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            if not ret:
                continue
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n"
                   + jpeg.tobytes() + b"\r\n")
            time.sleep(0.05)

    @app.route("/video/gate")
    def video_gate():
        if cam_gate is None:
            return "Camera gate disabled", 503
        return Response(
            _mjpeg_gen(cam_gate),
            mimetype="multipart/x-mixed-replace; boundary=frame",
        )

    @app.route("/video/gate/detect")
    def video_gate_detect():
        if cam_gate is None:
            return "Camera gate disabled", 503
        return Response(
            _mjpeg_detect_gen(cam_gate),
            mimetype="multipart/x-mixed-replace; boundary=frame",
        )

    @app.route("/video/overview")
    def video_overview():
        if cam_overview is None:
            return "Camera overview disabled", 503
        return Response(
            _mjpeg_gen(cam_overview),
            mimetype="multipart/x-mixed-replace; boundary=frame",
        )

    # ----- Serve Plate Images -----

    @app.route("/plates/<path:filename>")
    def serve_plate_image(filename):
        return send_from_directory(PLATES_DIR, filename)

    return app
