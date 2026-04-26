"""Abstract base cho plate recognizer backend."""

import logging
import os
import re
import time
from abc import ABC, abstractmethod

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class BasePlateRecognizer(ABC):
    """Base class cho moi plate recognizer backend.

    Subclass chi can implement:
        - `_detect_plate(frame) -> cropped plate image hoac None`
        - `_read_plate(plate_img) -> (text, confidence) hoac None`

    Method `recognize(frame)` la pipeline chinh: detect -> crop -> OCR -> save.
    """

    def __init__(self, plates_dir: str = "data/plates/") -> None:
        self.plates_dir = plates_dir
        os.makedirs(self.plates_dir, exist_ok=True)

    @abstractmethod
    def _detect_plate(self, frame: np.ndarray) -> np.ndarray | None:
        """Detect va crop vung bien so tu frame. Return None neu khong thay."""

    @abstractmethod
    def _read_plate(self, plate_img: np.ndarray) -> tuple[str, float] | None:
        """Doc ky tu tu anh bien so. Return (text, confidence) hoac None."""

    def read_plate(self, plate_img: np.ndarray) -> tuple[str, float] | None:
        """Public API doc ky tu tu anh bien so.

        Mac dinh delegate sang `_read_plate`. Subclass co the override neu
        can pre/post-processing rieng tai bien public.
        """
        return self._read_plate(plate_img)

    def recognize(self, frame: np.ndarray) -> dict | None:
        """Pipeline: detect -> crop -> OCR -> save.

        Returns:
            Dict {plate_number, confidence, image_path} hoac None.
        """
        plate_img = self._detect_plate(frame)
        if plate_img is None:
            return None

        result = self._read_plate(plate_img)
        if result is None:
            return None

        plate_number, confidence = result

        timestamp = int(time.time())
        safe_name = re.sub(r'[^A-Z0-9]', '', plate_number)
        filename = f"{timestamp}_{safe_name}.jpg"
        image_path = os.path.join(self.plates_dir, filename)
        cv2.imwrite(image_path, plate_img)
        logger.info("Plate: %s (conf: %.2f) saved: %s",
                    plate_number, confidence, image_path)

        return {
            "plate_number": plate_number,
            "confidence": confidence,
            "image_path": image_path,
        }
