"""ONNXRecognizer - OCR bien so bang ONNX models (YOLOv8n + CRNN)."""

import logging
import os

import cv2
import numpy as np

from modules.plate_recognition.base import BasePlateRecognizer
from modules.plate_recognition.contour_detector import ContourPlateDetector

logger = logging.getLogger(__name__)


class ONNXRecognizer(BasePlateRecognizer):
    """Plate recognizer su dung ONNX models.

    Can 2 file model trong thu muc models/:
    - plate_detect.onnx: YOLOv8n detect vung bien so
    - plate_ocr.onnx: CRNN doc ky tu bien so

    Chinh xac cao (>90%), toc do nhanh (~200ms tren Pi 5).
    """

    def __init__(self, plates_dir: str = "data/plates/",
                 detect_model: str = "models/plate_detect.onnx",
                 ocr_model: str = "models/plate_ocr.onnx") -> None:
        super().__init__(plates_dir)

        self._detect_session = None
        self._ocr_session = None
        self._fallback_detector = ContourPlateDetector()

        try:
            import onnxruntime as ort
            self._ort = ort

            if os.path.exists(detect_model):
                self._detect_session = ort.InferenceSession(detect_model)
                logger.info("ONNX detect model loaded: %s", detect_model)
            else:
                logger.warning("Detect model not found: %s, using contour fallback", detect_model)

            if os.path.exists(ocr_model):
                self._ocr_session = ort.InferenceSession(ocr_model)
                logger.info("ONNX OCR model loaded: %s", ocr_model)
            else:
                logger.warning("OCR model not found: %s", ocr_model)

        except ImportError:
            logger.error("onnxruntime not installed. Run: pip install onnxruntime")
            raise

        logger.info("ONNXRecognizer initialized")

    def _detect_plate(self, frame: np.ndarray) -> np.ndarray | None:
        if self._detect_session is None:
            return self._fallback_detector.detect(frame)

        input_name = self._detect_session.get_inputs()[0].name
        input_shape = self._detect_session.get_inputs()[0].shape  # [1,3,640,640]
        h, w = input_shape[2], input_shape[3]

        img = cv2.resize(frame, (w, h))
        img = img.astype(np.float32) / 255.0
        img = np.transpose(img, (2, 0, 1))
        img = np.expand_dims(img, axis=0)

        outputs = self._detect_session.run(None, {input_name: img})

        detections = outputs[0]
        if len(detections.shape) == 3:
            detections = detections[0]

        orig_h, orig_w = frame.shape[:2]
        best_box = None
        best_conf = 0

        for det in detections:
            conf = float(det[4])
            if conf > best_conf and conf > 0.5:
                best_conf = conf
                best_box = det[:4]

        if best_box is None:
            return None

        x1 = int(best_box[0] * orig_w / w)
        y1 = int(best_box[1] * orig_h / h)
        x2 = int(best_box[2] * orig_w / w)
        y2 = int(best_box[3] * orig_h / h)

        x1 = max(0, x1)
        y1 = max(0, y1)
        x2 = min(orig_w, x2)
        y2 = min(orig_h, y2)

        if x2 - x1 < 10 or y2 - y1 < 10:
            return None

        return frame[y1:y2, x1:x2]

    def _read_plate(self, plate_img: np.ndarray) -> tuple[str, float] | None:
        if self._ocr_session is None:
            logger.warning("OCR model not loaded, cannot read plate")
            return None

        input_name = self._ocr_session.get_inputs()[0].name
        input_shape = self._ocr_session.get_inputs()[0].shape

        gray = cv2.cvtColor(plate_img, cv2.COLOR_BGR2GRAY)
        h, w = input_shape[2], input_shape[3]
        resized = cv2.resize(gray, (w, h))
        img = resized.astype(np.float32) / 255.0
        img = np.expand_dims(img, axis=0)
        img = np.expand_dims(img, axis=0)

        outputs = self._ocr_session.run(None, {input_name: img})

        chars = "0123456789ABCDEFGHKLMNPSTUVXYZ-."
        preds = outputs[0]
        if len(preds.shape) == 3:
            preds = preds[0]

        text = ""
        confidence_sum = 0
        count = 0
        prev_idx = -1

        for step in preds:
            idx = int(np.argmax(step))
            conf = float(step[idx])
            if idx != 0 and idx != prev_idx and idx <= len(chars):
                text += chars[idx - 1]
                confidence_sum += conf
                count += 1
            prev_idx = idx

        if not text or len(text) < 4:
            return None

        confidence = confidence_sum / count if count > 0 else 0.0
        return text.upper(), confidence
