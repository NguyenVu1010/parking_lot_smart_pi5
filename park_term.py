"""ParkTerm - He thong bai do xe thong minh (2-gate, IR-driven).

Kien truc:
    - 2 cong vat ly doc lap (gate_in + gate_out), moi cong = 1 GateCluster
      (servo + IR + 2 LED) + 1 camera + 1 OnDemandPlateScanner + 1 IRTriggerHandler.
    - IR sensor activate -> handler scan plate -> mode check -> cluster.open()
      (event-driven qua gpiozero callback, KHONG can polling thread).
    - ParkingThread (overview cam) + WebThread + RetentionThread chay song song.

Thread chinh:
    - ParkingThread: doc overview cam moi N giay -> cap nhat spots + LED
    - WebThread: Flask dashboard 0.0.0.0:5000
    - RetentionThread (daemon): xoa log + anh cu
    - gpiozero callback threads: 2 IR sensor -> 2 handler (no explicit pipeline)
"""

import json
import logging
import os
import signal
import sys
import threading
import time
import cv2
import warnings

# Suppress gpiozero PinFactoryFallback noise khi chay tren may dev (khong phai Pi).
# Hardware modules deu da co stub mode khi pin factory fail -> warnings safe.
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
from modules.gate_cluster import GateCluster, MultiGateController
from modules.led_7_segment import HC595Display
from modules.lcd_display import I2CLCD
from modules.parking_detector import (
    BaseParkingDetector, EdgeParkingDetector, create_detector,
)
from modules.plate_recognition import create_recognizer
from modules.plate_scanner import IRTriggerHandler, OnDemandPlateScanner
from modules.plate_scanner.vision_trigger import VisionTriggerHandler
from modules.power_watchdog import PowerWatchdog
from modules.web_ui import create_web_app

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class ParkingPipeline:
    """Pipeline: Camera toan canh - phat hien cho trong, cap nhat LED + LCD."""

    def __init__(self, camera, detector, db, display, check_interval,
                 stop_event, lcd=None):
        self._camera = camera
        self._detector = detector
        self._db = db
        self._display = display
        self._lcd = lcd
        self._interval = check_interval
        self._stop_event = stop_event
        self._logger = logging.getLogger("PLsm.Parking")

    def run(self):
        """Vong lap chinh: doc frame -> detect spots -> CSV -> LED.

        Optimization: frame-diff skip - reuse last results if scene static.
        """
        last_free = -1
        prev_gray = None
        last_results = None
        motion_threshold = 3.0
        self._logger.info("Parking pipeline bat dau (motion-skip enabled)")

        while not self._stop_event.is_set():
            frame = self._camera.read()
            if frame is None:
                time.sleep(0.5)
                continue

            # === Motion-skip: chi chay CNN khi scene thay doi ===
            try:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                small = cv2.resize(gray, (160, 120), interpolation=cv2.INTER_AREA)
                motion_score = 0.0
                if prev_gray is not None:
                    diff = cv2.absdiff(small, prev_gray)
                    motion_score = float(diff.mean())
                prev_gray = small
            except Exception:
                motion_score = 999.0  # force run on error

            if motion_score < motion_threshold and last_results is not None:
                # Scene tinh -> reuse last_results, KHONG run CNN
                results = last_results
            else:
                results = self._detector.detect(frame)
                last_results = results

            for spot in results:
                self._db.update_spot(spot["id"], spot["is_occupied"])

            total = len(results)
            free_count = BaseParkingDetector.count_free(results)
            occupied = total - free_count
            if free_count != last_free:
                self._logger.info("Cam overview: %d xe / %d cho trong (tong %d)",
                                  occupied, free_count, total)
                # LED 7-seg: hien SO XE dang do (occupied)
                if self._display:
                    self._display.show_number(occupied)
                # LCD line 2: chi update khi count doi -> tranh I2C noise + giam tai
                if self._lcd is not None:
                    try:
                        txt = f"Xe:{occupied:>2} Cho:{free_count:>2}"
                        self._lcd.show_line(1, txt)
                    except Exception as e:
                        self._logger.debug("LCD update fail: %s", e)
                last_free = free_count

            time.sleep(self._interval)

        self._logger.info("Parking pipeline ket thuc")


