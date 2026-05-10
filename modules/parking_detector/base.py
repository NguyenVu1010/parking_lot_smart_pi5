"""Abstract base cho parking spot occupancy detector."""

from abc import ABC, abstractmethod

import numpy as np


class BaseParkingDetector(ABC):
    """Phat hien cho do trong/da do tu frame camera toan canh.

    Moi backend (edge density, YOLO, CNN, ...) chi can implement detect().
    Spots la list dict voi keys: id, label, x1, y1, x2, y2.
    """

    def __init__(self, spots_config: list[dict]) -> None:
        self.spots_config = spots_config

    @abstractmethod
    def detect(self, frame: np.ndarray) -> list[dict]:
        """Phan tich frame, tra ve list dict voi keys id, label, is_occupied."""

    @staticmethod
    def count_free(results: list[dict]) -> int:
        """Dem so cho trong trong ket qua detect()."""
        return sum(1 for r in results if not r["is_occupied"])


# ===== Module-level ROI extractor (dung chung cho training capture + CNN detect) =====
import cv2 as _cv2
import numpy as _np
from typing import Optional as _Optional


def _order_quad_points(pts: _np.ndarray) -> _np.ndarray:
    """Sap xep 4 diem theo TL, TR, BR, BL."""
    s = pts.sum(axis=1)
    d = (pts[:, 1] - pts[:, 0])
    tl = pts[_np.argmin(s)]
    br = pts[_np.argmax(s)]
    tr = pts[_np.argmin(d)]
    bl = pts[_np.argmax(d)]
    return _np.array([tl, tr, br, bl], dtype=_np.float32)


def _letterbox_to_square(img: _np.ndarray, target: int) -> _np.ndarray:
    """Resize img de fit in target x target voi PRESERVED aspect ratio, pad mean color."""
    h, w = img.shape[:2]
    if h == 0 or w == 0:
        return _np.zeros((target, target, 3), dtype=_np.uint8)
    scale = min(target / w, target / h)
    nw = max(1, min(target, int(round(w * scale))))
    nh = max(1, min(target, int(round(h * scale))))
    resized = _cv2.resize(img, (nw, nh), interpolation=_cv2.INTER_AREA)
    if nw == target and nh == target:
        return resized
    # Pad mau TRANG cho phan thieu (tranh model bias hoc tu vung den/grey)
    canvas = _np.full((target, target, 3), 255, dtype=_np.uint8)
    ox = (target - nw) // 2
    oy = (target - nh) // 2
    canvas[oy:oy + nh, ox:ox + nw] = resized
    return canvas


def extract_polygon_roi(frame_bgr: _np.ndarray, polygon: list, out_size: int) -> _Optional[_np.ndarray]:
    """Trich xuat polygon ROI -> output BGR [out_size, out_size, 3] PRESERVING ASPECT.

    - 4 dinh: warp polygon -> natural rect size -> letterbox into out_size square
              (giu nguyen ti le, pad mean color o cac canh con thieu)
    - 3 hoac 5+ dinh: bbox crop + polygon mask + letterbox

    Train + inference dung cung helper -> consistent.
    """
    if frame_bgr is None or frame_bgr.size == 0 or not polygon or len(polygon) < 3:
        return None
    h, w = frame_bgr.shape[:2]

    pts = _np.array(polygon, dtype=_np.float32)
    pts[:, 0] = _np.clip(pts[:, 0], 0, w - 1)
    pts[:, 1] = _np.clip(pts[:, 1], 0, h - 1)

    if (pts[:, 0].max() - pts[:, 0].min() < 2) or (pts[:, 1].max() - pts[:, 1].min() < 2):
        return None

    # === 4-vertex: perspective warp -> natural rect -> letterbox ===
    if len(pts) == 4:
        src = _order_quad_points(pts)
        top_w = _np.linalg.norm(src[0] - src[1])
        bot_w = _np.linalg.norm(src[3] - src[2])
        left_h = _np.linalg.norm(src[0] - src[3])
        right_h = _np.linalg.norm(src[1] - src[2])
        rect_w = max(8, int(round((top_w + bot_w) / 2.0)))
        rect_h = max(8, int(round((left_h + right_h) / 2.0)))
        # Cap rect size de tranh cap phat khung lon vo nghia
        rect_w = min(rect_w, 1024)
        rect_h = min(rect_h, 1024)
        dst = _np.array([
            [0, 0],
            [rect_w - 1, 0],
            [rect_w - 1, rect_h - 1],
            [0, rect_h - 1],
        ], dtype=_np.float32)
        try:
            M = _cv2.getPerspectiveTransform(src, dst)
            warped = _cv2.warpPerspective(frame_bgr, M, (rect_w, rect_h),
                                          flags=_cv2.INTER_AREA,
                                          borderMode=_cv2.BORDER_REPLICATE)
            return _letterbox_to_square(warped, out_size)
        except Exception:
            pass  # fall through

    # === 3 hoac 5+ dinh: bbox + mask + letterbox ===
    xs_int = pts[:, 0].astype(int)
    ys_int = pts[:, 1].astype(int)
    x1 = int(max(0, min(xs_int)))
    y1 = int(max(0, min(ys_int)))
    x2 = int(min(w, max(xs_int)))
    y2 = int(min(h, max(ys_int)))
    if x2 <= x1 + 1 or y2 <= y1 + 1:
        return None
    roi = frame_bgr[y1:y2, x1:x2]
    poly_local = _np.array(
        [[max(0, min(p[0] - x1, x2 - x1 - 1)),
          max(0, min(p[1] - y1, y2 - y1 - 1))]
         for p in polygon], dtype=_np.int32)
    mask = _np.zeros(roi.shape[:2], dtype=_np.uint8)
    _cv2.fillPoly(mask, [poly_local], 255)
    mean_inside = _cv2.mean(roi, mask=mask)[:3]
    masked = roi.copy()
    masked[mask == 0] = mean_inside
    return _letterbox_to_square(masked, out_size)


