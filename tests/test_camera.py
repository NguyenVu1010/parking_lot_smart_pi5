"""Test USBCamera + MockCamera graceful degradation + reconnect.

Focus:
- USBCamera init KHONG raise neu device khong ton tai
- read() tra None khi unavailable
- release() idempotent + safe
- MockCamera load anh tu thu muc, raise neu thu muc rong (do la design)
"""

import os
import sys
import tempfile
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.camera_manager import USBCamera, MockCamera


# ---------- USBCamera ----------

def test_usb_init_does_not_raise_when_device_missing():
    """Thu mo device 99 (chac chan ko ton tai) -> KHONG raise."""
    cam = USBCamera(device_id=99, resolution=(640, 480))
    try:
        assert cam.is_available() is False
        assert cam.read() is None
    finally:
        cam.release()
    print("[PASS] test_usb_init_does_not_raise_when_device_missing")


def test_usb_release_idempotent():
    """release() goi 2 lan khong crash."""
    cam = USBCamera(device_id=99, resolution=(640, 480))
    cam.release()
    cam.release()  # 2nd time should not crash
    print("[PASS] test_usb_release_idempotent")


def test_usb_read_thread_safe_during_pending():
    """read() goi nhieu lan khi camera pending KHONG crash."""
    cam = USBCamera(device_id=99, resolution=(640, 480))
    try:
        for _ in range(20):
            assert cam.read() is None
    finally:
        cam.release()
    print("[PASS] test_usb_read_thread_safe_during_pending")


def test_usb_resolution_attribute():
    """Resolution attribute giu dung gia tri config."""
    cam = USBCamera(device_id=99, resolution=(1280, 720))
    try:
        assert cam.resolution == (1280, 720)
    finally:
        cam.release()
    print("[PASS] test_usb_resolution_attribute")


# ---------- MockCamera ----------

def test_mock_loads_images_and_returns_frames():
    """MockCamera load anh tu thu muc + read() tra frame."""
    tmpdir = tempfile.mkdtemp(prefix="plsm_cam_test_")
    try:
        # Create 2 dummy images
        for i in range(2):
            img = np.zeros((100, 100, 3), dtype=np.uint8)
            img[:, :, i % 3] = 255
            cv2.imwrite(os.path.join(tmpdir, f"img_{i}.jpg"), img)

        cam = MockCamera(images_dir=tmpdir, resolution=(100, 100), fps=10.0)
        try:
            time.sleep(0.2)  # let thread cycle
            frame = cam.read()
            assert frame is not None
            assert frame.shape == (100, 100, 3)
        finally:
            cam.release()
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
    print("[PASS] test_mock_loads_images_and_returns_frames")


def test_mock_raises_when_dir_empty():
    """MockCamera raise RuntimeError khi thu muc rong - bydesign."""
    tmpdir = tempfile.mkdtemp(prefix="plsm_cam_empty_")
    try:
        try:
            MockCamera(images_dir=tmpdir, resolution=(100, 100), fps=2.0)
            assert False, "Should raise on empty dir"
        except RuntimeError:
            pass
    finally:
        os.rmdir(tmpdir)
    print("[PASS] test_mock_raises_when_dir_empty")


def test_mock_read_returns_copy_not_reference():
    """read() phai tra copy, mutate copy KHONG anh huong frame buffer."""
    tmpdir = tempfile.mkdtemp(prefix="plsm_cam_copy_")
    try:
        img = np.full((50, 50, 3), 100, dtype=np.uint8)
        cv2.imwrite(os.path.join(tmpdir, "x.jpg"), img)

        cam = MockCamera(images_dir=tmpdir, resolution=(50, 50), fps=5.0)
        try:
            time.sleep(0.3)
            f1 = cam.read()
            assert f1 is not None
            f1[:] = 0  # mutate
            f2 = cam.read()
            assert f2 is not None
            # Neu f2 cung shape voi f1 va frame buffer KHONG bi mutate, OK
            assert not (f2 == 0).all(), "frame buffer bi mutate qua reference!"
        finally:
            cam.release()
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
    print("[PASS] test_mock_read_returns_copy_not_reference")


if __name__ == "__main__":
    print("=== Camera Tests ===")
    test_usb_init_does_not_raise_when_device_missing()
    test_usb_release_idempotent()
    test_usb_read_thread_safe_during_pending()
    test_usb_resolution_attribute()
    test_mock_loads_images_and_returns_frames()
    test_mock_raises_when_dir_empty()
    test_mock_read_returns_copy_not_reference()
    print("\n=== All camera tests passed ===")
