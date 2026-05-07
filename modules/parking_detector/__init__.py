"""Parking detector - phat hien cho trong/da do tu camera toan canh.

Backends:
  - "edge" (default): EdgeParkingDetector - Canny edge density, nhe, KHONG can model
  - "cnn"           : CNNParkingDetector  - MobileNetV3 binary classifier,
                      can data/models/parking_classifier.pt (chay
                      `python3 tools/train_parking_classifier.py` truoc)
"""

from modules.parking_detector.base import BaseParkingDetector
from modules.parking_detector.edge_detector import EdgeParkingDetector

__all__ = ["BaseParkingDetector", "EdgeParkingDetector",
           "CNNParkingDetector", "create_detector"]

# Lazy import CNNParkingDetector vi torch la dependency nang.
# Chi import khi user explicit chon backend="cnn".
try:
    from modules.parking_detector.cnn_detector import CNNParkingDetector
except ImportError:
    CNNParkingDetector = None   # type: ignore


def create_detector(backend: str = "edge",
                    spots_config: list = None,
                    **kwargs) -> BaseParkingDetector:
    """Factory tao detector theo backend.

    Parameters
    ----------
    backend : str
        "edge" hoac "cnn".
    spots_config : list[dict]
        Schema spot polygon (xem EdgeParkingDetector.validate_spots).
    **kwargs
        - edge: threshold (int)
        - cnn:  model_path (str), confidence_threshold (float),
                image_size (int), device (str)
    """
    backend = (backend or "edge").lower()
    if backend == "edge":
        return EdgeParkingDetector(
            spots_config=spots_config or [],
            threshold=int(kwargs.get("threshold", 50)),
        )
    if backend == "cnn":
        if CNNParkingDetector is None:
            raise RuntimeError(
                "CNNParkingDetector khong import duoc - kiem tra cai dat torch. "
                "Tam thoi dung backend='edge'.")
        return CNNParkingDetector(
            spots_config=spots_config or [],
            model_path=kwargs.get(
                "model_path", "data/models/parking_classifier.pt"),
            confidence_threshold=float(kwargs.get("confidence_threshold", 0.5)),
            image_size=int(kwargs.get("image_size", 64)),
            device=kwargs.get("device", "cpu"),
        )
    raise ValueError(f"Unknown detection backend: {backend!r}. "
                     f"Available: 'edge', 'cnn'")
