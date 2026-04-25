"""Abstract base cho parking spot occupancy detector."""

from abc import ABC, abstractmethod

import numpy as np


class BaseParkingDetector(ABC):
    """Phat hien cho do trong/da do tu frame camera toan canh.

    Moi backend (edge density, YOLO, CNN, ...) chi can implement detect().
    Spots la list dict voi keys: id, label, x1, y1, x2, y2.
    """

    def __init__(self, spots_config: list[dict]) -> None:
        self.spots_config = spots_config

    @abstractmethod
    def detect(self, frame: np.ndarray) -> list[dict]:
        """Phan tich frame, tra ve list dict voi keys id, label, is_occupied."""

    @staticmethod
    def count_free(results: list[dict]) -> int:
        """Dem so cho trong trong ket qua detect()."""
        return sum(1 for r in results if not r["is_occupied"])
