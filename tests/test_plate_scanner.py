"""Test OnDemandPlateScanner: trigger-based scan + auto DB log + thread-safe."""

import os
import sys
import tempfile
import threading

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.plate_scanner import (
    BasePlateScanner,
    OnDemandPlateScanner,
    ScanResult,
)


# ---------- Mocks ----------

class MockCamera:
    """Camera mock tra ve frame co dinh hoac None."""

    def __init__(self, frame=None):
        self._frame = frame

    def read(self):
        return self._frame

    def release(self):
        pass


class MockRecognizer:
    """Recognizer mock voi behavior config-able."""

    def __init__(self, result=None, raise_exc=None):
        self._result = result  # dict hoac None
        self._raise = raise_exc

    def recognize(self, frame):
        if self._raise:
            raise self._raise
        return self._result

    def is_available(self):
        return True


class MockDB:
    """DB mock ghi nhan log_entry calls."""

    def __init__(self, fail=False):
        self.entries = []
        self._fail = fail

    def log_entry(self, plate, action, image_path):
        if self._fail:
            raise RuntimeError("DB write fail")
        self.entries.append({"plate": plate, "action": action, "image_path": image_path})
        return True


# ---------- Tests ----------

def test_init_validates_dependencies():
    """Camera/recognizer None -> raise ValueError."""
    rec = MockRecognizer()
    cam = MockCamera()
    try:
        OnDemandPlateScanner(camera=None, recognizer=rec)
        assert False, "Should reject None camera"
    except ValueError:
        pass

    try:
        OnDemandPlateScanner(camera=cam, recognizer=None)
        assert False, "Should reject None recognizer"
    except ValueError:
        pass
    print("[PASS] test_init_validates_dependencies")


def test_scan_returns_no_frame_when_camera_none():
    """Camera read tra None -> ScanResult(success=False, error='no_frame')."""
    s = OnDemandPlateScanner(camera=MockCamera(frame=None), recognizer=MockRecognizer())
    r = s.scan_now()
    assert isinstance(r, ScanResult)
    assert r.success is False
    assert r.error == "no_frame"
    assert r.plate_number is None
    print("[PASS] test_scan_returns_no_frame_when_camera_none")


def test_scan_no_plate_returns_success_with_error_marker():
    """Recognizer tra None -> success=True (camera OK) + error='no_plate'."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    s = OnDemandPlateScanner(
        camera=MockCamera(frame=blank),
        recognizer=MockRecognizer(result=None),
        encode_jpeg=False,
    )
    r = s.scan_now()
    assert r.success is True
    assert r.plate_number is None
    assert r.error == "no_plate"
    print("[PASS] test_scan_no_plate_returns_success_with_error_marker")


def test_scan_success_returns_plate_data():
    """Recognizer tra dict -> ScanResult voi plate_number + confidence."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    rec = MockRecognizer(result={
        "plate_number": "59A1-12345",
        "confidence": 0.92,
        "image_path": "/tmp/test.jpg",
    })
    s = OnDemandPlateScanner(
        camera=MockCamera(frame=blank),
        recognizer=rec,
        encode_jpeg=False,
    )
    r = s.scan_now()
    assert r.success is True
    assert r.plate_number == "59A1-12345"
    assert r.confidence == 0.92
    assert r.image_path == "/tmp/test.jpg"
    print("[PASS] test_scan_success_returns_plate_data")


def test_auto_log_to_db_on_success():
    """log_to_db=True + db co + scan thanh cong -> goi db.log_entry."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    rec = MockRecognizer(result={
        "plate_number": "30G-70516",
        "confidence": 0.86,
        "image_path": "/tmp/p.jpg",
    })
    db = MockDB()
    s = OnDemandPlateScanner(camera=MockCamera(frame=blank), recognizer=rec, db=db, encode_jpeg=False)

    r = s.scan_now(action="IN", log_to_db=True)
    assert r.success is True
    assert len(db.entries) == 1
    assert db.entries[0]["plate"] == "30G-70516"
    assert db.entries[0]["action"] == "IN"
    assert r.extra.get("logged") is True
    print("[PASS] test_auto_log_to_db_on_success")


def test_no_log_when_disabled():
    """log_to_db=False -> KHONG goi db.log_entry."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    rec = MockRecognizer(result={"plate_number": "X", "confidence": 0.9, "image_path": ""})
    db = MockDB()
    s = OnDemandPlateScanner(camera=MockCamera(frame=blank), recognizer=rec, db=db, encode_jpeg=False)

    s.scan_now(log_to_db=False)
    assert db.entries == []
    print("[PASS] test_no_log_when_disabled")


