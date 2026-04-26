"""ParkTerm - He thong bai do xe thong minh (OOP)."""

import json
import logging
import os
import signal
import sys
import threading
import time
import warnings

# Suppress gpiozero PinFactoryFallback noise khi chay tren may dev (khong phai Pi).
# Hardware modules (BarrierServo, IRSensor, HC595Display, StatusLED) deu da co
# stub mode khi pin factory fail -> warnings nay safe to ignore.
warnings.filterwarnings("ignore", category=Warning, module="gpiozero.devices")
try:
    from gpiozero.exc import PinFactoryFallback  # type: ignore
    warnings.filterwarnings("ignore", category=PinFactoryFallback)
except ImportError:
    pass

import yaml

from database.db_manager import DatabaseManager
from database.retention import RetentionScheduler
from modules.camera_manager import USBCamera, MockCamera
from modules.direction_detector import MOG2DirectionDetector
from modules.led_7_segment import HC595Display
from modules.parking_detector import EdgeParkingDetector, BaseParkingDetector
from modules.gate_cluster import IRSensor
from modules.plate_recognition import create_recognizer
from modules.plate_scanner import IRTriggerHandler, OnDemandPlateScanner
from modules.servo_controller import BarrierServo
from modules.web_ui import create_web_app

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

            free_count = BaseParkingDetector.count_free(results)
            if free_count != last_free:
                self._logger.info("Cho trong: %d/%d", free_count, len(results))
                if self._display:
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
        self._scanner = None
        self._recognizer = None
        self._default_action = "IN"
        self._ir_sensor = None
        self._ir_handler = None
        self._retention = None
        self._plates_dir = None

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

        fmt = (
            "%(asctime)s.%(msecs)03d | %(levelname)-8s | %(threadName)-14s "
            "| %(name)-25s | %(message)s"
        )
        datefmt = "%Y-%m-%d %H:%M:%S"

        formatter = logging.Formatter(fmt, datefmt=datefmt)

        file_handler = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        file_handler.setLevel(logging.DEBUG)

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

        # Cameras
        debug_cfg = cfg.get("debug", {})
        use_mock = debug_cfg.get("enabled", False)

        gate_cfg = cfg["cameras"]["gate"]
        overview_cfg = cfg["cameras"]["overview"]

        if use_mock:
            test_dir = os.path.join(BASE_DIR, debug_cfg.get("test_images", "data/test_images/"))
            mock_fps = debug_cfg.get("fps", 2)
            self._logger.info("DEBUG MODE: dung test images tu %s", test_dir)
            self._cam_gate = MockCamera(
                test_dir, tuple(gate_cfg["resolution"]), fps=mock_fps
            )
            if overview_cfg.get("enabled", True):
                self._cam_overview = MockCamera(
                    test_dir, tuple(overview_cfg["resolution"]), fps=mock_fps
                )
        else:
            if gate_cfg.get("enabled", True):
                self._cam_gate = USBCamera(
                    gate_cfg["device_id"], tuple(gate_cfg["resolution"])
                )
            else:
                self._logger.warning("Camera gate: DISABLED trong config")

            if overview_cfg.get("enabled", True):
                self._cam_overview = USBCamera(
                    overview_cfg["device_id"], tuple(overview_cfg["resolution"])
                )
            else:
                self._logger.warning("Camera overview: DISABLED trong config")

        # Servo (BarrierServo - API ten + goc)
        if cfg["servo"].get("enabled", True):
            self._servo = BarrierServo(
                name=cfg["servo"].get("name", "gate"),
                pin=cfg["servo"]["pin"],
                open_angle=cfg["servo"]["open_angle"],
                close_angle=cfg["servo"]["close_angle"],
                hold_time=cfg["servo"]["hold_time"],
            )
        else:
            self._logger.warning("Servo: DISABLED trong config")

        # LED 7-segment (74HC595 daisy-chain)
        led_cfg = cfg.get("led_7_segment", {})
        if led_cfg.get("enabled", True):
            self._display = HC595Display(
                data_pin=led_cfg.get("data_pin", 5),
                clock_pin=led_cfg.get("clock_pin", 6),
                load_pin=led_cfg.get("load_pin", 13),
                num_digits=led_cfg.get("num_digits", 2),
                common_anode=led_cfg.get("common_anode", True),
                reverse_order=led_cfg.get("reverse_order", False),
            )
        else:
            self._logger.warning("LED 7-segment: DISABLED trong config")

        # Plate recognizer (dung chung cho gate pipeline + web scan)
        rec_cfg = cfg.get("recognition", {})
        plates_dir = os.path.join(BASE_DIR, cfg["storage"]["plates_dir"])
        self._plates_dir = plates_dir
        backend = rec_cfg.get("backend", "tesseract")
        rec_kwargs = {"plates_dir": plates_dir}

        if backend in ("yolov5", "onnx"):
            if "detect_model" in rec_cfg:
                rec_kwargs["detect_model"] = os.path.join(BASE_DIR, rec_cfg["detect_model"])
            if "ocr_model" in rec_cfg:
                rec_kwargs["ocr_model"] = os.path.join(BASE_DIR, rec_cfg["ocr_model"])
        if backend == "yolov5" and "ocr_conf" in rec_cfg:
            rec_kwargs["ocr_conf"] = float(rec_cfg["ocr_conf"])

        self._recognizer = create_recognizer(backend=backend, **rec_kwargs)

        # Sanity check sau init: log loud warning neu recognizer khong load duoc
        rec_ok = getattr(self._recognizer, "is_available", lambda: True)()
        if not rec_ok:
            self._logger.error(
                "RECOGNIZER (%s) KHONG LOAD DUOC! Moi scan se tra ve no_plate.\n"
                "    Kiem tra: (1) ban dung dung 'venv/bin/python main.py' chu khong "
                "phai system python, (2) deps cai dat OK (yolov5, torch hoac onnxruntime), "
                "(3) model file ton tai (data/models/*.pt) - xem log o tren.",
                backend,
            )

        # Plate scanner (trigger-based, dung cho web /api/plate/scan + IR sensor + manual)
        # Luon init neu co camera + recognizer, doc lap voi GatePipeline.
        gate_cfg = cfg.get("gate", {})
        self._default_action = gate_cfg.get("default_action", "IN")
        if self._cam_gate and self._recognizer:
            self._scanner = OnDemandPlateScanner(
                camera=self._cam_gate,
                recognizer=self._recognizer,
                db=self._db,
            )
            self._logger.info("PlateScanner: SAN SANG (trigger-based)")
        else:
            self._scanner = None

        # IR sensor + handler (xe vao tam -> trigger scan -> mo barrier)
        ir_cfg = gate_cfg.get("ir_sensor", {})
        if ir_cfg.get("enabled", False) and self._scanner is not None:
            try:
                self._ir_sensor = IRSensor(
                    pin=int(ir_cfg.get("pin", 17)),
                    invert=bool(ir_cfg.get("invert", False)),
                    bounce_time=float(ir_cfg.get("bounce_time", 0.02)),
                )
                self._ir_handler = IRTriggerHandler(
                    scanner=self._scanner,
                    barrier=self._servo,
                    db=self._db,
                    mode=cfg["parking"]["mode"],
                    action=self._default_action,
                    cooldown=float(ir_cfg.get("cooldown", 3.0)),
                )
                if self._ir_sensor.is_available():
                    self._ir_sensor.when_triggered(self._ir_handler)
                    self._logger.info(
                        "IRSensor wired: pin=%d cooldown=%.1fs mode=%s action=%s",
                        self._ir_sensor.pin, self._ir_handler._cooldown,
                        self._ir_handler._mode, self._ir_handler._action,
                    )
                else:
                    self._logger.warning(
                        "IRSensor pin=%d STUB MODE (gpiozero unavailable). "
                        "Handler co the goi qua /api/ir/trigger de test luong.",
                        self._ir_sensor.pin,
                    )
            except Exception as e:
                self._logger.error("IRSensor init fail: %s", e)
                self._ir_sensor = None
                self._ir_handler = None
        elif ir_cfg.get("enabled", False):
            self._logger.warning(
                "IRSensor enabled trong config nhung scanner=None "
                "(thieu camera hoac recognizer)"
            )

        # Gate pipeline continuous (MOG2 motion detect): chi init neu enabled
        continuous = gate_cfg.get("continuous_detection", True)
        if self._cam_gate and continuous:
            dir_cfg = cfg["direction"]
            direction_detector = MOG2DirectionDetector(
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
            self._logger.info("GatePipeline: SAN SANG (continuous motion detect)")
        elif self._cam_gate and not continuous:
            self._logger.info(
                "GatePipeline: TAT (gate.continuous_detection=false). "
                "Plate scan chi qua trigger (HTTP /api/plate/scan, IR sensor...)"
            )

        # Parking pipeline (can cam_overview)
        if self._cam_overview:
            det_cfg = cfg["detection"]
            parking_detector = EdgeParkingDetector(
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

        # Retention scheduler (auto clear log + plate images cu)
        ret_cfg = cfg.get("retention", {})
        if ret_cfg.get("enabled", False):
            try:
                self._retention = RetentionScheduler(
                    db=self._db,
                    plates_dir=self._plates_dir,
                    keep_days=int(ret_cfg.get("keep_days", 30)),
                    interval_hours=float(ret_cfg.get("interval_hours", 24.0)),
                    stop_event=self._stop_event,
                )
                self._retention.start()
                self._logger.info(
                    "Retention scheduler: SAN SANG (keep %d days, check %.1fh)",
                    self._retention._keep_days, self._retention._interval / 3600,
                )
            except Exception as e:
                self._logger.error("Retention init fail: %s", e)
                self._retention = None
        else:
            self._logger.info("Retention scheduler: DISABLED trong config")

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
                scanner=self._scanner,
                ir_sensor=self._ir_sensor,
                ir_handler=self._ir_handler,
                retention=self._retention,
                plates_dir=self._plates_dir,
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
        if self._retention:
            self._retention.stop()
        if self._ir_sensor:
            self._ir_sensor.cleanup()
        if self._cam_gate:
            self._cam_gate.release()
        if self._cam_overview:
            self._cam_overview.release()
        if self._servo:
            self._servo.cleanup()
        if self._display:
            self._display.cleanup()

    def run(self):
        """Khoi dong he thong, chay pipelines, doi tin hieu tat."""
        self._logger.info("=" * 60)
        self._logger.info(">>> KHOI DONG - PLsm - He thong bai do xe thong minh")
        self._logger.info("=" * 60)

        signal.signal(signal.SIGINT, lambda *_: self._stop_event.set())
        signal.signal(signal.SIGTERM, lambda *_: self._stop_event.set())

        self._init_components()

        free = self._db.get_free_spots_count()
        if self._display:
            self._display.show_number(free)
        self._logger.info("So cho trong ban dau: %d", free)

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