def extract_polygon_natural(frame_bgr: _np.ndarray, polygon: list) -> _Optional[_np.ndarray]:
    """Trich xuat polygon ROI -> output BGR rect KICH THUOC THAT (no padding, no distortion).

    Output dimensions = natural rect size derived from polygon edges.
    Phu hop save ra disk de visualize. KHAC voi extract_polygon_roi() (letterbox 64x64).

    - 4 dinh: perspective warp to natural rect
    - 3 hoac 5+ dinh: bbox + polygon mask (mean fill)

    Return None neu polygon out-of-frame.
    """
    if frame_bgr is None or frame_bgr.size == 0 or not polygon or len(polygon) < 3:
        return None
    h, w = frame_bgr.shape[:2]
    pts = _np.array(polygon, dtype=_np.float32)
    pts[:, 0] = _np.clip(pts[:, 0], 0, w - 1)
    pts[:, 1] = _np.clip(pts[:, 1], 0, h - 1)
    if (pts[:, 0].max() - pts[:, 0].min() < 2) or (pts[:, 1].max() - pts[:, 1].min() < 2):
        return None

    if len(pts) == 4:
        src = _order_quad_points(pts)
        top_w = _np.linalg.norm(src[0] - src[1])
        bot_w = _np.linalg.norm(src[3] - src[2])
        left_h = _np.linalg.norm(src[0] - src[3])
        right_h = _np.linalg.norm(src[1] - src[2])
        rect_w = max(8, int(round((top_w + bot_w) / 2.0)))
        rect_h = max(8, int(round((left_h + right_h) / 2.0)))
        rect_w = min(rect_w, 1024)
        rect_h = min(rect_h, 1024)
        dst = _np.array([
            [0, 0], [rect_w - 1, 0], [rect_w - 1, rect_h - 1], [0, rect_h - 1],
        ], dtype=_np.float32)
        try:
            M = _cv2.getPerspectiveTransform(src, dst)
            return _cv2.warpPerspective(frame_bgr, M, (rect_w, rect_h),
                                        flags=_cv2.INTER_AREA,
                                        borderMode=_cv2.BORDER_REPLICATE)
        except Exception:
            pass

    # Fallback: bbox + mask
    xs = pts[:, 0].astype(int)
    ys = pts[:, 1].astype(int)
    x1, y1 = int(max(0, xs.min())), int(max(0, ys.min()))
    x2, y2 = int(min(w, xs.max())), int(min(h, ys.max()))
    if x2 <= x1 + 1 or y2 <= y1 + 1:
        return None
    roi = frame_bgr[y1:y2, x1:x2]
    poly_local = _np.array(
        [[max(0, min(p[0] - x1, x2 - x1 - 1)),
          max(0, min(p[1] - y1, y2 - y1 - 1))]
         for p in polygon], dtype=_np.int32)
    mask = _np.zeros(roi.shape[:2], dtype=_np.uint8)
    _cv2.fillPoly(mask, [poly_local], 255)
    mean_inside = _cv2.mean(roi, mask=mask)[:3]
    masked = roi.copy()
    masked[mask == 0] = mean_inside
    return masked