class ParkTerm:
    """Orchestrator chinh - khoi tao components, chay pipelines, cleanup.

    Components:
        - DatabaseManager + RetentionScheduler
        - 2-3 cameras: gate_in / gate_out / overview (moi cai bat/tat doc lap)
        - MultiGateController voi 2 cum: gate_in + gate_out
          (moi cum = servo + IR + LED do/xanh)
        - 1 recognizer (shared)
        - 2 OnDemandPlateScanner (moi cai gan voi 1 camera cong)
        - 2 IRTriggerHandler (action="IN"/"OUT", goi cluster.open() khi allowed)
        - HC595Display (LED 7-doan tren chuoi 74HC595, hien so cho trong)
        - ParkingPipeline (overview cam) + Flask web app
    """

    def __init__(self):
        self._config = self._load_yaml("config/config.yaml")
        self._parking_map = self._load_json("config/parking_map.json")
        self._setup_logging()
        self._logger = logging.getLogger("PLsm")
        self._stop_event = threading.Event()

        self._db = None
        self._cameras: dict = {}        # {"gate_in", "gate_out", "overview"} -> BaseCamera
        self._gates: MultiGateController = None
        self._scanners: dict = {}       # {"gate_in", "gate_out"} -> OnDemandPlateScanner
        self._ir_handlers: dict = {}
        self._vision_triggers: dict = {}
        self._power_watchdog = None    # {"gate_in", "gate_out"} -> IRTriggerHandler
        self._display = None
        self._recognizer = None
        self._parking_detector = None   # EdgeParkingDetector - giu ref de update qua web
        self._parking_pipeline = None
        self._lcd = None
        self._lcd_text_path = os.path.join(BASE_DIR, "data", "lcd_text.txt")
        self._web_app = None
        self._retention = None
        self._plates_dir = None
        self._web_host = "0.0.0.0"
        self._web_port = 5000

        # Runtime overrides (data/runtime_overrides.json) - dung de persist
        # cac thay doi tu web (vd threshold) ma khong dung config.yaml.
        self._overrides_path = os.path.join(
            BASE_DIR, "data", "runtime_overrides.json")
        self._apply_overrides()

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

    def _apply_overrides(self):
        """Doc data/runtime_overrides.json (neu co) va apply vao self._config.

        Giup persist cac thay doi tu web ma khong sua config.yaml (giu comment).
        Format: `{"detection": {"spot_occupied_threshold": 65}}` - merge nong vao
        section cua config.
        """
        try:
            if not os.path.exists(self._overrides_path):
                return
            with open(self._overrides_path, "r", encoding="utf-8") as f:
                overrides = json.load(f)
        except Exception as e:
            logging.warning("Loi doc runtime_overrides.json: %s", e)
            return

        for section, vals in (overrides or {}).items():
            if not isinstance(vals, dict):
                continue
            self._config.setdefault(section, {}).update(vals)
            logging.info("Override applied: %s = %s", section, vals)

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
    # Khoi tao components
    # ------------------------------------------------------------------

    def _init_cameras(self):
        cfg = self._config
        debug_cfg = cfg.get("debug", {})
        use_mock = debug_cfg.get("enabled", False)
        cam_cfg = cfg.get("cameras", {})

        if use_mock:
            test_dir = os.path.join(
                BASE_DIR, debug_cfg.get("test_images", "data/test_images/"))
            mock_fps = debug_cfg.get("fps", 2)
            self._logger.info("DEBUG MODE: dung test images tu %s", test_dir)

        for name in ("gate_in", "gate_out", "overview"):
            sub = cam_cfg.get(name, {})
            if not sub.get("enabled", False):
                self._logger.warning("Camera %s: DISABLED trong config", name)
                continue
            res = tuple(sub.get("resolution", [1280, 720]))
            try:
                if use_mock:
                    self._cameras[name] = MockCamera(test_dir, res, fps=mock_fps)
                else:
                    # device_id co the la int (vd 0) hoac str path
                    # (vd "/dev/cam_gate_in" tu udev rule). USBCamera handle ca 2.
                    self._cameras[name] = USBCamera(sub["device_id"], res, fps=int(sub.get("fps", 30)))
                time.sleep(0.3)  # stagger init -> giam inrush spike
                self._logger.info(
                    "Camera %s: SAN SANG (device=%s, res=%dx%d)",
                    name, sub.get("device_id", "mock"), res[0], res[1])
            except Exception as e:
                self._logger.error("Camera %s init fail: %s", name, e)

    def _init_recognizer(self):
        cfg = self._config
        rec_cfg = cfg.get("recognition", {})
        plates_dir = os.path.join(BASE_DIR, cfg["storage"]["plates_dir"])
        self._plates_dir = plates_dir
        backend = rec_cfg.get("backend", "yolov5")
        rec_kwargs = {"plates_dir": plates_dir}

        if backend in ("yolov5", "onnx"):
            if "detect_model" in rec_cfg:
                rec_kwargs["detect_model"] = os.path.join(
                    BASE_DIR, rec_cfg["detect_model"])
            if "ocr_model" in rec_cfg:
                rec_kwargs["ocr_model"] = os.path.join(
                    BASE_DIR, rec_cfg["ocr_model"])
        if backend == "yolov5" and "ocr_conf" in rec_cfg:
            rec_kwargs["ocr_conf"] = float(rec_cfg["ocr_conf"])

        time.sleep(0.5)  # stagger before heavy YOLOv5 load
        self._recognizer = create_recognizer(backend=backend, **rec_kwargs)

        # Sanity check: log loud warning neu recognizer khong load duoc
        rec_ok = getattr(self._recognizer, "is_available", lambda: True)()
        if not rec_ok:
            self._logger.error(
                "RECOGNIZER (%s) KHONG LOAD DUOC! Moi scan se tra ve no_plate.\n"
                "    Kiem tra: (1) ban dung dung 'venv/bin/python main.py' chu khong "
                "phai system python, (2) deps cai dat OK (yolov5, torch hoac onnxruntime), "
                "(3) model file ton tai (data/models/*.pt) - xem log o tren.",
                backend,
            )

    def _make_notify_cb(self, gate_name):
        """Wrapper: chuyen IRTriggerHandler.summary -> set_last_scan + add_recent_plate."""
        from modules.web_ui import set_last_scan, add_recent_plate
        def _cb(summary):
            try:
                set_last_scan(gate_name, summary)
                if summary.get("plate") and summary.get("plate") not in ("no_plate", "unknown"):
                    add_recent_plate(
                        plate_number=summary.get("plate", ""),
                        confidence=summary.get("confidence", 0.0),
                        image_path="",
                        gate=gate_name,
                    )
            except Exception:
                pass
        return _cb

    def _init_gates(self):
        """Khoi tao MultiGateController voi N cum cong (gate_in, gate_out, ...).

        Moi cum = GateCluster(servo + IR + 2 LED). Sau khi init, gan
        IRTriggerHandler vao on_obstacle callback -> IR active = scan + open.
        """
        cfg = self._config
        gates_cfg = cfg.get("gates", {})
        mode = cfg["parking"]["mode"]

        self._gates = MultiGateController()

        for gate_name, gcfg in gates_cfg.items():
            if not gcfg.get("enabled", True):
                self._logger.warning("Gate %s: DISABLED trong config", gate_name)
                continue
            try:
                cluster = GateCluster(
                    name=gate_name,
                    servo_pin=int(gcfg["servo_pin"]),
                    ir_pin=int(gcfg["ir_pin"]) if gcfg.get("ir_pin") else None,
                    red_led_pin=int(gcfg["red_led_pin"]) if gcfg.get("red_led_pin") else None,
                    green_led_pin=int(gcfg["green_led_pin"]) if gcfg.get("green_led_pin") else None,
                    open_angle=int(gcfg.get("open_angle", 90)),
                    close_angle=int(gcfg.get("close_angle", 0)),
                    hold_time=int(gcfg.get("hold_time", 5)),
                    ir_invert=bool(gcfg.get("ir_invert", False)),
                    ir_bounce_time=float(gcfg.get("ir_bounce_time", 0.02)),
                    safety_hold_on_obstacle=bool(
                        gcfg.get("safety_hold_on_obstacle", True)),
                )
                self._gates.add(cluster)
            except Exception as e:
                self._logger.error("Gate %s init fail: %s", gate_name, e)
                continue

            # Wire scanner + IR handler cho cong nay
            cam = self._cameras.get(gate_name)
            if cam is None:
                self._logger.warning(
                    "Gate %s: KHONG co camera tuong ung -> scan disabled",
                    gate_name)
                continue
            if self._recognizer is None:
                self._logger.warning(
                    "Gate %s: recognizer=None -> scan disabled", gate_name)
                continue

            scanner = OnDemandPlateScanner(
                camera=cam, recognizer=self._recognizer, db=self._db,
            )
            self._scanners[gate_name] = scanner

            # action: gate_in -> "IN", gate_out -> "OUT", default IN
            action = "OUT" if gate_name == "gate_out" else "IN"
            handler = IRTriggerHandler(
                notify_callback=self._make_notify_cb(gate_name),
                scanner=scanner,
                barrier=cluster,            # GateCluster.open() duck-typed
                db=self._db,
                mode=mode,
                action=action,
                cooldown=float(gcfg.get("cooldown", 3.0)),
            )
            self._ir_handlers[gate_name] = handler

            # Vision trigger (cam-based, replace IR if disabled)
            vt_cfg = cfg.get("vision_trigger", {}) or {}
            cam_for_gate = self._cameras.get(gate_name)
            if vt_cfg.get("enabled", False) and cam_for_gate is not None and self._recognizer is not None:
                vt = VisionTriggerHandler(
                    name=gate_name,
                    camera=cam_for_gate,
                    recognizer=self._recognizer,
                    ir_handler=handler,
                    sustain_s=float(vt_cfg.get("sustain_s", 0.5)),
                    sample_fps=float(vt_cfg.get("sample_fps", 3.0)),
                    cooldown_s=float(vt_cfg.get("cooldown_s", 3.0)),
                    stop_event=self._stop_event,
                )
                self._vision_triggers[gate_name] = vt
                try:
                    time.sleep(0.5)  # stagger between vision triggers
                    vt.start()
                    self._logger.info("VisionTrigger[%s] started", gate_name)
                except Exception as e:
                    self._logger.error("VisionTrigger[%s] start fail: %s", gate_name, e)

            # Goi handler khi IR sensor cua cum nay trigger.
            # GateCluster._on_ir_triggered() fan out tat ca callback -> handler()
            cluster.on_obstacle(handler)

            self._logger.info(
                "Gate %s wired: action=%s mode=%s cooldown=%.1fs "
                "(servo=%d ir=%d red=%d green=%d)",
                gate_name, action, mode, handler._cooldown,
                gcfg["servo_pin"], gcfg["ir_pin"],
                gcfg["red_led_pin"], gcfg["green_led_pin"],
            )

    def _init_components(self):
        cfg = self._config

        # Database
        self._db = DatabaseManager()
        self._db.init_db()
        self._db.init_spots(self._parking_map["spots"])

        # Cameras (gate_in, gate_out, overview)
        self._init_cameras()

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

        # Plate recognizer (shared cho ca 2 scanner)
        self._init_recognizer()

        # 2 cum cong + scanner + IR handler
        self._init_gates()

        # Parking pipeline (overview cam) - giu ref detector cho live reload qua web
        det_cfg = cfg["detection"]
        backend = det_cfg.get("backend", "edge")
        det_kwargs = {
            "spots_config": self._parking_map["spots"],
        }
        if backend == "edge":
            det_kwargs["threshold"] = det_cfg["spot_occupied_threshold"]
        elif backend == "cnn":
            det_kwargs["model_path"] = os.path.join(
                BASE_DIR,
                det_cfg.get("cnn_model", "data/models/parking_classifier.pt"))
            det_kwargs["confidence_threshold"] = float(
                det_cfg.get("cnn_confidence", 0.5))
            det_kwargs["image_size"] = int(det_cfg.get("cnn_image_size", 64))
        try:
            self._parking_detector = create_detector(backend, **det_kwargs)
            self._logger.info("Parking detector: %s backend SAN SANG", backend)
        except Exception as e:
            self._logger.error(
                "Parking detector backend=%s init fail: %s. Fallback edge.",
                backend, e)
            self._parking_detector = EdgeParkingDetector(
                spots_config=self._parking_map["spots"],
                threshold=det_cfg.get("spot_occupied_threshold", 50),
            )
        # LCD I2C (optional): hien thi 2 dong text
        lcd_cfg = cfg.get("lcd", {}) or {}
        if lcd_cfg.get("enabled", False):
            try:
                addr = lcd_cfg.get("address", 0x27)
                if isinstance(addr, str):
                    addr = int(addr, 0)
                self._lcd = I2CLCD(
                    address=addr,
                    bus=int(lcd_cfg.get("bus", 1)),
                    cols=int(lcd_cfg.get("cols", 16)),
                    rows=int(lcd_cfg.get("rows", 2)),
                )
                if self._lcd.is_available():
                    self._lcd.clear()
                    # Load saved line1 text or use default
                    line1 = lcd_cfg.get("default_line1", "PLsm")
                    try:
                        if os.path.exists(self._lcd_text_path):
                            line1 = open(self._lcd_text_path).read().strip() or line1
                    except Exception:
                        pass
                    self._lcd.show_line(0, line1[:int(lcd_cfg.get("cols", 16))])
                    self._logger.info("LCD: SAN SANG (addr=0x%02X)", addr)
                else:
                    self._logger.warning("LCD: khoi tao nhung not available")
                    self._lcd = None
            except Exception as e:
                self._logger.error("LCD init fail: %s", e)
                self._lcd = None
        else:
            self._logger.info("LCD: DISABLED trong config")

        cam_overview = self._cameras.get("overview")
        if cam_overview:
            self._parking_pipeline = ParkingPipeline(
                camera=cam_overview,
                detector=self._parking_detector,
                db=self._db,
                display=self._display,
                check_interval=det_cfg["check_interval"],
                stop_event=self._stop_event,
                lcd=self._lcd,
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
                lcd=self._lcd,
                lcd_text_path=self._lcd_text_path,
                db=self._db,
                cameras=self._cameras,
                gates=self._gates,
                config=cfg,
                recognizer=self._recognizer,
                scanners=self._scanners,
                ir_handlers=self._ir_handlers,
                retention=self._retention,
                plates_dir=self._plates_dir,
                parking_detector=self._parking_detector,
                parking_map_path=os.path.join(BASE_DIR, "config", "parking_map.json"),
                overrides_path=self._overrides_path,
            )
            self._web_host = web_cfg.get("host", "0.0.0.0")
            self._web_port = web_cfg.get("port", 5000)
        else:
            self._logger.warning("Web dashboard: DISABLED trong config")

        # Power watchdog: tu pause vision_triggers khi Pi sut ap
        try:
            self._power_watchdog = PowerWatchdog(
                vision_triggers=self._vision_triggers,
                stop_event=self._stop_event,
            )
            self._power_watchdog.start()
            self._logger.info("PowerWatchdog: SAN SANG")
        except Exception as e:
            self._logger.error("PowerWatchdog init fail: %s", e)

        self._logger.info(
            "Tat ca module san sang. Mode: %s, gates: %s, cameras: %s",
            cfg["parking"]["mode"],
            self._gates.names() if self._gates else [],
            list(self._cameras.keys()),
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _cleanup(self):
        self._logger.info("Dang don dep...")
        if self._retention:
            self._retention.stop()
        for name, cam in list(self._cameras.items()):
            try:
                cam.release()
            except Exception as e:
                self._logger.debug("camera %s release: %s", name, e)
        if self._gates:
            try:
                self._gates.cleanup()
            except Exception as e:
                self._logger.debug("gates cleanup: %s", e)
        if self._display:
            try:
                self._display.cleanup()
            except Exception as e:
                self._logger.debug("display cleanup: %s", e)

    def run(self):
        """Khoi dong he thong, chay services, doi tin hieu tat."""
        self._logger.info("=" * 60)
        self._logger.info(">>> KHOI DONG - PLsm - 2-gate IR-driven")
        self._logger.info("=" * 60)

        signal.signal(signal.SIGINT, lambda *_: self._stop_event.set())
        signal.signal(signal.SIGTERM, lambda *_: self._stop_event.set())

        self._init_components()

        free = self._db.get_free_spots_count()
        if self._display:
            self._display.show_number(free)
        self._logger.info("So cho trong ban dau: %d", free)

        threads = []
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

        for t in threads:
            t.start()

        self._logger.info(
            "%d service dang chay. Gate (%d cum) hoat dong event-driven qua "
            "IR sensor - khong can polling thread.",
            len(threads), len(self._gates) if self._gates else 0,
        )

        try:
            while not self._stop_event.is_set():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        # Stop vision triggers
        for vt in self._vision_triggers.values():
            try:
                vt.stop()
            except Exception:
                pass
        self._stop_event.set()

        self._cleanup()
        for t in threads:
            t.join(timeout=5)
        self._logger.info(">>> TAT MAY - He thong da dung.")