def test_db_failure_does_not_crash_scan():
    """db.log_entry raise -> scan_now van tra ScanResult, logged=False."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    rec = MockRecognizer(result={"plate_number": "Y", "confidence": 0.7, "image_path": ""})
    db = MockDB(fail=True)
    s = OnDemandPlateScanner(camera=MockCamera(frame=blank), recognizer=rec, db=db, encode_jpeg=False)

    r = s.scan_now()
    assert r.success is True
    assert r.plate_number == "Y"
    assert r.extra.get("logged") is False
    print("[PASS] test_db_failure_does_not_crash_scan")


def test_recognizer_exception_returns_error_result():
    """Recognizer raise -> ScanResult(success=False, error contains 'recognizer_error')."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    rec = MockRecognizer(raise_exc=RuntimeError("model crash"))
    s = OnDemandPlateScanner(camera=MockCamera(frame=blank), recognizer=rec, encode_jpeg=False)

    r = s.scan_now()
    assert r.success is False
    assert "recognizer_error" in r.error
    print("[PASS] test_recognizer_exception_returns_error_result")


def test_b64_encoding_when_enabled():
    """encode_jpeg=True -> frame_b64 phai non-empty string."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    rec = MockRecognizer(result=None)
    s = OnDemandPlateScanner(camera=MockCamera(frame=blank), recognizer=rec, encode_jpeg=True)

    r = s.scan_now()
    assert r.frame_b64 is not None
    assert len(r.frame_b64) > 100
    print(f"[PASS] test_b64_encoding_when_enabled (frame_b64 len={len(r.frame_b64)})")


def test_to_dict_format():
    """ScanResult.to_dict() ra format chuan cho JSON response."""
    r = ScanResult(success=True, plate_number="ABC", confidence=0.5, image_path="/x.jpg")
    d = r.to_dict()
    assert d["success"] is True
    assert d["detected"] is True
    assert d["plate_number"] == "ABC"
    assert d["confidence"] == 0.5
    assert d["image_path"] == "/x.jpg"
    print("[PASS] test_to_dict_format")


def test_thread_safe_concurrent_scans():
    """Goi scan_now() tu 8 threads song song khong crash, all return ScanResult."""
    blank = np.zeros((480, 640, 3), dtype=np.uint8)
    rec = MockRecognizer(result={"plate_number": "T", "confidence": 0.5, "image_path": ""})
    s = OnDemandPlateScanner(camera=MockCamera(frame=blank), recognizer=rec, encode_jpeg=False)

    results = []
    errors = []

    def worker():
        try:
            for _ in range(3):
                results.append(s.scan_now(log_to_db=False))
        except Exception as e:
            errors.append(e)

    ts = [threading.Thread(target=worker) for _ in range(8)]
    for t in ts: t.start()
    for t in ts: t.join()

    assert not errors, f"Thread errors: {errors}"
    assert len(results) == 24
    assert all(isinstance(r, ScanResult) for r in results)
    print(f"[PASS] test_thread_safe_concurrent_scans ({len(results)} scans)")


def test_base_class_is_abstract():
    """BasePlateScanner khong instantiate truc tiep."""
    try:
        BasePlateScanner()
        assert False, "Should not instantiate ABC"
    except TypeError:
        pass
    print("[PASS] test_base_class_is_abstract")


if __name__ == "__main__":
    print("=== OnDemandPlateScanner Tests ===")
    test_init_validates_dependencies()
    test_scan_returns_no_frame_when_camera_none()
    test_scan_no_plate_returns_success_with_error_marker()
    test_scan_success_returns_plate_data()
    test_auto_log_to_db_on_success()
    test_no_log_when_disabled()
    test_db_failure_does_not_crash_scan()
    test_recognizer_exception_returns_error_result()
    test_b64_encoding_when_enabled()
    test_to_dict_format()
    test_thread_safe_concurrent_scans()
    test_base_class_is_abstract()
    print("\n=== All scanner tests passed ===")
