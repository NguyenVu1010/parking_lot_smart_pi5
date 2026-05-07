"""Edge density parking detector - dung Canny edge trong moi ROI.

Ho tro live reload: `update_spots()` va `update_threshold()` thay doi config
trong khi detect() dang chay (ParkingPipeline thread) ma khong race.
"""

import logging
import threading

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

    Thread-safety:
        `detect()` chay tu ParkingThread; `update_spots()` / `update_threshold()`
        co the goi tu WebThread (qua API). Lock chi giu khi swap config -
        Canny chay ngoai lock de tranh chan update.
    """

    def __init__(self, spots_config: list[dict], threshold: int = 50) -> None:
        # Auto-upgrade rect -> polygon ngay khi load (backward compat
        # parking_map.json cu chi co x1/y1/x2/y2)
        normalised = self.validate_spots(spots_config) if spots_config else []
        super().__init__(normalised)
        self._lock = threading.Lock()
        self.threshold = int(threshold)
        logger.info(
            "EdgeParkingDetector initialised with %d spots, threshold=%d",
            len(self.spots_config), self.threshold,
        )

    # ----- Live reload API -----

    @staticmethod
    def validate_spots(spots: list[dict]) -> list[dict]:
        """Validate + normalise spots config. Raise ValueError neu sai.

        Schema chinh thuc:
            spot = {id, label, polygon: [[x,y], [x,y], [x,y], ...] (>=3 diem)}

        Backward compat: spot co `x1/y1/x2/y2` (khong co `polygon`) -> tu dong
        upgrade thanh 4-vertex polygon (clockwise tu top-left).

        Tra ve list dict normalised, moi spot co:
            id, label, polygon (list[list[int]]), x1,y1,x2,y2 (bbox auto)
        """
        if not isinstance(spots, list):
            raise ValueError("spots phai la list")

        seen_ids = set()
        seen_labels = set()
        out: list[dict] = []
        for i, s in enumerate(spots):
            if not isinstance(s, dict):
                raise ValueError(f"spot[{i}] phai la dict")
            try:
                sid = int(s["id"])
                label = str(s["label"]).strip()
            except (KeyError, TypeError, ValueError) as e:
                raise ValueError(f"spot[{i}] missing/invalid id/label: {e}")

            # Lay polygon (uu tien) hoac auto-upgrade tu rect cu
            polygon: list[list[int]]
            if "polygon" in s and s["polygon"] is not None:
                raw_poly = s["polygon"]
                if not isinstance(raw_poly, list) or len(raw_poly) < 3:
                    raise ValueError(
                        f"spot[{i}] polygon phai la list >=3 diem, got "
                        f"{type(raw_poly).__name__} len={len(raw_poly) if isinstance(raw_poly, list) else 'N/A'}"
                    )
                try:
                    polygon = [[int(p[0]), int(p[1])] for p in raw_poly]
                except (TypeError, IndexError, ValueError, KeyError) as e:
                    raise ValueError(
                        f"spot[{i}] polygon point format sai (can [[x,y],...]): {e}")
            elif all(k in s for k in ("x1", "y1", "x2", "y2")):
                try:
                    x1, y1 = int(s["x1"]), int(s["y1"])
                    x2, y2 = int(s["x2"]), int(s["y2"])
                except (TypeError, ValueError) as e:
                    raise ValueError(f"spot[{i}] rect coord invalid: {e}")
                if x2 <= x1 or y2 <= y1:
                    raise ValueError(
                        f"spot[{i}] invalid rect: x1={x1} x2={x2} y1={y1} y2={y2}")
                # Upgrade rect -> 4-vertex polygon (CW tu top-left)
                polygon = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
            else:
                raise ValueError(
                    f"spot[{i}] thieu ca 'polygon' va rect (x1/y1/x2/y2)")

            if not label:
                raise ValueError(f"spot[{i}] label empty")
            if sid in seen_ids:
                raise ValueError(f"spot[{i}] duplicate id={sid}")
            if label in seen_labels:
                raise ValueError(f"spot[{i}] duplicate label={label!r}")
            if any(c < 0 for pt in polygon for c in pt):
                raise ValueError(f"spot[{i}] polygon co toa do am")

            xs = [p[0] for p in polygon]
            ys = [p[1] for p in polygon]
            bbox_x1, bbox_x2 = min(xs), max(xs)
            bbox_y1, bbox_y2 = min(ys), max(ys)
            if bbox_x2 - bbox_x1 < 2 or bbox_y2 - bbox_y1 < 2:
                raise ValueError(
                    f"spot[{i}] polygon qua nho (bbox <2px): "
                    f"x={bbox_x1}..{bbox_x2}, y={bbox_y1}..{bbox_y2}")

            seen_ids.add(sid)
            seen_labels.add(label)
            out.append({
                "id": sid, "label": label,
                "polygon": polygon,
                # Bbox tinh san - cho UI table + legacy consumers
                "x1": bbox_x1, "y1": bbox_y1,
                "x2": bbox_x2, "y2": bbox_y2,
            })
        return out

    def update_spots(self, new_spots: list[dict]) -> int:
        """Validate + atomic swap spots config. Return so spots da set.

        Raise ValueError neu config sai. detect() dang chay van OK -
        lan goi tiep theo se thay config moi.
        """
        normalised = self.validate_spots(new_spots)
        with self._lock:
            self.spots_config = normalised
        logger.info("EdgeParkingDetector: updated %d spots", len(normalised))
        return len(normalised)

    def update_threshold(self, threshold: int) -> int:
        """Atomic update threshold. Return value da set."""
        try:
            t = int(threshold)
        except (TypeError, ValueError) as e:
            raise ValueError(f"threshold phai la int: {e}")
        if t < 0 or t > 100000:
            raise ValueError(f"threshold ngoai range [0, 100000]: {t}")
        with self._lock:
            self.threshold = t
        logger.info("EdgeParkingDetector: updated threshold=%d", t)
        return t

    # ----- Detection -----

    def detect(self, frame: np.ndarray) -> list[dict]:
        # Snapshot config duoi lock; Canny chay ngoai lock (CPU-bound)
        with self._lock:
            spots = list(self.spots_config)
            threshold = self.threshold

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        h, w = blurred.shape[:2]

        results: list[dict] = []
        for spot in spots:
            polygon = spot.get("polygon")
            # Bbox cua polygon (clamp ve frame bounds)
            xs = [p[0] for p in polygon]
            ys = [p[1] for p in polygon]
            x1 = max(0, min(min(xs), w))
            y1 = max(0, min(min(ys), h))
            x2 = max(x1 + 1, min(max(xs), w))
            y2 = max(y1 + 1, min(max(ys), h))

            roi = blurred[y1:y2, x1:x2]
            if roi.size == 0:
                edge_count = 0
            else:
                edges = cv2.Canny(roi, 50, 150)
                # Mask polygon (toa do local cua roi)
                poly_local = np.array(
                    [[max(0, min(p[0] - x1, x2 - x1 - 1)),
                      max(0, min(p[1] - y1, y2 - y1 - 1))]
                     for p in polygon], dtype=np.int32)
                mask = np.zeros(roi.shape, dtype=np.uint8)
                cv2.fillPoly(mask, [poly_local], 255)
                masked_edges = cv2.bitwise_and(edges, mask)
                edge_count = int(cv2.countNonZero(masked_edges))
            is_occupied = edge_count > threshold

            logger.debug(
                "Spot %s (%s): edge_count=%d, occupied=%s",
                spot["id"], spot["label"], edge_count, is_occupied,
            )
            results.append({
                "id": spot["id"],
                "label": spot["label"],
                "is_occupied": is_occupied,
                "edge_count": edge_count,    # cho UI hien thi de tune threshold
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
