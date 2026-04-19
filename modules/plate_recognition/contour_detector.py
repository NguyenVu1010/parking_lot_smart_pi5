"""ContourPlateDetector - phat hien vung bien so bang OpenCV contour analysis."""

import logging

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class ContourPlateDetector:
    """Phat hien vung bien so bang OpenCV contour analysis.

    Dung chung cho moi backend (Tesseract, ONNX fallback, ...).
    2-pass detection: 4-vertex contour truoc, bbox fallback sau.
    Gioi han area: 0.2%-8% frame, aspect ratio: 1.5-6.0.
    """

    def detect(self, frame: np.ndarray) -> np.ndarray | None:
        result = self.detect_with_bbox(frame)
        return result[0] if result else None

    def detect_with_bbox(
        self, frame: np.ndarray
    ) -> tuple[np.ndarray, tuple[int, int, int, int]] | None:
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
                    logger.debug("Contour detect (4-vertex): ratio=%.2f, area=%d",
                                 aspect_ratio, area)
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
                logger.debug("BBox detect: ratio=%.2f, area=%d, size=%dx%d",
                             aspect_ratio, bbox_area, w, h)
                return plate_img, (x, y, w, h)

        return None
