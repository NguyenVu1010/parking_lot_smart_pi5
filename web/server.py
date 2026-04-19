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
import numpy as np
from flask import (Flask, Response, jsonify, render_template, request,
                   send_from_directory)

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
                   recognizer=None):
    """Factory tao Flask app voi references den shared components.

    Args:
        db: DatabaseManager instance.
        cam_gate: CameraStream for gate camera (or None).
        cam_overview: CameraStream for overview camera (or None).
        servo: ServoController instance (or None).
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

    # Cache for annotated feed: bbox from last detection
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
        """Chup frame hien tai, chay OCR, tra ve ket qua."""
        if cam_gate is None:
            return jsonify({"success": False, "error": "Camera gate disabled"}), 503
        if recognizer is None:
            return jsonify({"success": False, "error": "Recognizer not available"}), 503

        frame = cam_gate.read()
        if frame is None:
            return jsonify({"success": False, "error": "Khong co frame"}), 503

        # Detect plate with bounding box
        from modules.plate_recognition import ContourPlateDetector
        detector = ContourPlateDetector()
        detect_result = detector.detect_with_bbox(frame)

        annotated = frame.copy()
        plate_b64 = None
        plate_number = None
        confidence = 0

        if detect_result:
            plate_img, (x, y, w, h) = detect_result
            # Draw bbox on annotated frame
            cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 255, 0), 3)

            # Run OCR
            ocr_result = recognizer._read_plate(plate_img)
            if ocr_result:
                plate_number, confidence = ocr_result
                cv2.putText(annotated, f"{plate_number} ({confidence:.0%})",
                            (x, y - 10), cv2.FONT_HERSHEY_SIMPLEX,
                            0.9, (0, 255, 0), 2)
                add_recent_plate(plate_number, confidence)
                logger.info("Web scan: %s (%.2f)", plate_number, confidence)

            # Encode cropped plate as base64
            _, buf = cv2.imencode(".jpg", plate_img)
            plate_b64 = base64.b64encode(buf).decode("ascii")

            _detect_cache["bbox"] = (x, y, w, h)
        else:
            _detect_cache["bbox"] = None

        # Encode annotated frame as base64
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

    @app.route("/api/plate/recent")
    def api_plate_recent():
        limit = request.args.get("limit", 20, type=int)
        return jsonify(get_recent_plates(limit))

    # ----- MJPEG Camera Streams -----

    def _mjpeg_gen(camera):
        """Generator: encode frames as MJPEG stream."""
        while True:
            frame = camera.read()
            if frame is None:
                time.sleep(0.1)
                continue
            ret, jpeg = cv2.imencode(
                ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70]
            )
            if not ret:
                continue
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n"
                   + jpeg.tobytes() + b"\r\n")
            time.sleep(0.05)  # ~20 FPS

    def _mjpeg_detect_gen(camera):
        """MJPEG stream voi plate detection overlay."""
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
            # Chay detection moi 0.5 giay
            if now - last_detect > 0.5:
                result = detector.detect_with_bbox(frame)
                bbox = result[1] if result else None
                last_detect = now

            # Ve bbox neu co
            if bbox:
                x, y, w, h = bbox
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 3)
                cv2.putText(frame, "PLATE", (x, y - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

            ret, jpeg = cv2.imencode(
                ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70]
            )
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
        """Camera gate voi khung nhan dien bien so."""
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
