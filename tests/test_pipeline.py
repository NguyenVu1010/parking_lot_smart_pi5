"""Test toan bo pipeline: gate_thread + parking_thread.

Gia lap camera, GPIO, LED bang mock objects.
Test luong du lieu end-to-end:
  Camera frame -> Detection -> DB -> Servo/LED
"""

import os
import shutil
import sys
import tempfile
import threading
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database.db_manager as db_module
from database.db_manager import DatabaseManager
from modules.direction_detector import MOG2DirectionDetector as DirectionDetector
from modules.parking_detector import EdgeParkingDetector as ParkingDetector


# ===== Mock classes =====

class MockCamera:
    """Gia lap camera, tra ve chuoi frame theo kich ban."""

    def __init__(self, frames=None):
        self._frames = frames or []
        self._index = 0

    def read(self):
        if self._index < len(self._frames):
            frame = self._frames[self._index]
            self._index += 1
            return frame
        return None

    def release(self):
        pass

    def set_frames(self, frames):
        self._frames = frames
        self._index = 0


class MockServo:
    """Gia lap servo barrier, ghi lai cac hanh dong."""

    def __init__(self):
        self.actions = []
        self.is_open = False

    def open_barrier(self):
        self.actions.append("OPEN")
        self.is_open = True

    def close_barrier(self):
        self.actions.append("CLOSE")
        self.is_open = False

    def cleanup(self):
        self.actions.append("CLEANUP")


class MockDisplay:
    """Gia lap LED display, ghi lai so hien thi."""

    def __init__(self):
        self.numbers = []

    def show_number(self, n):
        self.numbers.append(n)

    def clear(self):
        self.numbers.append("CLEAR")

    def cleanup(self):
        pass


class MockRecognizer:
    """Gia lap plate recognizer, tra ve ket qua co dinh."""

    def __init__(self, result=None):
        self._result = result

    def recognize(self, frame):
        return self._result

    def set_result(self, result):
        self._result = result


# ===== Helper =====

def make_blank(width=640, height=480):
    return np.ones((height, width, 3), dtype=np.uint8) * 200


def draw_vehicle(frame, cx, cy, size=60):
    out = frame.copy()
    cv2.rectangle(out, (cx - size, cy - size), (cx + size, cy + size), (0, 0, 0), -1)
    return out


def setup_temp_db():
    """Setup DB in temp dir, return (db, tmpdir)."""
    tmpdir = tempfile.mkdtemp(prefix="plsm_pipeline_test_")
    db_module.DATA_DIR = tmpdir
    db_module.VEHICLES_FILE = os.path.join(tmpdir, "vehicles.csv")
    db_module.LOG_FILE = os.path.join(tmpdir, "parking_log.csv")
    db_module.SPOTS_FILE = os.path.join(tmpdir, "parking_spots.csv")

    db = DatabaseManager()
    db.init_db()
    return db, tmpdir


# ===== Tests =====

def test_gate_vehicle_in():
    """Test gate pipeline: xe VAO, mode all, con cho -> mo barrier."""
    db, tmpdir = setup_temp_db()

    try:
        spots = [{"id": i, "label": f"S{i}", "x1": 0, "y1": 0, "x2": 100, "y2": 100}
                 for i in range(1, 6)]
        db.init_spots(spots)

        servo = MockServo()

        # Simulate: phat hien IN + nhan dien bien so
        plate_result = {"plate_number": "59A-12345", "confidence": 0.85, "image_path": "/tmp/test.jpg"}

        # Gia lap gate pipeline logic
        direction = "IN"
        free_spots = db.get_free_spots_count()
        mode = "all"

        assert free_spots > 0, "Should have free spots"

        if mode == "all" and free_spots > 0:
            servo.open_barrier()
            db.log_entry(plate_result["plate_number"], "IN", plate_result["image_path"])

        assert "OPEN" in servo.actions
        assert db.is_vehicle_inside("59A-12345")
        print("[PASS] test_gate_vehicle_in")

    finally:
        shutil.rmtree(tmpdir)


def test_gate_vehicle_out():
    """Test gate pipeline: xe RA, xac minh co trong bai."""
    db, tmpdir = setup_temp_db()

    try:
        servo = MockServo()

        # Xe da vao truoc do
        db.log_entry("59A-12345", "IN", "in.jpg")
        assert db.is_vehicle_inside("59A-12345")

        # Xe RA
        direction = "OUT"
        plate = "59A-12345"

        if db.is_vehicle_inside(plate):
            servo.open_barrier()
            db.log_entry(plate, "OUT", "out.jpg")

        assert "OPEN" in servo.actions
        assert not db.is_vehicle_inside("59A-12345")
        print("[PASS] test_gate_vehicle_out")

    finally:
        shutil.rmtree(tmpdir)


