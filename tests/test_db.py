"""Test database/db_manager.py - CSV CRUD operations."""

import os
import shutil
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database.db_manager as db_module
from database.db_manager import DatabaseManager


def test_in_temp_dir(func):
    """Decorator: chay test trong thu muc tam."""
    def wrapper():
        tmpdir = tempfile.mkdtemp(prefix="plsm_test_")
        # Doi DATA_DIR sang tmpdir
        orig_data_dir = db_module.DATA_DIR
        orig_vehicles = db_module.VEHICLES_FILE
        orig_log = db_module.LOG_FILE
        orig_spots = db_module.SPOTS_FILE

        db_module.DATA_DIR = tmpdir
        db_module.VEHICLES_FILE = os.path.join(tmpdir, "vehicles.csv")
        db_module.LOG_FILE = os.path.join(tmpdir, "parking_log.csv")
        db_module.SPOTS_FILE = os.path.join(tmpdir, "parking_spots.csv")

        try:
            func()
        finally:
            db_module.DATA_DIR = orig_data_dir
            db_module.VEHICLES_FILE = orig_vehicles
            db_module.LOG_FILE = orig_log
            db_module.SPOTS_FILE = orig_spots
            shutil.rmtree(tmpdir)
    return wrapper


@test_in_temp_dir
def test_init_db():
    db = DatabaseManager()
    db.init_db()
    assert os.path.exists(db_module.VEHICLES_FILE)
    assert os.path.exists(db_module.LOG_FILE)
    assert os.path.exists(db_module.SPOTS_FILE)
    print("[PASS] test_init_db")


@test_in_temp_dir
def test_vehicles_crud():
    db = DatabaseManager()
    db.init_db()

    # Add
    assert db.add_vehicle("59A-12345", "Nguyen Van A") is True
    assert db.add_vehicle("51G-67890", "Tran Van B") is True
    # Duplicate
    assert db.add_vehicle("59A-12345", "Duplicate") is False

    # Check whitelist
    assert db.is_whitelisted("59A-12345") is True
    assert db.is_whitelisted("99X-99999") is False

    # List
    vehicles = db.get_all_vehicles()
    assert len(vehicles) == 2

    # Remove
    assert db.remove_vehicle("59A-12345") is True
    assert db.remove_vehicle("99X-99999") is False
    assert db.is_whitelisted("59A-12345") is False
    assert len(db.get_all_vehicles()) == 1

    print("[PASS] test_vehicles_crud")


@test_in_temp_dir
def test_parking_log():
    db = DatabaseManager()
    db.init_db()

    # Log entry
    assert db.log_entry("59A-12345", "IN", "img1.jpg") is True
    assert db.log_entry("51G-67890", "IN", "img2.jpg") is True
    assert db.log_entry("INVALID", "MAYBE", "") is False  # invalid action

    # Active vehicles
    active = db.get_active_vehicles()
    assert len(active) == 2
    assert db.is_vehicle_inside("59A-12345") is True

    # Log OUT
    db.log_entry("59A-12345", "OUT", "img3.jpg")
    active = db.get_active_vehicles()
    assert len(active) == 1
    assert db.is_vehicle_inside("59A-12345") is False
    assert db.is_vehicle_inside("51G-67890") is True

    # Get log
    log = db.get_log()
    assert len(log) == 3

    print("[PASS] test_parking_log")


@test_in_temp_dir
def test_parking_spots():
    db = DatabaseManager()
    db.init_db()

    spots = [
        {"id": 1, "label": "A1", "x1": 0, "y1": 0, "x2": 100, "y2": 100},
        {"id": 2, "label": "A2", "x1": 100, "y1": 0, "x2": 200, "y2": 100},
        {"id": 3, "label": "A3", "x1": 200, "y1": 0, "x2": 300, "y2": 100},
    ]
    db.init_spots(spots)

    assert db.get_free_spots_count() == 3

    db.update_spot(1, True)
    assert db.get_free_spots_count() == 2

    db.update_spot(2, True)
    assert db.get_free_spots_count() == 1

    db.update_spot(1, False)
    assert db.get_free_spots_count() == 2

    all_spots = db.get_all_spots()
    assert len(all_spots) == 3

    print("[PASS] test_parking_spots")


@test_in_temp_dir
def test_thread_safety():
    """Test doc/ghi CSV tu nhieu thread dong thoi."""
    db = DatabaseManager()
    db.init_db()

    spots = [{"id": i, "label": f"S{i}", "x1": 0, "y1": 0, "x2": 100, "y2": 100}
             for i in range(10)]
    db.init_spots(spots)

    errors = []

    def writer_log(plate_id):
        try:
            for j in range(20):
                db.log_entry(f"PLATE-{plate_id}-{j}", "IN", "")
        except Exception as e:
            errors.append(e)

    def writer_spots():
        try:
            for j in range(20):
                db.update_spot((j % 10) + 1, j % 2 == 0)
        except Exception as e:
            errors.append(e)

    threads = []
    for i in range(5):
        threads.append(threading.Thread(target=writer_log, args=(i,)))
    threads.append(threading.Thread(target=writer_spots))

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(errors) == 0, f"Thread errors: {errors}"

    log = db.get_log(limit=1000)
    assert len(log) == 100  # 5 threads x 20 entries

    print("[PASS] test_thread_safety")


if __name__ == "__main__":
    test_init_db()
    test_vehicles_crud()
    test_parking_log()
    test_parking_spots()
    test_thread_safety()
    print("\n=== All DB tests passed ===")
