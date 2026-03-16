"""ParkTerm - He thong bai do xe thong minh (OOP)."""

import json
import logging
import os
import signal
import sys
import threading
import time

import yaml

from database.db_manager import DatabaseManager
from modules.camera_manager import CameraStream, MockCameraStream
from modules.direction_detector import DirectionDetector
from modules.display_controller import DisplayController
from modules.parking_detector import ParkingDetector
from modules.plate_recognition import create_recognizer
from modules.servo_controller import ServoController
from web import create_web_app

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class GatePipeline:
    """Pipeline 1: Camera cong - phat hien xe VAO/RA, OCR, servo."""

    def __init__(self, camera, direction_detector, recognizer,
                 servo, db, mode, stop_event):
        self._camera = camera
        self._direction = direction_detector
        self._recognizer = recognizer
        self._servo = servo
        self._db = db
        self._mode = mode
        self._hold_time = servo.hold_time
        self._stop_event = stop_event
        self._logger = logging.getLogger("PLsm.Gate")

    def run(self):
        """Vong lap chinh: doc frame -> direction -> OCR -> servo."""
        self._logger.info("Gate pipeline bat dau (mode: %s)", self._mode)

        while not self._stop_event.is_set():
            frame = self._camera.read()
            if frame is None:
                time.sleep(0.1)
                continue

            direction = self._direction.detect(frame)
            if direction is None:
                time.sleep(0.05)
                continue

            self._logger.info("Phat hien xe: huong %s", direction)

            result = self._recognizer.recognize(frame)
            if result is None:
                self._logger.warning("Khong nhan dien duoc bien so")
                time.sleep(0.5)
                continue

            plate = result["plate_number"]
            image_path = result["image_path"]
            self._logger.info(
                "Bien so: %s (conf: %.2f)", plate, result["confidence"]
            )

            if direction == "IN":
                if not self._handle_entry(plate, image_path):
                    continue
            elif direction == "OUT":
                if not self._handle_exit(plate, image_path):
                    continue

            time.sleep(self._hold_time + 1)
            self._direction.reset()

        self._logger.info("Gate pipeline ket thuc")

    def _handle_entry(self, plate, image_path):
        free_spots = self._db.get_free_spots_count()
        if free_spots <= 0:
            self._logger.warning("Het cho trong, tu choi xe %s", plate)
            return False

        if self._mode == "whitelist" and not self._db.is_whitelisted(plate):
            self._logger.warning("Xe %s khong co trong whitelist", plate)
            return False

        self._logger.info("Cho phep xe %s VAO (con %d cho)", plate, free_spots)
        self._servo.open_barrier()
        self._db.log_entry(plate, "IN", image_path)
        return True

    def _handle_exit(self, plate, image_path):
        if not self._db.is_vehicle_inside(plate):
            self._logger.warning("Xe %s khong co trong bai", plate)
            return False

        self._logger.info("Cho phep xe %s RA", plate)
        self._servo.open_barrier()
        self._db.log_entry(plate, "OUT", image_path)
        return True


class ParkingPipeline:
    """Pipeline 2: Camera toan canh - phat hien cho trong, cap nhat LED."""

    def __init__(self, camera, detector, db, display, check_interval,
                 stop_event):
        self._camera = camera
        self._detector = detector
        self._db = db
        self._display = display
        self._interval = check_interval
        self._stop_event = stop_event
        self._logger = logging.getLogger("PLsm.Parking")

    def run(self):
        """Vong lap chinh: doc frame -> detect spots -> CSV -> LED."""
        last_free = -1
        self._logger.info("Parking pipeline bat dau")

        while not self._stop_event.is_set():
            frame = self._camera.read()
            if frame is None:
                time.sleep(0.5)
                continue

            results = self._detector.detect(frame)

            for spot in results:
                self._db.update_spot(spot["id"], spot["is_occupied"])

            free_count = ParkingDetector.count_free(results)
            if free_count != last_free:
                self._logger.info("Cho trong: %d/%d", free_count, len(results))
                self._display.show_number(free_count)
                last_free = free_count

            time.sleep(self._interval)

        self._logger.info("Parking pipeline ket thuc")


