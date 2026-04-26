"""Test DB clear methods + RetentionScheduler."""

import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import database.db_manager as dbm
from database.db_manager import DatabaseManager
from database.retention import RetentionScheduler


def _setup_tmp_db():
    tmpdir = tempfile.mkdtemp(prefix="plsm_retention_")
    dbm.DATA_DIR = tmpdir
    dbm.VEHICLES_FILE = os.path.join(tmpdir, "vehicles.csv")
    dbm.LOG_FILE = os.path.join(tmpdir, "parking_log.csv")
    dbm.SPOTS_FILE = os.path.join(tmpdir, "parking_spots.csv")
    db = DatabaseManager()
    db.init_db()
    return db, tmpdir


def test_clear_log_full():
    """clear_log() voi older_than_days=None xoa SACH log."""
    db, tmpdir = _setup_tmp_db()
    try:
        db.log_entry("X1", "IN", "")
        db.log_entry("X2", "IN", "")
        db.log_entry("X3", "OUT", "")
        assert len(db.get_log(limit=99)) == 3

        removed = db.clear_log(older_than_days=None)
        assert removed == 3
        assert len(db.get_log(limit=99)) == 0
        print("[PASS] test_clear_log_full")
    finally:
        shutil.rmtree(tmpdir)


def test_clear_log_older_than_days():
    """clear_log voi older_than_days=N chi xoa entries cu hon."""
    db, tmpdir = _setup_tmp_db()
    try:
        # 3 entries: 2 cu (45 ngay), 1 moi (now)
        old_ts = (datetime.now() - timedelta(days=45)).strftime("%Y-%m-%d %H:%M:%S")
        new_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(dbm.LOG_FILE, "a") as f:
            f.write(f"OLD1,IN,,{old_ts}\n")
            f.write(f"OLD2,OUT,,{old_ts}\n")
            f.write(f"NEW1,IN,,{new_ts}\n")

        removed = db.clear_log(older_than_days=30)
        assert removed == 2, f"expected 2 removed, got {removed}"
        rows = db.get_log(limit=99)
        assert len(rows) == 1
        assert rows[0]["plate_number"] == "NEW1"
        print("[PASS] test_clear_log_older_than_days")
    finally:
        shutil.rmtree(tmpdir)


def test_clear_log_keeps_invalid_timestamp():
    """Row co timestamp invalid -> giu lai (safe default)."""
    db, tmpdir = _setup_tmp_db()
    try:
        with open(dbm.LOG_FILE, "a") as f:
            f.write("BAD,IN,,not-a-date\n")
        removed = db.clear_log(older_than_days=30)
        assert removed == 0
        assert len(db.get_log(limit=99)) == 1
        print("[PASS] test_clear_log_keeps_invalid_timestamp")
    finally:
        shutil.rmtree(tmpdir)


def test_clear_plates_dir_full():
    """clear_plates_dir(None) xoa sach files."""
    db, tmpdir = _setup_tmp_db()
    plates = os.path.join(tmpdir, "plates")
    os.makedirs(plates)
    try:
        for i in range(3):
            with open(os.path.join(plates, f"p{i}.jpg"), "w") as f:
                f.write("x")
        removed = db.clear_plates_dir(plates, older_than_days=None)
        assert removed == 3
        assert os.listdir(plates) == []
        print("[PASS] test_clear_plates_dir_full")
    finally:
        shutil.rmtree(tmpdir)


def test_clear_plates_dir_older_than_days():
    """clear_plates_dir(N) chi xoa file co mtime cu hon N ngay."""
    db, tmpdir = _setup_tmp_db()
    plates = os.path.join(tmpdir, "plates")
    os.makedirs(plates)
    try:
        old_path = os.path.join(plates, "old.jpg")
        new_path = os.path.join(plates, "new.jpg")
        with open(old_path, "w") as f: f.write("x")
        with open(new_path, "w") as f: f.write("x")
        # set mtime old: 45 days ago
        old_time = time.time() - 45 * 86400
        os.utime(old_path, (old_time, old_time))

        removed = db.clear_plates_dir(plates, older_than_days=30)
        assert removed == 1
        assert os.path.exists(new_path)
        assert not os.path.exists(old_path)
        print("[PASS] test_clear_plates_dir_older_than_days")
    finally:
        shutil.rmtree(tmpdir)


