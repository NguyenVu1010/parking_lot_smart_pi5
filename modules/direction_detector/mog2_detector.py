"""MOG2 + virtual lines: phat hien huong xe bang background subtraction."""

import logging
from typing import Optional

import cv2
import numpy as np

from modules.direction_detector.base import BaseDirectionDetector

logger = logging.getLogger(__name__)


class MOG2DirectionDetector(BaseDirectionDetector):
    """Phat hien IN/OUT bang 2 virtual horizontal lines.

    Line A o tren, line B o duoi. Xe cat A roi B = IN. Cat B roi A = OUT.
    Su dung `cv2.createBackgroundSubtractorMOG2()` de detect chuyen dong.

    Attributes:
        line_a_y: Toa do Y cua line tren.
        line_b_y: Toa do Y cua line duoi.
        min_contour_area: Dien tich nho nhat de coi la xe.
    """

    _MATCH_DISTANCE = 50  # Khoang cach pixel toi da de coi 2 centroid la 1 object.

    def __init__(
        self,
        line_a_y: int = 200,
        line_b_y: int = 400,
        min_contour_area: int = 3000,
    ) -> None:
        self.line_a_y = line_a_y
        self.line_b_y = line_b_y
        self.min_contour_area = min_contour_area

        self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=500, varThreshold=50
        )
        self._tracked_objects: dict[int, dict] = {}
        self._next_id: int = 0

        logger.info(
            "MOG2DirectionDetector initialised (line_a_y=%d, line_b_y=%d, "
            "min_contour_area=%d)",
            self.line_a_y, self.line_b_y, self.min_contour_area,
        )

    def detect(self, frame: np.ndarray) -> Optional[str]:
        fg_mask = self._bg_subtractor.apply(frame)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        fg_mask = cv2.dilate(fg_mask, kernel, iterations=2)

        contours, _ = cv2.findContours(
            fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )

        centroids: list[tuple[int, int]] = []
        for contour in contours:
            if cv2.contourArea(contour) < self.min_contour_area:
                continue
            moments = cv2.moments(contour)
            if moments["m00"] == 0:
                continue
            cx = int(moments["m10"] / moments["m00"])
            cy = int(moments["m01"] / moments["m00"])
            centroids.append((cx, cy))

        matched_ids: set[int] = set()
        unmatched_centroids: list[tuple[int, int]] = []

        for cx, cy in centroids:
            best_id: Optional[int] = None
            best_dist = float("inf")
            for obj_id, obj in self._tracked_objects.items():
                if obj_id in matched_ids:
                    continue
                dist = ((cx - obj["cx"]) ** 2 + (cy - obj["cy"]) ** 2) ** 0.5
                if dist < best_dist:
                    best_dist = dist
                    best_id = obj_id
            if best_id is not None and best_dist < self._MATCH_DISTANCE:
                matched_ids.add(best_id)
                self._tracked_objects[best_id]["cx"] = cx
                self._tracked_objects[best_id]["cy"] = cy
            else:
                unmatched_centroids.append((cx, cy))

        for cx, cy in unmatched_centroids:
            self._tracked_objects[self._next_id] = {
                "cx": cx, "cy": cy, "lines": [],
            }
            logger.debug("New object registered: id=%d at (%d, %d)",
                         self._next_id, cx, cy)
            self._next_id += 1

        stale_ids = [
            obj_id
            for obj_id in self._tracked_objects
            if obj_id not in matched_ids
            and (obj_id < self._next_id - len(unmatched_centroids))
        ]
        for obj_id in stale_ids:
            logger.debug("Removing stale object: id=%d", obj_id)
            del self._tracked_objects[obj_id]

        direction: Optional[str] = None

        for obj_id in list(self._tracked_objects.keys()):
            obj = self._tracked_objects[obj_id]
            cy = obj["cy"]
            lines = obj["lines"]

            if abs(cy - self.line_a_y) < 10 and "A" not in lines:
                lines.append("A")
                logger.debug("Object %d crossed line A", obj_id)

            if abs(cy - self.line_b_y) < 10 and "B" not in lines:
                lines.append("B")
                logger.debug("Object %d crossed line B", obj_id)

            if len(lines) == 2:
                if lines[0] == "A" and lines[1] == "B":
                    direction = "IN"
                    logger.info("Object %d direction: IN", obj_id)
                elif lines[0] == "B" and lines[1] == "A":
                    direction = "OUT"
                    logger.info("Object %d direction: OUT", obj_id)
                del self._tracked_objects[obj_id]

        return direction

    def reset(self) -> None:
        self._tracked_objects.clear()
        self._next_id = 0
        logger.info("Tracking state reset")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    detector = MOG2DirectionDetector()
    cap = cv2.VideoCapture(0)

    if not cap.isOpened():
        logger.error("Cannot open camera 0")
        raise SystemExit(1)

    logger.info("Camera opened. Press 'q' to quit.")

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        result = detector.detect(frame)
        if result is not None:
            print(f"Direction detected: {result}")

        height, width = frame.shape[:2]
        cv2.line(frame, (0, detector.line_a_y), (width, detector.line_a_y), (0, 255, 0), 2)
        cv2.line(frame, (0, detector.line_b_y), (width, detector.line_b_y), (0, 0, 255), 2)
        cv2.imshow("MOG2DirectionDetector", frame)

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()
