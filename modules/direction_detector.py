"""Direction detector module for vehicle entry/exit detection.

Uses a single gate camera with two virtual lines (line A and line B) to
determine whether a vehicle is entering (IN) or exiting (OUT) a parking
area based on the order in which it crosses the lines.
"""

import logging
from typing import Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class DirectionDetector:
    """Detect vehicle direction (IN/OUT) using two virtual horizontal lines.

    Line A is the upper line and line B is the lower line. A vehicle that
    crosses line A first and then line B is considered to be entering (IN).
    A vehicle that crosses line B first and then line A is exiting (OUT).

    Attributes:
        line_a_y: Y-coordinate of the first (upper) virtual line.
        line_b_y: Y-coordinate of the second (lower) virtual line.
        min_contour_area: Minimum contour area to consider as a valid object.
    """

    _MATCH_DISTANCE = 50  # Max pixel distance to consider centroids the same object.

    def __init__(
        self,
        line_a_y: int = 200,
        line_b_y: int = 400,
        min_contour_area: int = 3000,
    ) -> None:
        """Initialise the direction detector.

        Args:
            line_a_y: Y-coordinate of the upper virtual line.
            line_b_y: Y-coordinate of the lower virtual line.
            min_contour_area: Minimum contour area (in pixels) to keep a
                detected blob.
        """
        self.line_a_y = line_a_y
        self.line_b_y = line_b_y
        self.min_contour_area = min_contour_area

        self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=500, varThreshold=50
        )

        # Tracked objects: object_id -> {"cx": int, "cy": int, "lines": list}
        # "lines" records the order of line crossings, e.g. ["A"] or ["A", "B"].
        self._tracked_objects: dict[int, dict] = {}
        self._next_id: int = 0

        logger.info(
            "DirectionDetector initialised (line_a_y=%d, line_b_y=%d, "
            "min_contour_area=%d)",
            self.line_a_y,
            self.line_b_y,
            self.min_contour_area,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect(self, frame: np.ndarray) -> Optional[str]:
        """Process a single video frame and detect crossing direction.

        Args:
            frame: BGR image (numpy array) from the camera.

        Returns:
            ``"IN"`` if a vehicle crossed line A then line B,
            ``"OUT"`` if a vehicle crossed line B then line A,
            or ``None`` if no completed crossing was detected this frame.
        """
        # 1. Foreground mask via background subtraction.
        fg_mask = self._bg_subtractor.apply(frame)

        # 2. Morphological dilation to fill gaps.
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        fg_mask = cv2.dilate(fg_mask, kernel, iterations=2)

        # 3. Find contours.
        contours, _ = cv2.findContours(
            fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )

        # 4. Filter by area and compute centroids.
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

        # 5. Match centroids to existing tracked objects.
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

        # Register new objects for unmatched centroids.
        for cx, cy in unmatched_centroids:
            self._tracked_objects[self._next_id] = {
                "cx": cx,
                "cy": cy,
                "lines": [],
            }
            logger.debug("New object registered: id=%d at (%d, %d)", self._next_id, cx, cy)
            self._next_id += 1

        # Remove stale objects that were not matched this frame.
        stale_ids = [
            obj_id
            for obj_id in self._tracked_objects
            if obj_id not in matched_ids
            and (obj_id < self._next_id - len(unmatched_centroids))
        ]
        for obj_id in stale_ids:
            logger.debug("Removing stale object: id=%d", obj_id)
            del self._tracked_objects[obj_id]

        # 6-7. Check line crossings and determine direction.
        direction: Optional[str] = None

        for obj_id in list(self._tracked_objects.keys()):
            obj = self._tracked_objects[obj_id]
            cy = obj["cy"]
            lines = obj["lines"]

            # Check if centroid is near line A.
            if abs(cy - self.line_a_y) < 10 and "A" not in lines:
                lines.append("A")
                logger.debug("Object %d crossed line A", obj_id)

            # Check if centroid is near line B.
            if abs(cy - self.line_b_y) < 10 and "B" not in lines:
                lines.append("B")
                logger.debug("Object %d crossed line B", obj_id)

            # Evaluate crossing order.
            if len(lines) == 2:
                if lines[0] == "A" and lines[1] == "B":
                    direction = "IN"
                    logger.info("Object %d direction: IN", obj_id)
                elif lines[0] == "B" and lines[1] == "A":
                    direction = "OUT"
                    logger.info("Object %d direction: OUT", obj_id)
                # Remove the object once a direction is determined.
                del self._tracked_objects[obj_id]

        return direction

    def reset(self) -> None:
        """Clear all tracking state."""
        self._tracked_objects.clear()
        self._next_id = 0
        logger.info("Tracking state reset")


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    detector = DirectionDetector()
    cap = cv2.VideoCapture(0)

    if not cap.isOpened():
        logger.error("Cannot open camera 0")
        raise SystemExit(1)

    logger.info("Camera opened. Press 'q' to quit.")

    while True:
        ret, frame = cap.read()
        if not ret:
            logger.warning("Failed to read frame")
            break

        result = detector.detect(frame)
        if result is not None:
            print(f"Direction detected: {result}")

        # Draw the two virtual lines on the frame.
        height, width = frame.shape[:2]
        cv2.line(frame, (0, detector.line_a_y), (width, detector.line_a_y), (0, 255, 0), 2)
        cv2.putText(
            frame, "Line A", (10, detector.line_a_y - 10),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2,
        )
        cv2.line(frame, (0, detector.line_b_y), (width, detector.line_b_y), (0, 0, 255), 2)
        cv2.putText(
            frame, "Line B", (10, detector.line_b_y - 10),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2,
        )

        cv2.imshow("Direction Detector", frame)

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    cap.release()
    cv2.destroyAllWindows()
    logger.info("Exiting")
