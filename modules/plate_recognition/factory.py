"""Factory cho plate recognizer backends."""

import logging

from modules.plate_recognition.base import BasePlateRecognizer
from modules.plate_recognition.tesseract_recognizer import TesseractRecognizer
from modules.plate_recognition.onnx_recognizer import ONNXRecognizer
from modules.plate_recognition.yolov5_recognizer import Yolov5Recognizer

logger = logging.getLogger(__name__)


def create_recognizer(backend: str = "tesseract", **kwargs) -> BasePlateRecognizer:
    """Tao recognizer theo backend name.

    Args:
        backend: "tesseract", "onnx", hoac "yolov5"
        **kwargs: truyen vao constructor cua backend

    Returns:
        BasePlateRecognizer instance.

    Raises:
        ValueError: backend khong hop le.
    """
    backends = {
        "tesseract": TesseractRecognizer,
        "onnx": ONNXRecognizer,
        "yolov5": Yolov5Recognizer,
    }

    if backend not in backends:
        raise ValueError(
            f"Unknown backend: {backend}. Choose from: {list(backends.keys())}"
        )

    logger.info("Creating plate recognizer: %s", backend)
    return backends[backend](**kwargs)
