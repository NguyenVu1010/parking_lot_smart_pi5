"""Test CNNParkingDetector - load TorchScript model + detect tren synthetic frame."""

import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.parking_detector import (
    CNNParkingDetector, create_detector, EdgeParkingDetector,
)


MODEL_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "models", "parking_classifier.pt",
)


def _model_available():
    return os.path.exists(MODEL_PATH)


def test_factory_edge_default():
    det = create_detector("edge", spots_config=[
        {"id": 1, "label": "A1", "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]]},
    ])
    assert isinstance(det, EdgeParkingDetector)
    print("[PASS] test_factory_edge_default")


def test_factory_cnn_creates_instance():
    if not _model_available():
        print("[SKIP] test_factory_cnn_creates_instance (no model file)")
        return
    det = create_detector("cnn", spots_config=[
        {"id": 1, "label": "A1", "polygon": [[0, 0], [50, 0], [50, 50], [0, 50]]},
    ], model_path=MODEL_PATH)
    assert isinstance(det, CNNParkingDetector)
    assert det.is_ready, "Model should be ready"
    print("[PASS] test_factory_cnn_creates_instance")


def test_factory_invalid_backend_raises():
    try:
        create_detector("yolov5", spots_config=[])
        assert False, "should raise"
    except ValueError:
        pass
    print("[PASS] test_factory_invalid_backend_raises")


def test_cnn_loads_meta():
    if not _model_available():
        print("[SKIP] test_cnn_loads_meta (no model file)")
        return
    det = CNNParkingDetector(spots_config=[
        {"id": 1, "label": "A1", "polygon": [[0, 0], [50, 0], [50, 50], [0, 50]]},
    ], model_path=MODEL_PATH)
    assert det.is_ready
    assert det.image_size == 64
    assert det._meta.get("classes") == ["empty", "occupied"]
    print(f"[PASS] test_cnn_loads_meta (val_acc={det._meta.get('val_acc')})")


def test_cnn_detect_returns_required_fields():
    if not _model_available():
        print("[SKIP] test_cnn_detect_returns_required_fields (no model file)")
        return
    det = CNNParkingDetector(spots_config=[
        {"id": 1, "label": "A1", "polygon": [[10, 10], [110, 10], [110, 110], [10, 110]]},
        {"id": 2, "label": "A2", "polygon": [[120, 10], [220, 10], [220, 110], [120, 110]]},
    ], model_path=MODEL_PATH)
    frame = np.full((200, 300, 3), 100, dtype=np.uint8)   # mid-gray
    results = det.detect(frame)
    assert len(results) == 2
    for r in results:
        assert "id" in r and "label" in r and "is_occupied" in r
        assert "edge_count" in r          # API tuong thich Edge
        assert "confidence" in r          # CNN-specific
        assert "model_status" in r
        assert 0.0 <= r["confidence"] <= 1.0
        assert r["model_status"] == "ok"
    print("[PASS] test_cnn_detect_returns_required_fields")


def test_cnn_polygon_mask_works():
    if not _model_available():
        print("[SKIP] test_cnn_polygon_mask_works (no model file)")
        return
    # Triangle polygon - kiem detect khong crash voi shape khac quad
    det = CNNParkingDetector(spots_config=[
        {"id": 1, "label": "T1", "polygon": [[20, 20], [80, 20], [50, 80]]},
    ], model_path=MODEL_PATH)
    frame = np.full((100, 100, 3), 80, dtype=np.uint8)
    results = det.detect(frame)
    assert len(results) == 1
    assert results[0]["model_status"] == "ok"
    print("[PASS] test_cnn_polygon_mask_works")


def test_cnn_oob_polygon_marked():
    if not _model_available():
        print("[SKIP] test_cnn_oob_polygon_marked (no model file)")
        return
    det = CNNParkingDetector(spots_config=[
        {"id": 1, "label": "OOB", "polygon": [[500, 500], [600, 500], [600, 600], [500, 600]]},
    ], model_path=MODEL_PATH)
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    results = det.detect(frame)
    assert results[0]["model_status"] == "out_of_frame"
    assert not results[0]["is_occupied"]
    print("[PASS] test_cnn_oob_polygon_marked")


def test_cnn_update_spots_threshold():
    if not _model_available():
        print("[SKIP] test_cnn_update_spots_threshold (no model file)")
        return
    det = CNNParkingDetector(spots_config=[], model_path=MODEL_PATH)
    n = det.update_spots([
        {"id": 1, "label": "A1", "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]]},
    ])
    assert n == 1
    # Threshold 0..100 (= confidence * 100)
    assert det.update_threshold(75) == 75
    assert det.threshold == 75
    try:
        det.update_threshold(150); assert False, "should reject"
    except ValueError:
        pass
    print("[PASS] test_cnn_update_spots_threshold")


def test_cnn_validate_spots_reuses_edge_validation():
    """CNN dung cung schema validation voi Edge."""
    if not _model_available():
        print("[SKIP] test_cnn_validate_spots_reuses_edge_validation (no model file)")
        return
    det = CNNParkingDetector(spots_config=[], model_path=MODEL_PATH)
    # Reject: polygon < 3 dinh
    try:
        det.update_spots([{"id": 1, "label": "A", "polygon": [[0, 0], [1, 1]]}])
        assert False, "should reject"
    except ValueError:
        pass
    # Auto-upgrade rect -> polygon (backward compat)
    det.update_spots([{"id": 1, "label": "A", "x1": 0, "y1": 0, "x2": 50, "y2": 50}])
    assert len(det.spots_config[0]["polygon"]) == 4
    print("[PASS] test_cnn_validate_spots_reuses_edge_validation")


def test_cnn_inference_speed():
    """Smoke test: 10 spots batch nen < 500ms tren laptop CPU."""
    if not _model_available():
        print("[SKIP] test_cnn_inference_speed (no model file)")
        return
    spots = []
    for i in range(10):
        x = (i % 5) * 100
        y = (i // 5) * 100
        spots.append({
            "id": i + 1, "label": f"S{i + 1}",
            "polygon": [[x, y], [x + 80, y], [x + 80, y + 80], [x, y + 80]],
        })
    det = CNNParkingDetector(spots_config=spots, model_path=MODEL_PATH)
    frame = np.random.randint(0, 255, (200, 600, 3), dtype=np.uint8)
    import time
    # Warm-up (first inference loads weights)
    det.detect(frame)
    # Measure
    times = []
    for _ in range(3):
        t0 = time.time()
        det.detect(frame)
        times.append((time.time() - t0) * 1000)
    avg_ms = sum(times) / len(times)
    assert avg_ms < 500, f"Inference qua cham: {avg_ms:.1f}ms (target <500ms)"
    print(f"[PASS] test_cnn_inference_speed (avg {avg_ms:.1f}ms / 10 spots)")


def test_cnn_missing_model_graceful():
    """Model file khong ton tai -> log error nhung KHONG raise."""
    det = CNNParkingDetector(spots_config=[
        {"id": 1, "label": "A1", "polygon": [[0, 0], [50, 0], [50, 50], [0, 50]]},
    ], model_path="/nonexistent/path/model.pt")
    assert not det.is_ready
    # detect() van phai chay - tra is_occupied=False voi status="not_loaded"
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    results = det.detect(frame)
    assert results[0]["model_status"] == "not_loaded"
    assert not results[0]["is_occupied"]
    print("[PASS] test_cnn_missing_model_graceful")


if __name__ == "__main__":
    print("=== CNN Parking Detector Tests ===")
    test_factory_edge_default()
    test_factory_invalid_backend_raises()
    test_factory_cnn_creates_instance()
    test_cnn_loads_meta()
    test_cnn_detect_returns_required_fields()
    test_cnn_polygon_mask_works()
    test_cnn_oob_polygon_marked()
    test_cnn_update_spots_threshold()
    test_cnn_validate_spots_reuses_edge_validation()
    test_cnn_inference_speed()
    test_cnn_missing_model_graceful()
    print("\n=== All CNN detector tests passed ===")
