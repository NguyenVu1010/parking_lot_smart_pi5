"""So sanh 3 backend recognizer tren cung 1 anh test.

Usage:
    python3 tools/compare_recognizers.py data/test_images/1.jpg
    python3 tools/compare_recognizers.py data/test_images/        # ca thu muc
"""

import logging
import os
import sys
import time

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.plate_recognition import create_recognizer

logging.basicConfig(level=logging.WARNING)


BACKENDS = [
    ("tesseract", {}),
    ("onnx", {
        "detect_model": "data/models/LP_detector_nano_61.onnx",
        "ocr_model": "data/models/LP_ocr_nano_62.onnx",
    }),
    ("yolov5", {
        "detect_model": "data/models/LP_detector_nano_61.pt",
        "ocr_model": "data/models/LP_ocr_nano_62.pt",
    }),
]


def init_recognizers():
    recognizers = {}
    for name, kwargs in BACKENDS:
        try:
            r = create_recognizer(name, plates_dir="/tmp/plsm_compare/", **kwargs)
            recognizers[name] = r
            print(f"  [OK]    {name:10s} initialized")
        except Exception as e:
            print(f"  [SKIP]  {name:10s} init failed: {e}")
    print()
    return recognizers


def benchmark_one(img_path, recognizers):
    img = cv2.imread(img_path)
    if img is None:
        print(f"  ERROR: cannot read {img_path}")
        return

    print(f"=== {img_path} ({img.shape[1]}x{img.shape[0]}) ===")
    for name, r in recognizers.items():
        t0 = time.time()
        try:
            result = r.recognize(img)
            dt = (time.time() - t0) * 1000
            if result:
                print(f"  {name:10s}  {dt:7.1f} ms  -> {result['plate_number']:15s} (conf {result['confidence']:.2f})")
            else:
                print(f"  {name:10s}  {dt:7.1f} ms  -> (no plate detected)")
        except Exception as e:
            print(f"  {name:10s}  ERROR: {e}")
    print()


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    print("Initializing recognizers...")
    recognizers = init_recognizers()
    if not recognizers:
        print("No recognizer available. Cai dat backend nao do truoc.")
        sys.exit(2)

    target = sys.argv[1]
    if os.path.isdir(target):
        images = sorted(
            os.path.join(target, f)
            for f in os.listdir(target)
            if f.lower().endswith((".jpg", ".jpeg", ".png"))
        )
    else:
        images = [target]

    for img_path in images:
        benchmark_one(img_path, recognizers)


if __name__ == "__main__":
    main()
