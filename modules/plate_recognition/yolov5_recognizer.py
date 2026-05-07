"""YOLOv5-based Vietnamese license plate recognizer.

2 stage:
- Detect plate region voi LP_detector_nano_61.pt
- OCR ky tu trong region voi LP_ocr_nano_62.pt + parse 1-dong/2-dong

Backend nay nang (PyTorch + yolov5 package), thiet ke cho Pi 5 voi nano models.
Khoi tao graceful: neu thieu deps hoac model file, log error va set
self._available = False -> recognize() tra None thay vi raise.
"""

from __future__ import annotations

import logging
import threading
import warnings

import numpy as np

from modules.plate_recognition.base import BasePlateRecognizer
from modules.plate_recognition._yolov5_helpers import deskew, parse_plate_from_chars

logger = logging.getLogger(__name__)


class Yolov5Recognizer(BasePlateRecognizer):
    """Backend YOLOv5 (PyTorch) cho Vietnamese license plate.

    Parameters
    ----------
    detect_model : str
        Path den .pt model phat hien vung bien so.
    ocr_model : str
        Path den .pt model phat hien ky tu.
    ocr_conf : float
        Confidence threshold cho OCR (default 0.60).
    deskew_attempts : int
        So luong cap (change_contrast, center_thres) thu khi OCR (default 4 = 2x2).
    plates_dir : str
        Thu muc luu anh bien so da crop.
    """

    def __init__(
        self,
        detect_model: str = "data/models/LP_detector_nano_61.pt",
        ocr_model: str = "data/models/LP_ocr_nano_62.pt",
        ocr_conf: float = 0.60,
        deskew_attempts: int = 4,
        plates_dir: str = "data/plates/",
    ) -> None:
        super().__init__(plates_dir)
        self._lock = threading.Lock()
        self._detect_model_path = detect_model
        self._ocr_model_path = ocr_model
        self._ocr_conf = ocr_conf
        self._deskew_attempts = max(1, min(4, deskew_attempts))
        self._detector = None
        self._ocr = None
        self._available = self._load_models()

    def _load_models(self) -> bool:
        """Load 2 YOLOv5 models. Tra False neu fail (KHONG raise)."""
        try:
            warnings.filterwarnings(
                "ignore", category=FutureWarning,
                message=r".*torch.cuda.amp.autocast.*",
            )
            import torch  # type: ignore
            import yolov5  # type: ignore
        except ImportError as e:
            logger.error(
                "Yolov5Recognizer: thieu package 'yolov5'/'torch'. "
                "Chay 'bash setup.sh' (hoac chi torch+yolov5). Error: %s", e,
            )
            return False

        # PyTorch 2.6+ doi default weights_only=True, lam load .pt YOLOv5 cu
        # fail. Models o data/models/ la trusted (commit thang vao repo) nen
        # OK force weights_only=False. Patch chi trong scope load_models.
        _orig_load = torch.load

        def _trusted_load(*args, **kwargs):
            kwargs.setdefault("weights_only", False)
            return _orig_load(*args, **kwargs)

        torch.load = _trusted_load
        try:
            self._detector = yolov5.load(self._detect_model_path)
            self._ocr = yolov5.load(self._ocr_model_path)
            self._ocr.conf = self._ocr_conf
        except Exception as e:
            logger.error(
                "Yolov5Recognizer: khong load duoc model (%s | %s): %s",
                self._detect_model_path, self._ocr_model_path, e,
            )
            return False
        finally:
            torch.load = _orig_load

        logger.info(
            "Yolov5Recognizer: loaded detect=%s ocr=%s (conf=%.2f)",
            self._detect_model_path, self._ocr_model_path, self._ocr_conf,
        )
        return True

    def is_available(self) -> bool:
        return self._available

    def _detect_plate(self, frame: np.ndarray) -> np.ndarray | None:
        if not self._available or frame is None or frame.size == 0:
            return None
        with self._lock:
            results = self._detector(frame, size=640)
        boxes = results.pandas().xyxy[0].values.tolist()
        if not boxes:
            return None
        # Box: [xmin, ymin, xmax, ymax, confidence, class, name]
        best = max(boxes, key=lambda b: b[4])
        x1, y1, x2, y2 = (int(best[0]), int(best[1]), int(best[2]), int(best[3]))
        h, w = frame.shape[:2]
        x1 = max(0, x1); y1 = max(0, y1)
        x2 = min(w, x2); y2 = min(h, y2)
        if x2 <= x1 or y2 <= y1:
            return None
        return frame[y1:y2, x1:x2].copy()

    def debug_scan(self, frame: np.ndarray) -> dict:
        """Detailed scan trace de debug khi recognize() fail.

        Tra ve dict voi:
        - frame_size: (w, h)
        - detect_boxes: list tat ca bbox detect duoc (ke ca conf thap)
        - detect_count: so bbox
        - best_box: [xmin, ymin, xmax, ymax, conf, class, name] hoac None
        - ocr_attempts: list ket qua ocr cho cac variant deskew
        """
        out = {
            "available": self._available,
            "frame_size": None,
            "detect_boxes": [],
            "detect_count": 0,
            "best_box": None,
            "ocr_attempts": [],
            "final_plate": None,
            "final_confidence": 0.0,
        }
        if not self._available or frame is None or frame.size == 0:
            out["error"] = "frame_invalid_or_unavailable"
            return out

        h, w = frame.shape[:2]
        out["frame_size"] = (w, h)

        # Detect: tam thoi ha threshold de show ALL bbox
        with self._lock:
            try:
                # Save current conf, set low cho debug
                orig_conf = getattr(self._detector, "conf", 0.25)
                self._detector.conf = 0.1
                results = self._detector(frame, size=640)
                self._detector.conf = orig_conf
            except Exception as e:
                out["error"] = f"detect_exception: {e}"
                return out

        boxes = results.pandas().xyxy[0].values.tolist()
        out["detect_boxes"] = [
            {
                "xmin": int(b[0]), "ymin": int(b[1]),
                "xmax": int(b[2]), "ymax": int(b[3]),
                "confidence": float(b[4]),
            }
            for b in boxes
        ]
        out["detect_count"] = len(boxes)

        if not boxes:
            return out

        best = max(boxes, key=lambda b: b[4])
        out["best_box"] = out["detect_boxes"][boxes.index(best)]
        x1, y1, x2, y2 = int(best[0]), int(best[1]), int(best[2]), int(best[3])
        x1 = max(0, x1); y1 = max(0, y1)
        x2 = min(w, x2); y2 = min(h, y2)
        if x2 <= x1 or y2 <= y1:
            return out

        plate_img = frame[y1:y2, x1:x2].copy()

        # OCR thu 4 variants kem trace
        for cc in (0, 1):
            for ct in (0, 1):
                attempt = {"cc": cc, "ct": ct}
                try:
                    img = deskew(plate_img, cc, ct)
                except Exception as e:
                    attempt["deskew_error"] = str(e)
                    out["ocr_attempts"].append(attempt)
                    continue

                with self._lock:
                    try:
                        # Ha threshold OCR de show all chars
                        orig_ocr_conf = self._ocr.conf
                        self._ocr.conf = 0.1
                        ocr_results = self._ocr(img)
                        self._ocr.conf = orig_ocr_conf
                    except Exception as e:
                        attempt["ocr_exception"] = str(e)
                        out["ocr_attempts"].append(attempt)
                        continue

                df = ocr_results.pandas().xyxy[0]
                attempt["chars_detected"] = len(df)
                attempt["avg_conf"] = float(df["confidence"].mean()) if len(df) else 0.0
                plate = parse_plate_from_chars(ocr_results)
                attempt["parsed_plate"] = plate
                out["ocr_attempts"].append(attempt)

                if plate and plate != "unknown" and out["final_plate"] is None:
                    out["final_plate"] = plate
                    out["final_confidence"] = attempt["avg_conf"]
        return out

    def _read_plate(self, plate_img: np.ndarray) -> tuple[str, float] | None:
        if not self._available or plate_img is None or plate_img.size == 0:
            return None

        # Thu nhieu variant deskew (giong demo/lp_image.py)
        # cc, ct in (0,0) (0,1) (1,0) (1,1) - dung som khi tim duoc
        attempts = []
        for cc in (0, 1):
            for ct in (0, 1):
                attempts.append((cc, ct))
        attempts = attempts[: self._deskew_attempts]

        for cc, ct in attempts:
            try:
                img = deskew(plate_img, cc, ct)
            except Exception as e:
                logger.debug("Yolov5Recognizer: deskew fail (cc=%d, ct=%d): %s", cc, ct, e)
                continue

            with self._lock:
                results = self._ocr(img)

            plate = parse_plate_from_chars(results)
            if plate and plate != "unknown":
                df = results.pandas().xyxy[0]
                avg_conf = float(df["confidence"].mean()) if not df.empty else 0.0
                return (plate, avg_conf)
        return None


if __name__ == "__main__":
    import sys
    import cv2

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if len(sys.argv) < 2:
        print("Usage: python -m modules.plate_recognition.yolov5_recognizer <image_path>")
        sys.exit(1)

    rec = Yolov5Recognizer()
    if not rec.is_available():
        print("Recognizer khong available - kiem tra log")
        sys.exit(2)

    img = cv2.imread(sys.argv[1])
    if img is None:
        print(f"Khong doc duoc anh: {sys.argv[1]}")
        sys.exit(3)

    result = rec.recognize(img)
    print("Result:", result)