class ParkTerm:
    """Orchestrator chinh - khoi tao components, chay pipelines, cleanup."""

    def __init__(self):
        self._config = self._load_yaml("config/config.yaml")
        self._parking_map = self._load_json("config/parking_map.json")
        self._setup_logging()
        self._logger = logging.getLogger("PLsm")
        self._stop_event = threading.Event()

        self._db = None
        self._cam_gate = None
        self._cam_overview = None
        self._servo = None
        self._display = None
        self._gate_pipeline = None
        self._parking_pipeline = None
        self._web_app = None

    # ------------------------------------------------------------------
    # Config & Logging
    # ------------------------------------------------------------------

    @staticmethod
    def _load_yaml(relative_path):
        path = os.path.join(BASE_DIR, relative_path)
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    @staticmethod
    def _load_json(relative_path):
        path = os.path.join(BASE_DIR, relative_path)
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _setup_logging(self):
        log_dir = os.path.join(BASE_DIR, "logs")
        os.makedirs(log_dir, exist_ok=True)
        log_file = os.path.join(log_dir, "app.log")

        from logging.handlers import RotatingFileHandler

        # Format: TIMESTAMP | LEVEL | THREAD | MODULE | message
        fmt = (
            "%(asctime)s.%(msecs)03d | %(levelname)-8s | %(threadName)-14s "
            "| %(name)-25s | %(message)s"
        )
        datefmt = "%Y-%m-%d %H:%M:%S"

        formatter = logging.Formatter(fmt, datefmt=datefmt)

        # File handler: rotate 2MB, giu 5 file backup
        file_handler = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.setLevel(logging.DEBUG)

        # Console handler: chi INFO tro len
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        console_handler.setLevel(logging.INFO)

        root = logging.getLogger()
        root.setLevel(logging.DEBUG)
        root.addHandler(file_handler)
        root.addHandler(console_handler)

    # ------------------------------------------------------------------
    # Khoi tao components va pipelines
    # ------------------------------------------------------------------

    def _init_components(self):
        cfg = self._config

        # Database
        self._db = DatabaseManager()
        self._db.init_db()
        self._db.init_spots(self._parking_map["spots"])

        # Cameras (real or mock)
        debug_cfg = cfg.get("debug", {})
        use_mock = debug_cfg.get("enabled", False)

        gate_cfg = cfg["cameras"]["gate"]
        overview_cfg = cfg["cameras"]["overview"]

        if use_mock:
            test_dir = os.path.join(BASE_DIR, debug_cfg.get("test_images", "data/test_images/"))
            mock_fps = debug_cfg.get("fps", 2)
            self._logger.info("DEBUG MODE: dung test images tu %s", test_dir)
            self._cam_gate = MockCameraStream(
                test_dir, tuple(gate_cfg["resolution"]), fps=mock_fps
            )
            if overview_cfg.get("enabled", True):
                self._cam_overview = MockCameraStream(
                    test_dir, tuple(overview_cfg["resolution"]), fps=mock_fps
                )
        else:
            if gate_cfg.get("enabled", True):
                self._cam_gate = CameraStream(
                    gate_cfg["device_id"], tuple(gate_cfg["resolution"])
                )
            else:
                self._logger.warning("Camera gate: DISABLED trong config")

            if overview_cfg.get("enabled", True):
                self._cam_overview = CameraStream(
                    overview_cfg["device_id"], tuple(overview_cfg["resolution"])
                )
            else:
                self._logger.warning("Camera overview: DISABLED trong config")

        # Servo
        if cfg["servo"].get("enabled", True):
            self._servo = ServoController(
                pin=cfg["servo"]["pin"],
                open_angle=cfg["servo"]["open_angle"],
                close_angle=cfg["servo"]["close_angle"],
                hold_time=cfg["servo"]["hold_time"],
            )
        else:
            self._logger.warning("Servo: DISABLED trong config")

        # Display
        disp_cfg = cfg["display"]
        if disp_cfg.get("enabled", True):
            self._display = DisplayController(
                data_pin=disp_cfg["data_pin"],
                clock_pin=disp_cfg["clock_pin"],
                latch_pin=disp_cfg["latch_pin"],
                dig1_pin=disp_cfg["dig1_pin"],
                dig2_pin=disp_cfg["dig2_pin"],
            )
        else:
            self._logger.warning("Display: DISABLED trong config")

        # Plate recognizer (dung chung cho gate pipeline + web scan)
        rec_cfg = cfg.get("recognition", {})
        plates_dir = os.path.join(BASE_DIR, cfg["storage"]["plates_dir"])
        self._recognizer = create_recognizer(
            backend=rec_cfg.get("backend", "tesseract"),
            plates_dir=plates_dir,
        )

        # Gate pipeline (can cam_gate + servo)
        if self._cam_gate:
            dir_cfg = cfg["direction"]
            direction_detector = DirectionDetector(
                line_a_y=dir_cfg["line_a_y"],
                line_b_y=dir_cfg["line_b_y"],
                min_contour_area=dir_cfg["min_contour_area"],
            )

            self._gate_pipeline = GatePipeline(
                camera=self._cam_gate,
                direction_detector=direction_detector,
                recognizer=self._recognizer,
                servo=self._servo,
                db=self._db,
                mode=cfg["parking"]["mode"],
                stop_event=self._stop_event,
            )

        # Parking pipeline (can cam_overview)
        if self._cam_overview:
            det_cfg = cfg["detection"]
            parking_detector = ParkingDetector(
                spots_config=self._parking_map["spots"],
                threshold=det_cfg["spot_occupied_threshold"],
            )

            self._parking_pipeline = ParkingPipeline(
                camera=self._cam_overview,
                detector=parking_detector,
                db=self._db,
                display=self._display,
                check_interval=det_cfg["check_interval"],
                stop_event=self._stop_event,
            )

        # Web dashboard
        web_cfg = cfg.get("web", {})
        if web_cfg.get("enabled", False):
            self._web_app = create_web_app(
                db=self._db,
                cam_gate=self._cam_gate,
                cam_overview=self._cam_overview,
                servo=self._servo,
                config=cfg,
                gate_pipeline=self._gate_pipeline,
                recognizer=self._recognizer,
            )
            self._web_host = web_cfg.get("host", "0.0.0.0")
            self._web_port = web_cfg.get("port", 5000)
        else:
            self._logger.warning("Web dashboard: DISABLED trong config")

        self._logger.info("Tat ca module san sang. Mode: %s", cfg["parking"]["mode"])

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _cleanup(self):
        self._logger.info("Dang don dep...")
        if self._cam_gate:
            self._cam_gate.release()
        if self._cam_overview:
            self._cam_overview.release()
        if self._servo:
            self._servo.cleanup()
        if self._display:
            self._display.cleanup()

    def run(self):
        """Khoi dong he thong, chay 2 pipeline, doi tin hieu tat."""
        self._logger.info("=" * 60)
        self._logger.info(">>> KHOI DONG - PLsm - He thong bai do xe thong minh")
        self._logger.info("=" * 60)

        signal.signal(signal.SIGINT, lambda *_: self._stop_event.set())
        signal.signal(signal.SIGTERM, lambda *_: self._stop_event.set())

        self._init_components()

        # Hien thi so cho trong ban dau
        free = self._db.get_free_spots_count()
        if self._display:
            self._display.show_number(free)
        self._logger.info("So cho trong ban dau: %d", free)

        # Khoi dong pipeline threads (chi nhung pipeline duoc bat)
        threads = []
        if self._gate_pipeline:
            threads.append(threading.Thread(
                target=self._gate_pipeline.run,
                name="GateThread",
                daemon=True,
            ))
        if self._parking_pipeline:
            threads.append(threading.Thread(
                target=self._parking_pipeline.run,
                name="ParkingThread",
                daemon=True,
            ))

        # Web dashboard thread
        if self._web_app:
            threads.append(threading.Thread(
                target=lambda: self._web_app.run(
                    host=self._web_host,
                    port=self._web_port,
                    threaded=True,
                    use_reloader=False,
                ),
                name="WebThread",
                daemon=True,
            ))

        if not threads:
            self._logger.warning("Khong co pipeline nao duoc bat!")

        for t in threads:
            t.start()
        self._logger.info("%d pipeline/service dang chay...", len(threads))

        try:
            while not self._stop_event.is_set():
                time.sleep(1)
        except KeyboardInterrupt:
            self._stop_event.set()

        self._cleanup()
        for t in threads:
            t.join(timeout=5)
        self._logger.info(">>> TAT MAY - He thong da dung.")