def test_clear_plates_dir_missing():
    """clear_plates_dir voi thu muc khong ton tai -> return 0, ko crash."""
    db, tmpdir = _setup_tmp_db()
    try:
        removed = db.clear_plates_dir("/nonexistent/path/abc", older_than_days=None)
        assert removed == 0
        print("[PASS] test_clear_plates_dir_missing")
    finally:
        shutil.rmtree(tmpdir)


def test_reset_spots():
    """reset_spots() set tat ca is_occupied='0'."""
    db, tmpdir = _setup_tmp_db()
    try:
        db.init_spots([
            {"id": 1, "label": "A1", "x1": 0, "y1": 0, "x2": 100, "y2": 100},
            {"id": 2, "label": "A2", "x1": 0, "y1": 0, "x2": 100, "y2": 100},
        ])
        db.update_spot(1, True)
        db.update_spot(2, True)

        count = db.reset_spots()
        assert count == 2
        assert db.get_free_spots_count() == 2
        print("[PASS] test_reset_spots")
    finally:
        shutil.rmtree(tmpdir)


def test_clear_vehicles():
    """clear_vehicles xoa sach whitelist."""
    db, tmpdir = _setup_tmp_db()
    try:
        db.add_vehicle("X1", "Owner 1")
        db.add_vehicle("X2", "Owner 2")
        assert len(db.get_all_vehicles()) == 2

        removed = db.clear_vehicles()
        assert removed == 2
        assert db.get_all_vehicles() == []
        print("[PASS] test_clear_vehicles")
    finally:
        shutil.rmtree(tmpdir)


# ---------- RetentionScheduler ----------

def test_retention_init_validation():
    """keep_days < 1 / interval <= 0 -> ValueError."""
    db, tmpdir = _setup_tmp_db()
    try:
        try:
            RetentionScheduler(db, "/tmp", keep_days=0)
            assert False
        except ValueError: pass
        try:
            RetentionScheduler(db, "/tmp", keep_days=30, interval_hours=0)
            assert False
        except ValueError: pass
        print("[PASS] test_retention_init_validation")
    finally:
        shutil.rmtree(tmpdir)


def test_retention_run_once():
    """run_once() cleans + updates stats."""
    db, tmpdir = _setup_tmp_db()
    plates = os.path.join(tmpdir, "plates")
    os.makedirs(plates)
    try:
        # Tao 1 entry cu va 1 anh cu
        old_ts = (datetime.now() - timedelta(days=45)).strftime("%Y-%m-%d %H:%M:%S")
        with open(dbm.LOG_FILE, "a") as f:
            f.write(f"OLD,IN,,{old_ts}\n")
        old_path = os.path.join(plates, "old.jpg")
        with open(old_path, "w") as f: f.write("x")
        os.utime(old_path, (time.time() - 45*86400, time.time() - 45*86400))

        sched = RetentionScheduler(db, plates, keep_days=30, interval_hours=24)
        result = sched.run_once()
        assert result["log_removed"] == 1
        assert result["plates_removed"] == 1
        assert result["keep_days"] == 30

        stats = sched.stats()
        assert stats["last_run"] is not None
        assert stats["last_log_removed"] == 1
        print("[PASS] test_retention_run_once")
    finally:
        shutil.rmtree(tmpdir)


def test_retention_handles_db_failure_gracefully():
    """db.clear_log raise -> run_once tiep tuc, log warn, ko crash."""
    db, tmpdir = _setup_tmp_db()
    plates = os.path.join(tmpdir, "plates")
    os.makedirs(plates)
    try:
        # Patch clear_log raise
        orig = db.clear_log
        def bad(*a, **kw): raise RuntimeError("DB fault")
        db.clear_log = bad

        sched = RetentionScheduler(db, plates, keep_days=30, interval_hours=24)
        result = sched.run_once()
        assert result["log_removed"] == 0  # default vi exception
        assert result["plates_removed"] == 0  # nothing to remove
        db.clear_log = orig
        print("[PASS] test_retention_handles_db_failure_gracefully")
    finally:
        shutil.rmtree(tmpdir)


if __name__ == "__main__":
    print("=== Retention + Clear Store Tests ===")
    test_clear_log_full()
    test_clear_log_older_than_days()
    test_clear_log_keeps_invalid_timestamp()
    test_clear_plates_dir_full()
    test_clear_plates_dir_older_than_days()
    test_clear_plates_dir_missing()
    test_reset_spots()
    test_clear_vehicles()
    test_retention_init_validation()
    test_retention_run_once()
    test_retention_handles_db_failure_gracefully()
    print("\n=== All retention tests passed ===")
