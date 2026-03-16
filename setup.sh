#!/bin/bash
# Setup script cho he thong PLsm tren Raspberry Pi 5
# Cai dat truc tiep vao system Python (khong dung venv)

set -e

echo "============================================"
echo "  PLsm - Cai dat he thong bai do xe"
echo "  Raspberry Pi 5 - Base Install"
echo "============================================"

# === 1. Cap nhat he thong ===
echo ""
echo "[1/5] Cap nhat he thong..."
sudo apt update && sudo apt upgrade -y

# === 2. System dependencies ===
echo ""
echo "[2/5] Cai dat system dependencies..."
sudo apt install -y \
    python3-dev \
    python3-pip \
    python3-numpy \
    python3-opencv \
    python3-yaml \
    python3-picamera2 \
    libatlas-base-dev \
    libgl1-mesa-glx \
    libglib2.0-0 \
    libcamera-dev

# === 3. Tesseract OCR + Vietnamese language pack ===
echo ""
echo "[3/5] Cai dat Tesseract OCR..."
sudo apt install -y \
    tesseract-ocr \
    tesseract-ocr-vie \
    tesseract-ocr-eng \
    libtesseract-dev

# Xac nhan cai dat thanh cong
echo "Tesseract version:"
tesseract --version
echo "Vietnamese language pack:"
tesseract --list-langs | grep vie

# === 4. Python packages (cai vao system) ===
echo ""
echo "[4/5] Cai dat Python packages..."
sudo pip install --break-system-packages \
    pytesseract>=0.3.10 \
    onnxruntime>=1.17.0 \
    gpiozero>=2.0 \
    RPi.GPIO>=0.7.1

# === 5. Tao thu muc du lieu ===
echo ""
echo "[5/5] Tao thu muc du lieu..."
mkdir -p data/plates
mkdir -p logs

# === Kiem tra ===
echo ""
echo "============================================"
echo "  Kiem tra cai dat"
echo "============================================"
python3 -c "
import cv2
import numpy as np
import pytesseract
import yaml
print(f'  OpenCV:      {cv2.__version__}')
print(f'  NumPy:       {np.__version__}')
print(f'  Tesseract:   {pytesseract.get_tesseract_version()}')
print(f'  PyYAML:      {yaml.__version__}')

try:
    import onnxruntime as ort
    print(f'  ONNX Runtime: {ort.__version__}')
except ImportError:
    print('  ONNX Runtime: KHONG CO (optional)')

try:
    from picamera2 import Picamera2
    print('  Picamera2:   OK')
except ImportError:
    print('  Picamera2:   KHONG CO (dung OpenCV VideoCapture)')

try:
    from gpiozero import AngularServo
    print('  gpiozero:    OK')
except ImportError:
    print('  gpiozero:    KHONG CO')

print('  74HC595:     GPIO (no library needed)')
"

echo ""
echo "============================================"
echo "  Hoan tat! Chay: python3 main.py"
echo "============================================"
