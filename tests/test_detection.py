"""Test direction_detector.py va parking_detector.py voi synthetic frames."""

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.direction_detector import MOG2DirectionDetector as DirectionDetector
from modules.parking_detector import EdgeParkingDetector as ParkingDetector


def make_blank_frame(width=640, height=480):
    """Tao frame trang."""
    return np.ones((height, width, 3), dtype=np.uint8) * 200


def draw_vehicle(frame, cx, cy, size=60):
    """Ve hinh chu nhat gia lap xe tren frame."""
    out = frame.copy()
    cv2.rectangle(out, (cx - size, cy - size), (cx + size, cy + size), (0, 0, 0), -1)
    return out


def test_direction_in():
    """Test phat hien xe VAO: cat line A truoc, roi line B."""
    detector = DirectionDetector(line_a_y=150, line_b_y=350, min_contour_area=500)
    blank = make_blank_frame()

    # Warm up background subtractor voi 30 blank frames
    for _ in range(30):
        detector.detect(blank)

    # Di chuyen xe tu tren xuong (Y: 100 -> 400)
    result = None
    for y in range(100, 420, 10):
        frame = draw_vehicle(blank, 320, y, size=40)
        r = detector.detect(frame)
        if r is not None:
            result = r

    assert result == "IN", f"Expected IN, got {result}"
    print("[PASS] test_direction_in")


def test_direction_out():
    """Test phat hien xe RA: cat line B truoc, roi line A."""
    detector = DirectionDetector(line_a_y=150, line_b_y=350, min_contour_area=500)
    blank = make_blank_frame()

    for _ in range(30):
        detector.detect(blank)

    # Di chuyen xe tu duoi len (Y: 400 -> 100)
    result = None
    for y in range(400, 80, -10):
        frame = draw_vehicle(blank, 320, y, size=40)
        r = detector.detect(frame)
        if r is not None:
            result = r

    assert result == "OUT", f"Expected OUT, got {result}"
    print("[PASS] test_direction_out")


def test_direction_no_motion():
    """Test khong co xe di chuyen."""
    detector = DirectionDetector(line_a_y=150, line_b_y=350, min_contour_area=500)
    blank = make_blank_frame()

    for _ in range(50):
        result = detector.detect(blank)

    assert result is None
    print("[PASS] test_direction_no_motion")


def test_direction_reset():
    """Test reset tracking state."""
    detector = DirectionDetector()
    blank = make_blank_frame()

    for _ in range(10):
        detector.detect(blank)

    detector.reset()
    assert len(detector._tracked_objects) == 0
    print("[PASS] test_direction_reset")


def test_parking_all_free():
    """Test tat ca cho do trong (frame trang, khong co edge)."""
    spots = [
        {"id": 1, "label": "A1", "x1": 10, "y1": 10, "x2": 150, "y2": 150},
        {"id": 2, "label": "A2", "x1": 160, "y1": 10, "x2": 300, "y2": 150},
        {"id": 3, "label": "A3", "x1": 310, "y1": 10, "x2": 450, "y2": 150},
    ]
    detector = ParkingDetector(spots_config=spots, threshold=50)

    # Frame trang = khong co edge = tat ca trong
    frame = make_blank_frame()
    results = detector.detect(frame)

    assert len(results) == 3
    assert all(not r["is_occupied"] for r in results)
    assert ParkingDetector.count_free(results) == 3
    print("[PASS] test_parking_all_free")


def test_parking_some_occupied():
    """Test mot so cho co xe (ve hinh phuc tap de tao edge)."""
    spots = [
        {"id": 1, "label": "A1", "x1": 10, "y1": 10, "x2": 200, "y2": 200},
        {"id": 2, "label": "A2", "x1": 210, "y1": 10, "x2": 400, "y2": 200},
        {"id": 3, "label": "A3", "x1": 410, "y1": 10, "x2": 600, "y2": 200},
    ]
    detector = ParkingDetector(spots_config=spots, threshold=50)

    frame = make_blank_frame()

    # Ve "xe" vao cho A1 va A3 (nhieu edge)
    cv2.rectangle(frame, (30, 30), (180, 180), (0, 0, 0), 2)
    cv2.rectangle(frame, (50, 50), (160, 160), (50, 50, 50), 2)
    cv2.line(frame, (30, 30), (180, 180), (0, 0, 0), 2)
    cv2.line(frame, (180, 30), (30, 180), (0, 0, 0), 2)

    cv2.rectangle(frame, (430, 30), (580, 180), (0, 0, 0), 2)
    cv2.rectangle(frame, (450, 50), (560, 160), (50, 50, 50), 2)
    cv2.line(frame, (430, 30), (580, 180), (0, 0, 0), 2)

    results = detector.detect(frame)

    occupied = [r for r in results if r["is_occupied"]]
    free = [r for r in results if not r["is_occupied"]]

    assert len(occupied) >= 1, f"Expected at least 1 occupied, got {len(occupied)}"
    assert ParkingDetector.count_free(results) >= 1
    print(f"[PASS] test_parking_some_occupied (occupied: {len(occupied)}, free: {len(free)})")


def test_parking_count_free():
    """Test count_free static method."""
    results = [
        {"id": 1, "label": "A1", "is_occupied": True},
        {"id": 2, "label": "A2", "is_occupied": False},
        {"id": 3, "label": "A3", "is_occupied": False},
        {"id": 4, "label": "B1", "is_occupied": True},
    ]
    assert ParkingDetector.count_free(results) == 2
    print("[PASS] test_parking_count_free")


if __name__ == "__main__":
    print("=== Direction Detector Tests ===")
    test_direction_in()
    test_direction_out()
    test_direction_no_motion()
    test_direction_reset()

    print("\n=== Parking Detector Tests ===")
    test_parking_all_free()
    test_parking_some_occupied()
    test_parking_count_free()

    print("\n=== All detection tests passed ===")
