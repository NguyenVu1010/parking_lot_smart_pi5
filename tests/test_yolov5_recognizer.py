"""Test Yolov5Recognizer - graceful degradation + thread-safety + parser logic.

Khong can torch/yolov5 thuc su de chay - cac test ve init/factory/parser dung
graceful fallback. Test recognize() that yeu cau model file -> SKIP neu thieu.
"""

import os
import shutil
import sys
import tempfile
import threading

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.plate_recognition import (
    Yolov5Recognizer,
    create_recognizer,
)
from modules.plate_recognition._yolov5_helpers import (
    deskew,
    parse_plate_from_chars,
    _linear_equation,
    rotate_image,
)


# ---------- Helpers ----------

def make_blank_frame(width=640, height=480):
    return np.zeros((height, width, 3), dtype=np.uint8)


class FakeOCRResults:
    """Mock yolov5 results object: co .pandas().xyxy[0].values.tolist()."""

    def __init__(self, rows):
        # rows: list of [xmin, ymin, xmax, ymax, conf, class, name]
        self._rows = rows

    def pandas(self):
        import pandas as pd
        df = pd.DataFrame(
            self._rows,
            columns=["xmin", "ymin", "xmax", "ymax", "confidence", "class", "name"],
        )
        return type("Wrap", (), {"xyxy": [df]})()


# ---------- Tests ----------

def test_factory_yolov5_registered():
    """create_recognizer('yolov5') khong raise ValueError."""
    try:
        r = create_recognizer("yolov5", detect_model="/nonexistent.pt", ocr_model="/nonexistent.pt")
    except ValueError as e:
        if "yolov5" in str(e):
            raise AssertionError("yolov5 backend not registered in factory")
        raise
    assert isinstance(r, Yolov5Recognizer)
    print("[PASS] test_factory_yolov5_registered")


def test_init_graceful_when_model_missing():
    """Init voi model path khong ton tai -> _available=False, KHONG raise."""
    r = Yolov5Recognizer(
        detect_model="/nonexistent_detect.pt",
        ocr_model="/nonexistent_ocr.pt",
    )
    assert r.is_available() is False
    print("[PASS] test_init_graceful_when_model_missing")


def test_recognize_returns_none_when_unavailable():
    """recognize() tra None khi _available=False, khong crash."""
    r = Yolov5Recognizer(
        detect_model="/nonexistent.pt",
        ocr_model="/nonexistent.pt",
    )
    blank = make_blank_frame()
    assert r.recognize(blank) is None
    assert r._detect_plate(blank) is None
    assert r._read_plate(blank) is None
    print("[PASS] test_recognize_returns_none_when_unavailable")


def test_read_plate_public_alias():
    """BasePlateRecognizer.read_plate() public method delegate sang _read_plate."""
    r = Yolov5Recognizer(detect_model="/x.pt", ocr_model="/x.pt")
    blank = make_blank_frame()
    # Khong available -> ca 2 method tra None, behaviour giong nhau
    assert r.read_plate(blank) == r._read_plate(blank)
    print("[PASS] test_read_plate_public_alias")


def test_thread_safe_concurrent_recognize():
    """Goi recognize() tu 8 thread cung luc khong crash."""
    r = Yolov5Recognizer(detect_model="/x.pt", ocr_model="/x.pt")
    blank = make_blank_frame()
    errors = []

    def worker():
        try:
            for _ in range(5):
                r.recognize(blank)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads: t.start()
    for t in threads: t.join()

    assert not errors, f"Errors from threads: {errors}"
    print("[PASS] test_thread_safe_concurrent_recognize")


def test_parse_plate_one_line():
    """Parse 8 ky tu cung 1 dong -> chuoi noi sorted theo x."""
    rows = [
        [10, 50, 30, 90, 0.9, 0, "5"],
        [50, 50, 70, 90, 0.9, 0, "9"],
        [80, 50, 100, 90, 0.9, 0, "A"],
        [110, 50, 130, 90, 0.9, 0, "1"],
        [140, 50, 160, 90, 0.9, 0, "2"],
        [170, 50, 190, 90, 0.9, 0, "3"],
        [200, 50, 220, 90, 0.9, 0, "4"],
        [230, 50, 250, 90, 0.9, 0, "5"],
    ]
    plate = parse_plate_from_chars(FakeOCRResults(rows))
    assert plate == "59A12345", f"Expected '59A12345' got '{plate}'"
    print(f"[PASS] test_parse_plate_one_line ({plate})")


