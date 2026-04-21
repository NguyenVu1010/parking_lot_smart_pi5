"""PLsm modules - subdir-per-module pattern voi base class de mo rong."""

from modules.camera_manager import BaseCamera, USBCamera, MockCamera
from modules.direction_detector import BaseDirectionDetector, MOG2DirectionDetector
from modules.parking_detector import BaseParkingDetector, EdgeParkingDetector
from modules.servo_controller import BaseServoController, PWMServoController, BarrierServo
from modules.led_7_segment import BaseLEDDisplay, HC595Display
from modules.gate_cluster import (
    BaseGateCluster, GateCluster, IRSensor, StatusLED,
    MultiGateController,
)
from modules.plate_recognition import (
    BasePlateRecognizer, ContourPlateDetector,
    TesseractRecognizer, ONNXRecognizer, create_recognizer,
)
from modules.web_ui import create_web_app

__all__ = [
    "BaseCamera", "USBCamera", "MockCamera",
    "BaseDirectionDetector", "MOG2DirectionDetector",
    "BaseParkingDetector", "EdgeParkingDetector",
    "BaseServoController", "PWMServoController", "BarrierServo",
    "BaseLEDDisplay", "HC595Display",
    "BaseGateCluster", "GateCluster", "IRSensor", "StatusLED",
    "MultiGateController",
    "BasePlateRecognizer", "ContourPlateDetector",
    "TesseractRecognizer", "ONNXRecognizer", "create_recognizer",
    "create_web_app",
]