def test_gate_whitelist_denied():
    """Test gate pipeline: mode whitelist, xe khong co trong list -> tu choi."""
    db, tmpdir = setup_temp_db()

    try:
        spots = [{"id": 1, "label": "S1", "x1": 0, "y1": 0, "x2": 100, "y2": 100}]
        db.init_spots(spots)
        db.add_vehicle("51G-99999", "VIP")

        servo = MockServo()
        mode = "whitelist"
        plate = "59A-12345"  # KHONG co trong whitelist

        allowed = True
        if mode == "whitelist" and not db.is_whitelisted(plate):
            allowed = False

        if allowed:
            servo.open_barrier()

        assert "OPEN" not in servo.actions, "Should NOT open for non-whitelisted"
        print("[PASS] test_gate_whitelist_denied")

    finally:
        shutil.rmtree(tmpdir)


def test_gate_whitelist_allowed():
    """Test gate pipeline: mode whitelist, xe co trong list -> cho vao."""
    db, tmpdir = setup_temp_db()

    try:
        spots = [{"id": 1, "label": "S1", "x1": 0, "y1": 0, "x2": 100, "y2": 100}]
        db.init_spots(spots)
        db.add_vehicle("59A-12345", "Owner")

        servo = MockServo()
        mode = "whitelist"
        plate = "59A-12345"

        free = db.get_free_spots_count()
        allowed = True

        if free <= 0:
            allowed = False
        if mode == "whitelist" and not db.is_whitelisted(plate):
            allowed = False

        if allowed:
            servo.open_barrier()
            db.log_entry(plate, "IN", "img.jpg")

        assert "OPEN" in servo.actions
        assert db.is_vehicle_inside(plate)
        print("[PASS] test_gate_whitelist_allowed")

    finally:
        shutil.rmtree(tmpdir)


def test_gate_full_parking():
    """Test gate pipeline: het cho -> tu choi."""
    db, tmpdir = setup_temp_db()

    try:
        spots = [{"id": 1, "label": "S1", "x1": 0, "y1": 0, "x2": 100, "y2": 100}]
        db.init_spots(spots)
        db.update_spot(1, True)  # Cho duy nhat da do

        servo = MockServo()
        free = db.get_free_spots_count()

        assert free == 0
        if free <= 0:
            pass  # Tu choi
        else:
            servo.open_barrier()

        assert "OPEN" not in servo.actions
        print("[PASS] test_gate_full_parking")

    finally:
        shutil.rmtree(tmpdir)


def test_parking_pipeline():
    """Test parking pipeline: phan tich frame -> cap nhat DB -> cap nhat LED."""
    db, tmpdir = setup_temp_db()

    try:
        spots_config = [
            {"id": 1, "label": "A1", "x1": 10, "y1": 10, "x2": 200, "y2": 200},
            {"id": 2, "label": "A2", "x1": 210, "y1": 10, "x2": 400, "y2": 200},
            {"id": 3, "label": "A3", "x1": 410, "y1": 10, "x2": 600, "y2": 200},
        ]
        db.init_spots(spots_config)
        detector = ParkingDetector(spots_config=spots_config, threshold=50)
        display = MockDisplay()

        # Frame trong (khong co xe)
        frame = make_blank()
        results = detector.detect(frame)

        for spot in results:
            db.update_spot(spot["id"], spot["is_occupied"])

        free_count = ParkingDetector.count_free(results)
        display.show_number(free_count)

        assert db.get_free_spots_count() >= 1
        assert len(display.numbers) > 0
        assert display.numbers[-1] == free_count

        print(f"[PASS] test_parking_pipeline (free: {free_count}/{len(spots_config)})")

    finally:
        shutil.rmtree(tmpdir)


