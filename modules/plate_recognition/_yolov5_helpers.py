"""Helpers cho YOLOv5 plate recognizer.

Gop logic tu demo/function/helper.py va demo/function/utils_rotate.py:
- Deskew bien so (CLAHE + Hough lines + rotate)
- Parse ky tu YOLO output thanh chuoi bien so (1-dong + 2-dong)

Da fix bug chia 0 trong linear_equation.
"""

from __future__ import annotations

import math

import cv2
import numpy as np


# ---------- Deskew ----------

def change_contrast(img: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    l_channel, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    cl = clahe.apply(l_channel)
    limg = cv2.merge((cl, a, b))
    return cv2.cvtColor(limg, cv2.COLOR_LAB2BGR)


def rotate_image(image: np.ndarray, angle: float) -> np.ndarray:
    image_center = tuple(np.array(image.shape[1::-1]) / 2)
    rot_mat = cv2.getRotationMatrix2D(image_center, angle, 1.0)
    return cv2.warpAffine(image, rot_mat, image.shape[1::-1], flags=cv2.INTER_LINEAR)


def compute_skew(src_img: np.ndarray, center_thres: int) -> float:
    if src_img.ndim == 3:
        h, w, _ = src_img.shape
    elif src_img.ndim == 2:
        h, w = src_img.shape
    else:
        return 0.0

    img = cv2.medianBlur(src_img, 3)
    edges = cv2.Canny(img, threshold1=30, threshold2=100, apertureSize=3, L2gradient=True)
    lines = cv2.HoughLinesP(
        edges, 1, math.pi / 180, 30,
        minLineLength=w / 1.5, maxLineGap=h / 3.0,
    )
    if lines is None:
        return 1.0

    min_line = 100
    min_line_pos = 0
    for i in range(len(lines)):
        for x1, y1, x2, y2 in lines[i]:
            center_y = (y1 + y2) / 2
            if center_thres == 1 and center_y < 7:
                continue
            if center_y < min_line:
                min_line = center_y
                min_line_pos = i

    angle = 0.0
    cnt = 0
    for x1, y1, x2, y2 in lines[min_line_pos]:
        ang = np.arctan2(y2 - y1, x2 - x1)
        if math.fabs(ang) <= 30:
            angle += ang
            cnt += 1
    if cnt == 0:
        return 0.0
    return (angle / cnt) * 180 / math.pi


def deskew(src_img: np.ndarray, change_cons: int, center_thres: int) -> np.ndarray:
    if change_cons == 1:
        return rotate_image(src_img, compute_skew(change_contrast(src_img), center_thres))
    return rotate_image(src_img, compute_skew(src_img, center_thres))


# ---------- Plate parsing (1-dong / 2-dong) ----------

def _linear_equation(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float] | tuple[None, None]:
    """Phuong trinh duong thang. Tra (None, None) neu thang dung (x1==x2)."""
    if x2 == x1:
        return None, None
    if x1 == 0:
        return 0.0, y1
    b = y1 - (y2 - y1) * x1 / (x2 - x1)
    a = (y1 - b) / x1
    return a, b


def _check_point_linear(x: float, y: float, x1: float, y1: float, x2: float, y2: float) -> bool:
    a, b = _linear_equation(x1, y1, x2, y2)
    if a is None:
        return True  # khong xac dinh -> coi nhu cung 1 dong de tranh false-positive 2-dong
    y_pred = a * x + b
    return math.isclose(y_pred, y, abs_tol=3)


def parse_plate_from_chars(yolo_ocr_results) -> str:
    """Tu YOLO OCR results phan tich ra chuoi bien so.

    - Neu so ky tu detect duoc nam ngoai [7, 10] -> tra "unknown".
    - Phan biet 1-dong / 2-dong bang cach kiem tra cac center co nam tren
      duong noi cua hai diem trai-phai khong.
    - Bien 2-dong tra format `<line_1>-<line_2>`.
    """
    bb_list = yolo_ocr_results.pandas().xyxy[0].values.tolist()
    if len(bb_list) < 7 or len(bb_list) > 10:
        return "unknown"

    LP_type = "1"
    center_list = []
    y_sum = 0.0
    for bb in bb_list:
        x_c = (bb[0] + bb[2]) / 2
        y_c = (bb[1] + bb[3]) / 2
        y_sum += y_c
        center_list.append([x_c, y_c, bb[-1]])

    l_point = center_list[0]
    r_point = center_list[0]
    for cp in center_list:
        if cp[0] < l_point[0]:
            l_point = cp
        if cp[0] > r_point[0]:
            r_point = cp

    if l_point[0] != r_point[0]:
        for ct in center_list:
            if not _check_point_linear(
                ct[0], ct[1], l_point[0], l_point[1], r_point[0], r_point[1]
            ):
                LP_type = "2"
                break

    y_mean = int(y_sum / len(bb_list))

    if LP_type == "2":
        line_1, line_2 = [], []
        for c in center_list:
            (line_2 if int(c[1]) > y_mean else line_1).append(c)
        plate = ""
        for l1 in sorted(line_1, key=lambda x: x[0]):
            plate += str(l1[2])
        plate += "-"
        for l2 in sorted(line_2, key=lambda x: x[0]):
            plate += str(l2[2])
        return plate

    plate = ""
    for c in sorted(center_list, key=lambda x: x[0]):
        plate += str(c[2])
    return plate
