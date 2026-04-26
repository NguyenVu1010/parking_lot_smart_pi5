"""Plate recognition - Vietnamese license plate OCR voi nhieu backend."""

from modules.plate_recognition.base import BasePlateRecognizer
from modules.plate_recognition.contour_detector import ContourPlateDetector
from modules.plate_recognition.tesseract_recognizer import TesseractRecognizer
from modules.plate_recognition.onnx_recognizer import ONNXRecognizer
from modules.plate_recognition.yolov5_recognizer import Yolov5Recognizer
from modules.plate_recognition.factory import create_recognizer

__all__ = [
    "BasePlateRecognizer",
    "ContourPlateDetector",
    "TesseractRecognizer",
    "ONNXRecognizer",
    "Yolov5Recognizer",
    "create_recognizer",
]
