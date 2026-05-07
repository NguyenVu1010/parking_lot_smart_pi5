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


def test_detector_update_spots_replaces_config():
    """update_spots: validate + atomic swap, count returned."""
    spots = [{"id": 1, "label": "A1", "x1": 0, "y1": 0, "x2": 100, "y2": 100}]
    det = ParkingDetector(spots, threshold=50)
    assert len(det.spots_config) == 1

    new_spots = [
        {"id": 5, "label": "X5", "x1": 10, "y1": 10, "x2": 50, "y2": 50},
        {"id": 6, "label": "X6", "x1": 60, "y1": 60, "x2": 100, "y2": 100},
    ]
    n = det.update_spots(new_spots)
    assert n == 2
    assert len(det.spots_config) == 2
    assert det.spots_config[0]["label"] == "X5"
    print("[PASS] test_detector_update_spots_replaces_config")


def test_detector_update_spots_validates():
    """update_spots: invalid bbox / dup id / dup label / negative -> ValueError."""
    det = ParkingDetector([], threshold=50)
    bad_cases = [
        # x2 <= x1
        [{"id": 1, "label": "A", "x1": 100, "y1": 0, "x2": 50, "y2": 100}],
        # dup id
        [{"id": 1, "label": "A", "x1": 0, "y1": 0, "x2": 10, "y2": 10},
         {"id": 1, "label": "B", "x1": 20, "y1": 20, "x2": 30, "y2": 30}],
        # dup label
        [{"id": 1, "label": "A", "x1": 0, "y1": 0, "x2": 10, "y2": 10},
         {"id": 2, "label": "A", "x1": 20, "y1": 20, "x2": 30, "y2": 30}],
        # negative coord
        [{"id": 1, "label": "A", "x1": -5, "y1": 0, "x2": 10, "y2": 10}],
        # missing field
        [{"id": 1, "label": "A", "x1": 0, "y1": 0}],
        # not a list
        "not a list",
    ]
    for bad in bad_cases:
        try:
            det.update_spots(bad)
            assert False, f"should reject {bad}"
        except ValueError:
            pass
    print("[PASS] test_detector_update_spots_validates")


def test_detector_update_threshold():
    """update_threshold: int coerce + range check."""
    det = ParkingDetector([], threshold=50)
    assert det.update_threshold(75) == 75
    assert det.threshold == 75
    assert det.update_threshold("100") == 100
    assert det.threshold == 100
    for bad in [-1, "not a num", 999999, None]:
        try:
            det.update_threshold(bad)
            assert False, f"should reject {bad!r}"
        except ValueError:
            pass
    print("[PASS] test_detector_update_threshold")


def test_detector_thread_safe_update_during_detect():
    """update_spots() goi tu thread khac trong khi detect() chay -> no race."""
    import threading
    spots = [{"id": i, "label": f"A{i}", "x1": 0, "y1": 0, "x2": 50, "y2": 50}
             for i in range(1, 11)]
    det = ParkingDetector(spots, threshold=50)
    frame = make_blank_frame(200, 200)

    errors = []
    def detector_thread():
        for _ in range(50):
            try:
                det.detect(frame)
            except Exception as e:
                errors.append(("detect", e))

    def updater_thread():
        for i in range(20):
            new = [{"id": i+1, "label": f"X{i+1}", "x1": 0, "y1": 0, "x2": 30, "y2": 30}]
            try:
                det.update_spots(new)
            except Exception as e:
                errors.append(("update", e))

    ts = [threading.Thread(target=detector_thread) for _ in range(3)]
    ts.append(threading.Thread(target=updater_thread))
    for t in ts: t.start()
    for t in ts: t.join(timeout=5)
    assert not errors, f"race errors: {errors}"
    print("[PASS] test_detector_thread_safe_update_during_detect (3x detect + updater)")


def test_detector_clamps_oob_coords_in_detect():
    """Spot config co coord lon hon frame -> detect() clamp khong crash."""
    spots = [{"id": 1, "label": "A1", "x1": 0, "y1": 0, "x2": 9999, "y2": 9999}]
    det = ParkingDetector(spots, threshold=50)
    frame = make_blank_frame(100, 100)
    results = det.detect(frame)
    assert len(results) == 1
    assert "edge_count" in results[0]
    print("[PASS] test_detector_clamps_oob_coords_in_detect")


