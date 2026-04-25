"""TesseractRecognizer - OCR bien so bang Tesseract."""

import logging
import re

import cv2
import numpy as np

from modules.plate_recognition.base import BasePlateRecognizer
from modules.plate_recognition.contour_detector import ContourPlateDetector

logger = logging.getLogger(__name__)


class TesseractRecognizer(BasePlateRecognizer):
    """Plate recognizer su dung Tesseract OCR.

    Nhe (~50MB RAM), phu hop prototype va moi truong han che.
    """

    CHAR_WHITELIST = "ABCDEFGHKLMNPSTUVXYZ0123456789-."
    TESSERACT_CONFIG_BLOCK = (
        "--oem 3 --psm 6 "
        "-c tessedit_char_whitelist=ABCDEFGHKLMNPSTUVXYZ0123456789-."
    )
    TESSERACT_CONFIG_LINE = (
        "--oem 3 --psm 7 "
        "-c tessedit_char_whitelist=ABCDEFGHKLMNPSTUVXYZ0123456789-."
    )

    def __init__(self, plates_dir: str = "data/plates/") -> None:
        super().__init__(plates_dir)
        import pytesseract as _pytesseract
        self._pytesseract = _pytesseract

        try:
            version = self._pytesseract.get_tesseract_version()
            logger.info("TesseractRecognizer initialized (v%s)", version)
        except self._pytesseract.TesseractNotFoundError:
            logger.error("Tesseract not found. Run: sudo apt install tesseract-ocr tesseract-ocr-vie")
            raise

        self._detector = ContourPlateDetector()

    def _detect_plate(self, frame: np.ndarray) -> np.ndarray | None:
        return self._detector.detect(frame)

    def _preprocess(self, plate_img: np.ndarray) -> list[np.ndarray]:
        """Tien xu ly anh bien so cho Tesseract.

        Tra ve list cac anh da xu ly (nhieu phuong phap) de thu OCR.
        """
        h, w = plate_img.shape[:2]
        if w < 300:
            scale = 300 / w
            plate_img = cv2.resize(plate_img, None, fx=scale, fy=scale,
                                   interpolation=cv2.INTER_CUBIC)

        gray = cv2.cvtColor(plate_img, cv2.COLOR_BGR2GRAY)

        blur_k = cv2.GaussianBlur(gray, (0, 0), 3)
        sharp = cv2.addWeighted(gray, 1.5, blur_k, -0.5, 0)

        blur = cv2.GaussianBlur(sharp, (3, 3), 0)

        results = []
        _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        results.append(otsu)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        _, clahe_otsu = cv2.threshold(clahe.apply(sharp), 0, 255,
                                       cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        results.append(clahe_otsu)
        adaptive = cv2.adaptiveThreshold(
            sharp, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 11, 2
        )
        results.append(adaptive)
        _, otsu_inv = cv2.threshold(blur, 0, 255,
                                     cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        thick = cv2.dilate(otsu_inv, kernel, iterations=1)
        results.append(cv2.bitwise_not(thick))

        return results

    def _read_plate(self, plate_img: np.ndarray) -> tuple[str, float] | None:
        preprocessed_list = self._preprocess(plate_img)

        h, w = plate_img.shape[:2]
        aspect = w / h if h > 0 else 1
        configs = [self.TESSERACT_CONFIG_BLOCK]
        if aspect >= 2.5:
            configs.insert(0, self.TESSERACT_CONFIG_LINE)

        best_text = ""
        best_conf = 0

        for processed in preprocessed_list:
            for cfg in configs:
                raw = self._pytesseract.image_to_string(
                    processed, lang="vie+eng", config=cfg
                ).strip()
                clean = re.sub(r'[^A-Z0-9\-.]', '',
                               raw.replace("\n", "").replace(" ", "").upper())
                if len(clean) > len(best_text):
                    best_text = clean

                ocr_data = self._pytesseract.image_to_data(
                    processed, lang="vie+eng", config=cfg,
                    output_type=self._pytesseract.Output.DICT
                )
                texts = []
                confs = []
                for i, c in enumerate(ocr_data["conf"]):
                    c = int(c)
                    if c > 0:
                        t = ocr_data["text"][i].strip()
                        if t:
                            texts.append(t)
                            confs.append(c)
                data_text = re.sub(r'[^A-Z0-9\-.]', '',
                                   "".join(texts).replace(" ", "").upper())
                data_conf = float(np.mean(confs)) / 100.0 if confs else 0

                if len(data_text) > len(best_text):
                    best_text = data_text
                    best_conf = data_conf
                elif len(data_text) == len(best_text) and data_conf > best_conf:
                    best_text = data_text
                    best_conf = data_conf

        if len(best_text) < 4:
            return None

        confidence = max(best_conf, 0.3)
        return best_text, confidence
