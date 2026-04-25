"""Edge density parking detector - dung Canny edge trong moi ROI."""

import logging

import cv2
import numpy as np

from modules.parking_detector.base import BaseParkingDetector

logger = logging.getLogger(__name__)


class EdgeParkingDetector(BaseParkingDetector):
    """Phan tich spot bang Canny edge density trong ROI.

    Nhieu edge = co xe, it edge = trong. Phu hop truong hop bai do co
    van mat dat dong nhat, xe tao nhieu chi tiet canh.

    Args:
        spots_config: List dict, moi dict co keys id, label, x1, y1, x2, y2.
        threshold: So pixel non-zero toi thieu de coi la da do.
    """

    def __init__(self, spots_config: list[dict], threshold: int = 50) -> None:
        super().__init__(spots_config)
        self.threshold = threshold
        logger.info(
            "EdgeParkingDetector initialised with %d spots, threshold=%d",
            len(self.spots_config), self.threshold,
        )

    def detect(self, frame: np.ndarray) -> list[dict]:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        results: list[dict] = []
        for spot in self.spots_config:
            x1, y1, x2, y2 = spot["x1"], spot["y1"], spot["x2"], spot["y2"]
            roi = blurred[y1:y2, x1:x2]
            edges = cv2.Canny(roi, 50, 150)
            edge_count = cv2.countNonZero(edges)
            is_occupied = edge_count > self.threshold

            logger.debug(
                "Spot %s (%s): edge_count=%d, occupied=%s",
                spot["id"], spot["label"], edge_count, is_occupied,
            )
            results.append({
                "id": spot["id"],
                "label": spot["label"],
                "is_occupied": is_occupied,
            })
        return results


if __name__ == "__main__":
    import json
    import os

    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    config_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "config", "parking_map.json",
    )
    with open(config_path, "r", encoding="utf-8") as fh:
        spots_config = json.load(fh)

    detector = EdgeParkingDetector(spots_config["spots"])
    cap = cv2.VideoCapture(2)
    if not cap.isOpened():
        raise SystemExit("Cannot open camera 2")

    ret, frame = cap.read()
    cap.release()
    if not ret:
        raise SystemExit("No frame")

    results = detector.detect(frame)
    for spot in results:
        print(f"Spot {spot['id']} ({spot['label']}): "
              f"{'OCCUPIED' if spot['is_occupied'] else 'FREE'}")
    print(f"\nFree spots: {BaseParkingDetector.count_free(results)}/{len(results)}")