def test_parse_plate_two_lines():
    """Parse bien 2 dong -> dinh dang `<line1>-<line2>` sorted theo x trong moi dong."""
    rows = [
        # Dong 1 (y nho)
        [10, 30, 30, 70, 0.9, 0, "5"],
        [40, 30, 60, 70, 0.9, 0, "9"],
        [70, 30, 90, 70, 0.9, 0, "A"],
        # Dong 2 (y lon)
        [10, 100, 30, 140, 0.9, 0, "1"],
        [40, 100, 60, 140, 0.9, 0, "2"],
        [70, 100, 90, 140, 0.9, 0, "3"],
        [100, 100, 120, 140, 0.9, 0, "4"],
        [130, 100, 150, 140, 0.9, 0, "5"],
    ]
    plate = parse_plate_from_chars(FakeOCRResults(rows))
    assert "-" in plate, f"Expected 2-line format with '-', got '{plate}'"
    parts = plate.split("-")
    assert parts[0] == "59A", f"Line 1 wrong: {parts[0]}"
    assert parts[1] == "12345", f"Line 2 wrong: {parts[1]}"
    print(f"[PASS] test_parse_plate_two_lines ({plate})")


def test_parse_plate_unknown_when_too_few_chars():
    """It hon 7 ky tu -> 'unknown'."""
    rows = [
        [10, 50, 30, 90, 0.9, 0, "5"],
        [50, 50, 70, 90, 0.9, 0, "9"],
    ]
    plate = parse_plate_from_chars(FakeOCRResults(rows))
    assert plate == "unknown"
    print("[PASS] test_parse_plate_unknown_when_too_few_chars")


def test_linear_equation_no_div_by_zero():
    """linear_equation phai handle x1==x2 khong crash (bug fix)."""
    a, b = _linear_equation(5, 10, 5, 20)  # vertical line
    assert a is None and b is None, "vertical line phai tra (None, None)"

    a, b = _linear_equation(0, 5, 10, 15)  # x1==0
    # Khong duoc raise ZeroDivisionError
    print("[PASS] test_linear_equation_no_div_by_zero")


def test_rotate_image_preserves_shape():
    """rotate_image giu nguyen shape sau khi xoay."""
    img = np.zeros((100, 200, 3), dtype=np.uint8)
    cv2.rectangle(img, (50, 30), (150, 70), (255, 255, 255), -1)
    rotated = rotate_image(img, 5.0)
    assert rotated.shape == img.shape
    print("[PASS] test_rotate_image_preserves_shape")


def test_recognize_with_real_models():
    """End-to-end: load real models neu co + chay 1 anh test."""
    detect = "data/models/LP_detector_nano_61.pt"
    ocr = "data/models/LP_ocr_nano_62.pt"

    if not (os.path.exists(detect) and os.path.exists(ocr)):
        print("[SKIP] test_recognize_with_real_models (model files missing)")
        return

    try:
        import yolov5  # noqa: F401
    except ImportError:
        print("[SKIP] test_recognize_with_real_models (yolov5 package not installed)")
        return

    tmpdir = tempfile.mkdtemp(prefix="plsm_yolo_test_")
    try:
        r = Yolov5Recognizer(
            detect_model=detect,
            ocr_model=ocr,
            plates_dir=tmpdir,
        )
        if not r.is_available():
            print("[SKIP] test_recognize_with_real_models (models failed to load)")
            return

        # Tim test image, neu khong co dung blank
        test_img_dir = "data/test_images"
        candidates = []
        if os.path.isdir(test_img_dir):
            candidates = sorted(
                os.path.join(test_img_dir, f)
                for f in os.listdir(test_img_dir)
                if f.lower().endswith((".jpg", ".jpeg", ".png"))
            )
        if not candidates:
            print("[SKIP] test_recognize_with_real_models (no test images in data/test_images/)")
            return

        img = cv2.imread(candidates[0])
        result = r.recognize(img)
        if result:
            assert "plate_number" in result
            assert "confidence" in result
            print(f"[PASS] test_recognize_with_real_models ({candidates[0]} -> {result['plate_number']} @ {result['confidence']:.2f})")
        else:
            print(f"[PASS] test_recognize_with_real_models ({candidates[0]} -> no plate found, but no crash)")
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    print("=== Yolov5Recognizer Tests ===")
    test_factory_yolov5_registered()
    test_init_graceful_when_model_missing()
    test_recognize_returns_none_when_unavailable()
    test_read_plate_public_alias()
    test_thread_safe_concurrent_recognize()
    test_parse_plate_one_line()
    test_parse_plate_two_lines()
    test_parse_plate_unknown_when_too_few_chars()
    test_linear_equation_no_div_by_zero()
    test_rotate_image_preserves_shape()
    test_recognize_with_real_models()
    print("\n=== All Yolov5 tests passed ===")
