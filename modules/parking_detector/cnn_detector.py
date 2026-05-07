"""CNN-based parking detector - MobileNetV3-Small binary classifier per ROI.

Drop-in replacement cho EdgeParkingDetector (cung BaseParkingDetector ABC,
cung schema spot polygon).

Pipeline detect():
  1. Snapshot spots config + threshold under lock (thread-safe live update)
  2. Voi moi spot polygon: bbox crop + fillPoly mask -> ROI 64x64 normalised
  3. Batch inference 1 lan -> P(occupied) per spot
  4. is_occupied = P(occupied) > confidence_threshold (default 0.5)

Performance Pi5 CPU FP32:
  - 10 spots batch -> ~50-80ms total (vs Canny ~10ms, vs YOLOv5 ~400ms)
  - RAM ~30MB (vs YOLOv5 200MB)

Model load fail (file missing / corrupt) -> log error, fallback gracefully:
  detect() tra ve all is_occupied=False voi confidence=0. Caller (web)
  hien thi banner do nhac user setup model.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from typing import Optional

import cv2
import numpy as np

from modules.parking_detector.base import BaseParkingDetector
from modules.parking_detector.edge_detector import EdgeParkingDetector

logger = logging.getLogger(__name__)


class CNNParkingDetector(BaseParkingDetector):
    """MobileNetV3-Small binary classifier (empty/occupied) per polygon ROI.

    Parameters
    ----------
    spots_config : list[dict]
        Schema giong EdgeParkingDetector (polygon hoac auto-upgrade rect).
    model_path : str
        Duong dan TorchScript .pt (default: data/models/parking_classifier.pt).
    confidence_threshold : float
        P(occupied) > threshold -> coi la OCCUPIED. Default 0.5.
    image_size : int
        Resize ROI ve size x size truoc khi infer (match training).
        Default 64. Auto-detect tu meta JSON neu co.
    """

    DEFAULT_NORM_MEAN = (0.485, 0.456, 0.406)
    DEFAULT_NORM_STD = (0.229, 0.224, 0.225)

    def __init__(self,
                 spots_config: list[dict],
                 model_path: str = "data/models/parking_classifier.pt",
                 confidence_threshold: float = 0.5,
                 image_size: int = 64,
                 device: str = "cpu") -> None:
        # Validate + auto-upgrade rect -> polygon (reuse Edge logic)
        normalised = (EdgeParkingDetector.validate_spots(spots_config)
                      if spots_config else [])
        super().__init__(normalised)

        self._lock = threading.Lock()
        # `threshold` field tuong duong threshold cua Edge - de UI dung chung
        # (slider 0..1000). De thuan tien giu int x100, thuc te dung float.
        self.threshold = int(round(confidence_threshold * 100))   # 0..100
        self.image_size = int(image_size)
        self._model_path = model_path
        self._device = device
        self._model = None
        self._meta: dict = {}
        self._norm_mean = np.array(self.DEFAULT_NORM_MEAN, dtype=np.float32)
        self._norm_std = np.array(self.DEFAULT_NORM_STD, dtype=np.float32)

        self._load_model()
        logger.info(
            "CNNParkingDetector initialised with %d spots, conf_threshold=%.2f, "
            "image_size=%d, model=%s",
            len(self.spots_config), confidence_threshold,
            self.image_size, self._model_path,
        )

    # ----- Model loading -----

    def _load_model(self) -> None:
        """Load TorchScript model + meta. KHONG raise."""
        try:
            import torch
        except ImportError as e:
            logger.error("CNNParkingDetector: torch not installed (%s). "
                         "Run setup.sh hoac pip install torch.", e)
            return

        if not os.path.exists(self._model_path):
            logger.error(
                "CNNParkingDetector: model file KHONG ton tai: %s. "
                "Chay `python3 tools/train_parking_classifier.py` de train.",
                self._model_path,
            )
            return

        try:
            self._model = torch.jit.load(self._model_path, map_location=self._device)
            self._model.eval()
            self._torch = torch  # cache module ref
            logger.info("CNNParkingDetector: model loaded (TorchScript) from %s",
                        self._model_path)
        except Exception as e:
            logger.exception("CNNParkingDetector: load model fail: %s", e)
            self._model = None
            return

        # Meta JSON (norm + class order)
        meta_path = self._model_path.replace(".pt", "_meta.json")
        if os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    self._meta = json.load(f)
                self._norm_mean = np.array(
                    self._meta.get("norm_mean", self.DEFAULT_NORM_MEAN),
                    dtype=np.float32)
                self._norm_std = np.array(
                    self._meta.get("norm_std", self.DEFAULT_NORM_STD),
                    dtype=np.float32)
                if "image_size" in self._meta:
                    self.image_size = int(self._meta["image_size"])
                logger.info("CNNParkingDetector: meta loaded from %s "
                            "(classes=%s, image_size=%d, val_acc=%.4f)",
                            meta_path,
                            self._meta.get("classes"),
                            self.image_size,
                            self._meta.get("val_acc", -1))
            except Exception as e:
                logger.warning("CNNParkingDetector: load meta fail (%s) - dung default", e)

    @property
    def is_ready(self) -> bool:
        """True neu model loaded thanh cong."""
        return self._model is not None

    # ----- Live reload API (compatible voi EdgeParkingDetector) -----

    @staticmethod
    def validate_spots(spots: list[dict]) -> list[dict]:
        """Reuse validation cua EdgeParkingDetector (cung schema)."""
        return EdgeParkingDetector.validate_spots(spots)

    def update_spots(self, new_spots: list[dict]) -> int:
        """Atomic swap spots. Same API as EdgeParkingDetector."""
        normalised = self.validate_spots(new_spots)
        with self._lock:
            self.spots_config = normalised
        logger.info("CNNParkingDetector: updated %d spots", len(normalised))
        return len(normalised)

    def update_threshold(self, threshold: int) -> int:
        """Threshold int 0..100 (= confidence_threshold * 100). Atomic swap."""
        try:
            t = int(threshold)
        except (TypeError, ValueError) as e:
            raise ValueError(f"threshold phai la int: {e}")
        if t < 0 or t > 100:
            raise ValueError(f"threshold ngoai range [0, 100]: {t}")
        with self._lock:
            self.threshold = t
        logger.info("CNNParkingDetector: updated threshold=%d (conf=%.2f)",
                    t, t / 100.0)
        return t

    # ----- ROI extraction -----

    def _extract_roi(self, frame_bgr: np.ndarray, polygon: list,
                     out_size: int) -> Optional[np.ndarray]:
        """Crop polygon ROI -> apply mask -> resize -> RGB (np.ndarray HxWx3 uint8).

        Return None neu ROI rong (out-of-frame).
        """
        h, w = frame_bgr.shape[:2]
        xs = [p[0] for p in polygon]
        ys = [p[1] for p in polygon]
        x1 = max(0, min(min(xs), w))
        y1 = max(0, min(min(ys), h))
        x2 = max(x1 + 1, min(max(xs), w))
        y2 = max(y1 + 1, min(max(ys), h))

        roi = frame_bgr[y1:y2, x1:x2]
        if roi.size == 0:
            return None

        # Mask polygon trong roi space
        poly_local = np.array(
            [[max(0, min(p[0] - x1, x2 - x1 - 1)),
              max(0, min(p[1] - y1, y2 - y1 - 1))]
             for p in polygon], dtype=np.int32)
        mask = np.zeros(roi.shape[:2], dtype=np.uint8)
        cv2.fillPoly(mask, [poly_local], 255)
        # Tinh mean color cua phan trong polygon de fill ngoai polygon
        # (tranh model bias hoc tu vung den)
        mean_inside = cv2.mean(roi, mask=mask)[:3]
        masked = roi.copy()
        masked[mask == 0] = mean_inside

        # Resize + BGR->RGB
        resized = cv2.resize(masked, (out_size, out_size),
                             interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        return rgb

    def _preprocess_batch(self, rgb_list: list[np.ndarray]):
        """List[HxWx3 uint8] -> torch.Tensor [N, 3, H, W] normalised."""
        torch = self._torch
        arr = np.stack(rgb_list).astype(np.float32) / 255.0   # [N, H, W, 3]
        arr = (arr - self._norm_mean) / self._norm_std
        arr = np.transpose(arr, (0, 3, 1, 2))                 # [N, 3, H, W]
        tensor = torch.from_numpy(arr).contiguous()
        return tensor

    # ----- Detection -----

    def detect(self, frame: np.ndarray) -> list[dict]:
        with self._lock:
            spots = list(self.spots_config)
            threshold_pct = self.threshold

        # Model chua load -> log warn first call only
        if self._model is None:
            results = []
            for spot in spots:
                results.append({
                    "id": spot["id"],
                    "label": spot["label"],
                    "is_occupied": False,
                    "edge_count": 0,           # khong co edges -> 0 cho UI tuong thich
                    "confidence": 0.0,
                    "model_status": "not_loaded",
                })
            return results

        # Extract ROIs
        rois = []
        valid_spots = []
        for spot in spots:
            roi = self._extract_roi(frame, spot["polygon"], self.image_size)
            if roi is None:
                # Spot ngoai frame - mark unoccupied
                continue
            rois.append(roi)
            valid_spots.append(spot)

        if not rois:
            # Tat ca OOB - tra results "out_of_frame" cho tung spot
            return [{
                "id": s["id"], "label": s["label"],
                "is_occupied": False, "edge_count": 0,
                "confidence": 0.0, "model_status": "out_of_frame",
            } for s in spots]

        # Batch infer
        torch = self._torch
        try:
            with torch.no_grad():
                x = self._preprocess_batch(rois).to(self._device)
                logits = self._model(x)               # [N, 2]
                probs = torch.softmax(logits, dim=1)  # [N, 2]
                conf_occ = probs[:, 1].cpu().numpy()  # P(occupied)
        except Exception as e:
            logger.exception("CNNParkingDetector inference fail: %s", e)
            return [{
                "id": s["id"], "label": s["label"],
                "is_occupied": False, "edge_count": 0,
                "confidence": 0.0, "model_status": "infer_error",
            } for s in spots]

        # Map back results
        threshold = threshold_pct / 100.0
        results: list[dict] = []
        valid_ids = {s["id"] for s in valid_spots}
        idx = 0
        for spot in spots:
            if spot["id"] not in valid_ids:
                results.append({
                    "id": spot["id"], "label": spot["label"],
                    "is_occupied": False, "edge_count": 0,
                    "confidence": 0.0, "model_status": "out_of_frame",
                })
                continue
            p = float(conf_occ[idx]); idx += 1
            is_occ = p > threshold
            results.append({
                "id": spot["id"], "label": spot["label"],
                "is_occupied": bool(is_occ),
                "edge_count": int(p * 100),    # field cho UI: hien % * 100
                "confidence": p,
                "model_status": "ok",
            })
        return results


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    config_path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))), "config", "parking_map.json")
    with open(config_path, "r", encoding="utf-8") as f:
        spots_config = json.load(f)

    det = CNNParkingDetector(spots_config["spots"])
    if not det.is_ready:
        print("Model chua san sang.", file=sys.stderr)
        sys.exit(1)

    # Test voi 1 frame tu webcam (or cam_index 0 = default)
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Cannot open camera 0. Test bang frame zeros.")
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    else:
        ret, frame = cap.read()
        cap.release()
        if not ret:
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)

    import time
    t0 = time.time()
    results = det.detect(frame)
    dt = (time.time() - t0) * 1000
    print(f"Detect time: {dt:.1f}ms for {len(results)} spots")
    for r in results:
        flag = "OCCUPIED" if r["is_occupied"] else "free"
        print(f"  Spot {r['id']:2d} ({r['label']}): {flag}  "
              f"conf={r.get('confidence', 0):.3f}  "
              f"status={r.get('model_status', '?')}")
