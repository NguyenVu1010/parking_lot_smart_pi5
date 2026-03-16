"""Vietnamese license plate recognition - modular design.

Supports swappable backends:
- TesseractRecognizer: dung Tesseract OCR (mac dinh, nhe)
- ONNXRecognizer: dung YOLOv8n detect + CRNN OCR (chinh xac cao)

Dung create_recognizer() de tao recognizer tu config.
"""

import logging
import os
import re
import time
from abc import ABC, abstractmethod

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class BasePlateRecognizer(ABC):
    """Base class cho tat ca plate recognizer backends.

    Moi backend moi chi can implement:
    - _detect_plate(frame) -> cropped plate image hoac None
    - _read_plate(plate_img) -> (text, confidence) hoac None
    """

    def __init__(self, plates_dir: str = "data/plates/") -> None:
        self.plates_dir = plates_dir
        os.makedirs(self.plates_dir, exist_ok=True)

    @abstractmethod
    def _detect_plate(self, frame: np.ndarray) -> np.ndarray | None:
        """Detect va crop vung bien so tu frame. Return None neu khong thay."""

    @abstractmethod
    def _read_plate(self, plate_img: np.ndarray) -> tuple[str, float] | None:
        """Doc ky tu tu anh bien so da crop. Return (text, confidence) hoac None."""

    def recognize(self, frame: np.ndarray) -> dict | None:
        """Pipeline chinh: detect -> crop -> OCR -> save.

        Args:
            frame: BGR image (numpy array) tu camera.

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

        # Luu anh bien so
        timestamp = int(time.time())
        safe_name = re.sub(r'[^A-Z0-9]', '', plate_number)
        filename = f"{timestamp}_{safe_name}.jpg"
        image_path = os.path.join(self.plates_dir, filename)
        cv2.imwrite(image_path, plate_img)
        logger.info("Plate: %s (conf: %.2f) saved: %s", plate_number, confidence, image_path)

        return {
            "plate_number": plate_number,
            "confidence": confidence,
            "image_path": image_path,
        }


class ContourPlateDetector:
    """Detect vung bien so bang OpenCV contour analysis.

    Dung chung cho ca Tesseract va ONNX backend.
    """

    def detect(self, frame: np.ndarray) -> np.ndarray | None:
        """Tim va crop vung bien so tu frame."""
        result = self.detect_with_bbox(frame)
        return result[0] if result else None

    def detect_with_bbox(self, frame: np.ndarray) -> tuple[np.ndarray, tuple[int, int, int, int]] | None:
        """Tim bien so, tra ve (cropped_img, (x, y, w, h)) hoac None."""
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        filtered = cv2.bilateralFilter(gray, d=11, sigmaColor=17, sigmaSpace=17)
        edges = cv2.Canny(filtered, 30, 200)

        contours, _ = cv2.findContours(edges, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)

        frame_area = frame.shape[0] * frame.shape[1]
        min_area = frame_area * 0.002
        max_area = frame_area * 0.08

        # Pass 1: tim contour 4 canh (bien so chuan)
        for contour in contours:
            area = cv2.contourArea(contour)
            if area < min_area or area > max_area:
                continue
            perimeter = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.018 * perimeter, True)
            if len(approx) == 4:
                x, y, w, h = cv2.boundingRect(approx)
                if h == 0 or w < 60 or h < 20:
                    continue
                aspect_ratio = w / h
                if 1.5 <= aspect_ratio <= 5.5:
                    plate_img = frame[y:y + h, x:x + w]
                    logger.debug("Contour detect (4-vertex): ratio=%.2f, area=%d", aspect_ratio, area)
                    return plate_img, (x, y, w, h)

        # Pass 2: dung boundingRect truc tiep (bien giay, viet tay, contour khong hoan hao)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            bbox_area = w * h
            if bbox_area < min_area or bbox_area > max_area:
                continue
            if h == 0 or w < 60 or h < 20:
                continue
            aspect_ratio = w / h
            if 2.0 <= aspect_ratio <= 6.0:
                plate_img = frame[y:y + h, x:x + w]
                logger.debug("BBox detect: ratio=%.2f, area=%d, size=%dx%d", aspect_ratio, bbox_area, w, h)
                return plate_img, (x, y, w, h)

        return None


class TesseractRecognizer(BasePlateRecognizer):
    """Plate recognizer su dung Tesseract OCR.

    Nhe (~50MB RAM), phu hop prototype va moi truong han che.
    """

    CHAR_WHITELIST = "ABCDEFGHKLMNPSTUVXYZ0123456789-."
    # PSM 6: block of text (ho tro bien 2 dong)
    # PSM 7: single line (bien 1 dong)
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
        Toi uu cho ca bien that va bien giay viet tay.
        """
        h, w = plate_img.shape[:2]
        if w < 300:
            scale = 300 / w
            plate_img = cv2.resize(plate_img, None, fx=scale, fy=scale,
                                   interpolation=cv2.INTER_CUBIC)

        gray = cv2.cvtColor(plate_img, cv2.COLOR_BGR2GRAY)

        # Unsharp mask (cai thien anh mo/blur)
        blur_k = cv2.GaussianBlur(gray, (0, 0), 3)
        sharp = cv2.addWeighted(gray, 1.5, blur_k, -0.5, 0)

        blur = cv2.GaussianBlur(sharp, (3, 3), 0)

        results = []
        # 1. Otsu tren anh da sharpen
        _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        results.append(otsu)
        # 2. CLAHE + Otsu
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        _, clahe_otsu = cv2.threshold(clahe.apply(sharp), 0, 255,
                                       cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        results.append(clahe_otsu)
        # 3. Adaptive threshold
        adaptive = cv2.adaptiveThreshold(
            sharp, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 11, 2
        )
        results.append(adaptive)
        # 4. Otsu inverted (chu sang tren nen toi hoac but xanh)
        _, otsu_inv = cv2.threshold(blur, 0, 255,
                                     cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        # Lam day net chu
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
        thick = cv2.dilate(otsu_inv, kernel, iterations=1)
        results.append(cv2.bitwise_not(thick))

        return results

    def _read_plate(self, plate_img: np.ndarray) -> tuple[str, float] | None:
        preprocessed_list = self._preprocess(plate_img)

        # Xac dinh bien 1 dong hay 2 dong dua tren aspect ratio
        h, w = plate_img.shape[:2]
        aspect = w / h if h > 0 else 1
        # Bien 2 dong: ratio < 2.5, bien 1 dong: ratio >= 2.5
        configs = [self.TESSERACT_CONFIG_BLOCK]
        if aspect >= 2.5:
            configs.insert(0, self.TESSERACT_CONFIG_LINE)

        best_text = ""
        best_conf = 0

        for processed in preprocessed_list:
            for cfg in configs:
                # image_to_string
                raw = self._pytesseract.image_to_string(
                    processed, lang="vie+eng", config=cfg
                ).strip()
                clean = re.sub(r'[^A-Z0-9\-.]', '',
                               raw.replace("\n", "").replace(" ", "").upper())
                if len(clean) > len(best_text):
                    best_text = clean

                # image_to_data (co confidence)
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
            # Fallback ve contour detection
            return self._fallback_detector.detect(frame)

        # YOLOv8n ONNX inference
        input_name = self._detect_session.get_inputs()[0].name
        input_shape = self._detect_session.get_inputs()[0].shape  # [1,3,640,640]
        h, w = input_shape[2], input_shape[3]

        # Preprocess
        img = cv2.resize(frame, (w, h))
        img = img.astype(np.float32) / 255.0
        img = np.transpose(img, (2, 0, 1))  # HWC -> CHW
        img = np.expand_dims(img, axis=0)    # add batch

        outputs = self._detect_session.run(None, {input_name: img})

        # Parse YOLOv8 output: [1, N, 6] -> x1,y1,x2,y2,conf,class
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

        # Scale box ve frame goc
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

        # CRNN ONNX inference
        input_name = self._ocr_session.get_inputs()[0].name
        input_shape = self._ocr_session.get_inputs()[0].shape

        gray = cv2.cvtColor(plate_img, cv2.COLOR_BGR2GRAY)
        h, w = input_shape[2], input_shape[3]
        resized = cv2.resize(gray, (w, h))
        img = resized.astype(np.float32) / 255.0
        img = np.expand_dims(img, axis=0)  # add channel
        img = np.expand_dims(img, axis=0)  # add batch

        outputs = self._ocr_session.run(None, {input_name: img})

        # Decode output (CTC greedy decode)
        chars = "0123456789ABCDEFGHKLMNPSTUVXYZ-."
        preds = outputs[0]  # [1, seq_len, num_chars]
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


def create_recognizer(backend: str = "tesseract", **kwargs) -> BasePlateRecognizer:
    """Factory: tao recognizer theo backend name.

    Args:
        backend: "tesseract" hoac "onnx"
        **kwargs: truyen vao constructor cua backend

    Returns:
        BasePlateRecognizer instance
    """
    backends = {
        "tesseract": TesseractRecognizer,
        "onnx": ONNXRecognizer,
    }

    if backend not in backends:
        raise ValueError(f"Unknown backend: {backend}. Choose from: {list(backends.keys())}")

    logger.info("Creating plate recognizer: %s", backend)
    return backends[backend](**kwargs)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    recognizer = create_recognizer("tesseract")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        logger.error("Cannot open camera device 0")
        raise SystemExit(1)

    ret, frame = cap.read()
    cap.release()

    if not ret:
        logger.error("Failed to capture frame from camera")
        raise SystemExit(1)

    result = recognizer.recognize(frame)
    print(result)