def test_detector_polygon_basic():
    """Polygon 4-vertex (slanted) -> detect() chay OK voi mask."""
    spots = [{
        "id": 1, "label": "A1",
        "polygon": [[10, 10], [90, 20], [95, 95], [15, 80]],
    }]
    det = ParkingDetector(spots, threshold=50)
    # Sau load: polygon giu nguyen + bbox auto = (10,10)-(95,95)
    s = det.spots_config[0]
    assert s["polygon"] == [[10, 10], [90, 20], [95, 95], [15, 80]]
    assert s["x1"] == 10 and s["y1"] == 10 and s["x2"] == 95 and s["y2"] == 95

    frame = make_blank_frame(150, 150)
    results = det.detect(frame)
    assert len(results) == 1
    assert results[0]["edge_count"] == 0   # blank -> no edges
    assert not results[0]["is_occupied"]
    print("[PASS] test_detector_polygon_basic")


def test_detector_polygon_triangle():
    """Polygon 3 diem (toi thieu) -> work."""
    spots = [{
        "id": 1, "label": "T1",
        "polygon": [[10, 10], [90, 10], [50, 90]],
    }]
    det = ParkingDetector(spots, threshold=50)
    assert len(det.spots_config[0]["polygon"]) == 3
    frame = make_blank_frame(100, 100)
    results = det.detect(frame)
    assert len(results) == 1
    print("[PASS] test_detector_polygon_triangle")


def test_detector_polygon_rejects_too_few_points():
    """Polygon < 3 diem -> ValueError."""
    det = ParkingDetector([], threshold=50)
    bad_cases = [
        # 2 points
        [{"id": 1, "label": "A", "polygon": [[0, 0], [10, 10]]}],
        # 1 point
        [{"id": 1, "label": "A", "polygon": [[0, 0]]}],
        # 0 points
        [{"id": 1, "label": "A", "polygon": []}],
        # not a list
        [{"id": 1, "label": "A", "polygon": "abc"}],
        # malformed point
        [{"id": 1, "label": "A", "polygon": [[0, 0], [1, 1], "bad"]}],
        # negative coord
        [{"id": 1, "label": "A", "polygon": [[-5, 0], [10, 0], [5, 10]]}],
        # bbox qua nho
        [{"id": 1, "label": "A", "polygon": [[10, 10], [10, 11], [11, 10]]}],
    ]
    for bad in bad_cases:
        try:
            det.update_spots(bad)
            assert False, f"should reject {bad}"
        except ValueError:
            pass
    print("[PASS] test_detector_polygon_rejects_too_few_points")


def test_detector_backward_compat_rect_to_polygon():
    """Spot rect cu (chi co x1/y1/x2/y2) -> auto upgrade thanh 4-vertex polygon."""
    spots = [{"id": 1, "label": "A1", "x1": 10, "y1": 20, "x2": 100, "y2": 80}]
    det = ParkingDetector(spots, threshold=50)
    s = det.spots_config[0]
    # Auto-upgrade: 4 vertex CW tu top-left
    assert s["polygon"] == [[10, 20], [100, 20], [100, 80], [10, 80]]
    assert s["x1"] == 10 and s["x2"] == 100
    print("[PASS] test_detector_backward_compat_rect_to_polygon")


def test_detector_polygon_mask_excludes_outside_edges():
    """Polygon mask: edges ngoai polygon nhung trong bbox -> KHONG dem."""
    # Triangle polygon: top-left only. Frame co edge o goc duoi-phai (ngoai polygon).
    spots = [{
        "id": 1, "label": "T",
        "polygon": [[0, 0], [50, 0], [0, 50]],   # tam giac chiem 1/2 tren-trai
    }]
    det = ParkingDetector(spots, threshold=10)
    frame = make_blank_frame(100, 100)
    # Ve duong day o goc duoi-phai (60-90, 60-90) - NGOAI polygon, trong bbox
    cv2.rectangle(frame, (60, 60), (95, 95), (0, 0, 0), 2)
    cv2.line(frame, (60, 60), (95, 95), (0, 0, 0), 2)
    results = det.detect(frame)
    # Polygon mask phai loai bo edge ngoai polygon -> edge_count thap
    assert results[0]["edge_count"] < 10, \
        f"Polygon mask khong loai bo edge ngoai polygon: edge_count={results[0]['edge_count']}"
    print(f"[PASS] test_detector_polygon_mask_excludes_outside_edges (edge_count={results[0]['edge_count']})")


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

    print("\n=== Live Reload (update_spots / update_threshold) ===")
    test_detector_update_spots_replaces_config()
    test_detector_update_spots_validates()
    test_detector_update_threshold()
    test_detector_thread_safe_update_during_detect()
    test_detector_clamps_oob_coords_in_detect()

    print("\n=== Polygon support ===")
    test_detector_polygon_basic()
    test_detector_polygon_triangle()
    test_detector_polygon_rejects_too_few_points()
    test_detector_backward_compat_rect_to_polygon()
    test_detector_polygon_mask_excludes_outside_edges()

    print("\n=== All detection tests passed ===")