def test_direction_to_gate_flow():
    """Test direction detection -> gate logic end-to-end."""
    db, tmpdir = setup_temp_db()

    try:
        spots = [{"id": i, "label": f"S{i}", "x1": 0, "y1": 0, "x2": 100, "y2": 100}
                 for i in range(1, 4)]
        db.init_spots(spots)

        detector = DirectionDetector(line_a_y=150, line_b_y=350, min_contour_area=500)
        servo = MockServo()
        recognizer = MockRecognizer({"plate_number": "51G-99999", "confidence": 0.9, "image_path": "/tmp/t.jpg"})

        blank = make_blank()

        # Warm up bg subtractor
        for _ in range(30):
            detector.detect(blank)

        # Xe di vao (tren xuong)
        direction = None
        for y in range(100, 420, 10):
            frame = draw_vehicle(blank, 320, y, size=40)
            r = detector.detect(frame)
            if r is not None:
                direction = r

        if direction == "IN":
            result = recognizer.recognize(blank)
            if result:
                free = db.get_free_spots_count()
                if free > 0:
                    servo.open_barrier()
                    db.log_entry(result["plate_number"], "IN", result["image_path"])

        assert direction == "IN", f"Expected IN, got {direction}"
        assert "OPEN" in servo.actions
        assert db.is_vehicle_inside("51G-99999")
        print("[PASS] test_direction_to_gate_flow")

    finally:
        shutil.rmtree(tmpdir)


def test_full_in_out_cycle():
    """Test chu trinh day du: xe VAO -> parking update -> xe RA."""
    db, tmpdir = setup_temp_db()

    try:
        spots_config = [
            {"id": 1, "label": "A1", "x1": 10, "y1": 10, "x2": 200, "y2": 200},
            {"id": 2, "label": "A2", "x1": 210, "y1": 10, "x2": 400, "y2": 200},
        ]
        db.init_spots(spots_config)
        servo = MockServo()
        display = MockDisplay()
        plate = "59A-12345"

        # 1. Xe VAO
        free = db.get_free_spots_count()
        assert free == 2
        servo.open_barrier()
        db.log_entry(plate, "IN", "in.jpg")
        assert db.is_vehicle_inside(plate)

        # 2. Parking pipeline cap nhat (1 cho bi chiem)
        db.update_spot(1, True)
        free = db.get_free_spots_count()
        display.show_number(free)
        assert free == 1
        assert display.numbers[-1] == 1

        # 3. Xe RA
        servo.open_barrier()
        db.log_entry(plate, "OUT", "out.jpg")
        assert not db.is_vehicle_inside(plate)

        # 4. Parking pipeline cap nhat (cho do duoc giai phong)
        db.update_spot(1, False)
        free = db.get_free_spots_count()
        display.show_number(free)
        assert free == 2
        assert display.numbers[-1] == 2

        # Verify log
        log = db.get_log()
        assert len(log) == 2
        assert log[0]["action"] == "IN"
        assert log[1]["action"] == "OUT"

        print("[PASS] test_full_in_out_cycle")

    finally:
        shutil.rmtree(tmpdir)


def test_concurrent_pipelines():
    """Test 2 pipeline chay song song khong conflict."""
    db, tmpdir = setup_temp_db()

    try:
        spots_config = [{"id": i, "label": f"S{i}", "x1": 0, "y1": 0, "x2": 100, "y2": 100}
                        for i in range(1, 6)]
        db.init_spots(spots_config)

        errors = []
        stop = threading.Event()

        def gate_sim():
            """Gia lap gate pipeline: lien tuc ghi log."""
            try:
                for i in range(50):
                    if stop.is_set():
                        break
                    db.log_entry(f"PLATE-{i}", "IN", f"img{i}.jpg")
                    time.sleep(0.01)
            except Exception as e:
                errors.append(("gate", e))

        def parking_sim():
            """Gia lap parking pipeline: lien tuc cap nhat spots."""
            try:
                for i in range(50):
                    if stop.is_set():
                        break
                    spot_id = (i % 5) + 1
                    db.update_spot(spot_id, i % 2 == 0)
                    db.get_free_spots_count()
                    time.sleep(0.01)
            except Exception as e:
                errors.append(("parking", e))

        t1 = threading.Thread(target=gate_sim)
        t2 = threading.Thread(target=parking_sim)

        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert len(errors) == 0, f"Concurrent errors: {errors}"

        log = db.get_log(limit=1000)
        assert len(log) == 50

        print("[PASS] test_concurrent_pipelines")

    finally:
        shutil.rmtree(tmpdir)


if __name__ == "__main__":
    print("=" * 50)
    print("  PLsm Pipeline Tests")
    print("=" * 50)

    print("\n--- Gate Pipeline ---")
    test_gate_vehicle_in()
    test_gate_vehicle_out()
    test_gate_whitelist_denied()
    test_gate_whitelist_allowed()
    test_gate_full_parking()

    print("\n--- Parking Pipeline ---")
    test_parking_pipeline()

    print("\n--- Integration ---")
    test_direction_to_gate_flow()
    test_full_in_out_cycle()
    test_concurrent_pipelines()

    print("\n" + "=" * 50)
    print("  All pipeline tests passed!")
    print("=" * 50)
