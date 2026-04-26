#!/bin/bash
# Setup YOLOv5 plate recognizer tren Raspberry Pi 5 (ARM64, Pi OS Bookworm).
#
# Cai torch CPU + torchvision + yolov5 (PyTorch khong co official wheel cho Pi
# OS, dung index URL CPU-only de pytorch.org cap wheel ARM64 phu hop).
#
# Usage:
#   bash tools/setup_yolov5_pi5.sh
#
# Sau khi chay, verify bang:
#   python3 -m modules.plate_recognition.yolov5_recognizer data/test_images/3.jpg

set -euo pipefail

cd "$(dirname "$0")/.."

echo "==============================================="
echo "[1/4] Cai torch CPU + torchvision (Pi 5 ARM64)"
echo "==============================================="
pip install \
    --index-url https://download.pytorch.org/whl/cpu \
    --break-system-packages \
    torch torchvision

echo
echo "==============================================="
echo "[2/4] Cai yolov5 package"
echo "==============================================="
pip install --break-system-packages 'yolov5>=7.0.13'

echo
echo "==============================================="
echo "[3/4] Kiem tra model files trong data/models/"
echo "==============================================="
if [ -f "data/models/LP_detector_nano_61.pt" ] && [ -f "data/models/LP_ocr_nano_62.pt" ]; then
    echo "OK: 2 nano model da co san"
    ls -lh data/models/*.pt
else
    echo "ERROR: thieu model file trong data/models/"
    echo "Phai pull tu git, kiem tra branch hien tai"
    exit 1
fi

echo
echo "==============================================="
echo "[4/4] Verify recognizer khoi tao OK"
echo "==============================================="
python3 -c "
import sys
sys.path.insert(0, '.')
import logging
logging.basicConfig(level=logging.INFO)
from modules.plate_recognition import create_recognizer
r = create_recognizer('yolov5')
if r.is_available():
    print('SUCCESS: Yolov5Recognizer ready')
    sys.exit(0)
else:
    print('FAILED: kiem tra log o tren')
    sys.exit(1)
"

echo
echo "==============================================="
echo "Setup hoan tat. Test inference:"
echo "  python3 -m modules.plate_recognition.yolov5_recognizer data/test_images/<image>.jpg"
echo "==============================================="
