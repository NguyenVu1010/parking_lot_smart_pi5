"""Parking spot occupancy detector using ROI-based edge analysis.

Detects occupied and free parking spots from an overview camera frame
by analyzing edge density within each configured region of interest.
"""

import json
import logging

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class ParkingDetector:
    """Detect occupied/free parking spots from a camera frame.

    Each spot is defined by a rectangular ROI. Edge density within the ROI
    determines whether the spot is occupied or free.

    Args:
        spots_config: List of dicts, each containing keys
            ``id``, ``label``, ``x1``, ``y1``, ``x2``, ``y2``.
        threshold: Minimum non-zero edge pixel count to consider a spot
            occupied. Defaults to 50.
    """

    def __init__(self, spots_config: list[dict], threshold: int = 50) -> None:
        self.spots_config = spots_config
        self.threshold = threshold
        logger.info(
            "ParkingDetector initialised with %d spots, threshold=%d",
            len(self.spots_config),
            self.threshold,
        )

    def detect(self, frame: np.ndarray) -> list[dict]:
        """Analyse a camera frame and return occupancy status for every spot.

        Processing pipeline per spot:
            1. Convert the full frame to grayscale.
            2. Apply Gaussian blur (5x5 kernel).
            3. Crop the ROI for the spot.
            4. Run Canny edge detection (thresholds 50, 150).
            5. Count non-zero pixels; compare against *threshold*.

        Args:
            frame: BGR image (numpy array) from the overview camera.

        Returns:
            List of dicts with keys ``id`` (int), ``label`` (str), and
            ``is_occupied`` (bool).
        """
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        results: list[dict] = []

        for spot in self.spots_config:
            x1 = spot["x1"]
            y1 = spot["y1"]
            x2 = spot["x2"]
            y2 = spot["y2"]

            roi = blurred[y1:y2, x1:x2]
            edges = cv2.Canny(roi, 50, 150)
            edge_count = cv2.countNonZero(edges)

            is_occupied = edge_count > self.threshold

            logger.debug(
                "Spot %s (%s): edge_count=%d, occupied=%s",
                spot["id"],
                spot["label"],
                edge_count,
                is_occupied,
            )

            results.append(
                {
                    "id": spot["id"],
                    "label": spot["label"],
                    "is_occupied": is_occupied,
                }
            )

        return results

    @staticmethod
    def count_free(results: list[dict]) -> int:
        """Count the number of free spots in a detection result set.

        Args:
            results: List of dicts as returned by :meth:`detect`.

        Returns:
            Number of spots where ``is_occupied`` is ``False``.
        """
        return sum(1 for r in results if not r["is_occupied"])


if __name__ == "__main__":
    import os

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    config_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "config",
        "parking_map.json",
    )

    logger.info("Loading parking map from %s", config_path)
    with open(config_path, "r", encoding="utf-8") as fh:
        spots_config = json.load(fh)

    detector = ParkingDetector(spots_config["spots"])

    cap = cv2.VideoCapture(2)
    if not cap.isOpened():
        logger.error("Failed to open camera device 2")
        raise SystemExit(1)

    ret, frame = cap.read()
    cap.release()

    if not ret:
        logger.error("Failed to capture frame from camera device 2")
        raise SystemExit(1)

    results = detector.detect(frame)

    for spot in results:
        status = "OCCUPIED" if spot["is_occupied"] else "FREE"
        print(f"Spot {spot['id']} ({spot['label']}): {status}")

    free_count = ParkingDetector.count_free(results)
    print(f"\nFree spots: {free_count}/{len(results)}")
