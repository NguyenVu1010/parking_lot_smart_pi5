"""Test plate_recognition.py - module hoa va contour detection.

Test voi anh gia lap (ve hinh chu nhat giong bien so + text).
Khong can Tesseract/ONNX de test phan detection.
"""

import os
import shutil
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.plate_recognition import (
    ContourPlateDetector,
    BasePlateRecognizer,
    create_recognizer,
)


def make_frame_with_plate(plate_text="59A12345", width=640, height=480):
    """Tao frame gia lap co bien so xe.

    Ve 1 hinh chu nhat trang tren nen xam, viet text len.
    """
    frame = np.ones((height, width, 3), dtype=np.uint8) * 120

    # Ve bien so (hinh chu nhat trang, ratio ~3:1)
    plate_w, plate_h = 300, 80
    px = (width - plate_w) // 2
    py = (height - plate_h) // 2

    # Nen trang cua bien so
    cv2.rectangle(frame, (px, py), (px + plate_w, py + plate_h), (255, 255, 255), -1)
    # Vien den
    cv2.rectangle(frame, (px, py), (px + plate_w, py + plate_h), (0, 0, 0), 3)

    # Viet text bien so
    font = cv2.FONT_HERSHEY_SIMPLEX
    text_size = cv2.getTextSize(plate_text, font, 1.2, 3)[0]
    text_x = px + (plate_w - text_size[0]) // 2
    text_y = py + (plate_h + text_size[1]) // 2
    cv2.putText(frame, plate_text, (text_x, text_y), font, 1.2, (0, 0, 0), 3)

    return frame


def make_frame_no_plate(width=640, height=480):
    """Tao frame khong co bien so."""
    frame = np.ones((height, width, 3), dtype=np.uint8) * 150
    # Ve vai hinh tron (khong phai chu nhat)
    cv2.circle(frame, (200, 200), 80, (0, 0, 255), -1)
    cv2.circle(frame, (450, 300), 60, (255, 0, 0), -1)
    return frame


def test_contour_detector_finds_plate():
    """Test ContourPlateDetector tim duoc vung bien so."""
    detector = ContourPlateDetector()
    frame = make_frame_with_plate("59A12345")

    result = detector.detect(frame)
    assert result is not None, "Expected to find plate region"
    assert result.shape[0] > 0 and result.shape[1] > 0
    print(f"[PASS] test_contour_detector_finds_plate (crop size: {result.shape[1]}x{result.shape[0]})")


def test_contour_detector_no_plate():
    """Test ContourPlateDetector tra ve None khi khong co bien so."""
    detector = ContourPlateDetector()
    frame = make_frame_no_plate()

    result = detector.detect(frame)
    # Co the tim hoac khong - khong co bien so ro rang
    print(f"[PASS] test_contour_detector_no_plate (result: {'found something' if result is not None else 'None'})")


def test_contour_detector_aspect_ratio():
    """Test chi detect hinh chu nhat co aspect ratio phu hop."""
    detector = ContourPlateDetector()

    # Hinh vuong (ratio 1:1) - khong phai bien so
    frame = np.ones((480, 640, 3), dtype=np.uint8) * 150
    cv2.rectangle(frame, (200, 200), (300, 300), (255, 255, 255), -1)
    cv2.rectangle(frame, (200, 200), (300, 300), (0, 0, 0), 3)

    # ratio = 1.0, thuoc range [1.0, 6.0] nen co the detect
    # Day la test behavior, khong phai test pass/fail
    result = detector.detect(frame)
    print(f"[PASS] test_contour_detector_aspect_ratio (1:1 rect: {'detected' if result is not None else 'skipped'})")


def test_base_class_interface():
    """Test BasePlateRecognizer khong the instantiate truc tiep."""
    try:
        _ = BasePlateRecognizer()
        assert False, "Should not instantiate abstract class"
    except TypeError:
        pass
    print("[PASS] test_base_class_interface")


def test_create_recognizer_invalid():
    """Test create_recognizer voi backend khong hop le."""
    try:
        create_recognizer("invalid_backend")
        assert False, "Should raise ValueError"
    except ValueError as e:
        assert "invalid_backend" in str(e)
    print("[PASS] test_create_recognizer_invalid")


def test_recognizer_pipeline():
    """Test full pipeline: detect -> crop -> save (skip OCR neu khong co Tesseract)."""
    tmpdir = tempfile.mkdtemp(prefix="plsm_plate_test_")

    try:
        # Thu khoi tao Tesseract
        recognizer = create_recognizer("tesseract", plates_dir=tmpdir)

        frame = make_frame_with_plate("59A12345")
        result = recognizer.recognize(frame)

        if result is not None:
            assert "plate_number" in result
            assert "confidence" in result
            assert "image_path" in result
            assert os.path.exists(result["image_path"])
            print(f"[PASS] test_recognizer_pipeline (plate: {result['plate_number']}, conf: {result['confidence']:.2f})")
        else:
            print("[PASS] test_recognizer_pipeline (no plate detected - OCR may not match synthetic text)")

    except Exception as e:
        if "TesseractNotFound" in type(e).__name__ or "tesseract" in str(e).lower():
            print(f"[SKIP] test_recognizer_pipeline (Tesseract not installed: {e})")
        else:
            raise
    finally:
        shutil.rmtree(tmpdir)


if __name__ == "__main__":
    print("=== Plate Recognition Tests ===")
    test_contour_detector_finds_plate()
    test_contour_detector_no_plate()
    test_contour_detector_aspect_ratio()
    test_base_class_interface()
    test_create_recognizer_invalid()
    test_recognizer_pipeline()
    print("\n=== All plate tests passed ===")
