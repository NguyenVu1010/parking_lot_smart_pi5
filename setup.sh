#!/bin/bash
# PLsm - Setup Raspberry Pi 5 (Bookworm)
# Cai dat day du cho he 2-gate. Cai vao system Python (--break-system-packages).
#
# Idempotent: chay nhieu lan an toan.
#
# Usage:
#   bash setup.sh            # full install (apt + pip + yolov5 + verify)
#   bash setup.sh --skip-yolo  # khong cai YOLOv5 (neu dung tesseract/onnx backend)
#   bash setup.sh --skip-apt   # bo qua apt update + apt install (nhanh hon khi tai-cai)

set -euo pipefail

SKIP_YOLO=0
SKIP_APT=0
for arg in "$@"; do
    case "$arg" in
        --skip-yolo) SKIP_YOLO=1 ;;
        --skip-apt)  SKIP_APT=1 ;;
        --help|-h)
            grep '^#' "$0" | head -15 | sed 's/^# \?//'
            exit 0 ;;
        *)
            echo "Unknown arg: $arg"
            exit 2 ;;
    esac
done

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO_DIR"

step() { echo ""; echo "============================================"; echo "  $*"; echo "============================================"; }
ok()   { echo "  [OK]   $*"; }
warn() { echo "  [WARN] $*" >&2; }
fail() { echo "  [FAIL] $*" >&2; exit 1; }

step "PLsm setup - Pi 5 (2-gate architecture)"
echo "  Repo: $REPO_DIR"
echo "  User: $(whoami)"
echo "  Python: $(python3 --version 2>&1)"

# === 1. APT packages (system Python deps) ===
if [ "$SKIP_APT" -eq 0 ]; then
    step "[1/4] APT - system packages + tesseract"
    sudo apt update
    sudo apt install -y \
        python3-dev \
        python3-pip \
        python3-numpy \
        python3-opencv \
        python3-yaml \
        python3-picamera2 \
        python3-smbus \
        python3-gpiozero \
        libatlas-base-dev \
        libgl1-mesa-glx \
        libglib2.0-0 \
        libcamera-dev \
        tesseract-ocr \
        tesseract-ocr-vie \
        tesseract-ocr-eng \
        libtesseract-dev
    ok "apt packages installed"
    echo "  Tesseract: $(tesseract --version 2>&1 | head -1)"
    if tesseract --list-langs 2>&1 | grep -q '^vie$'; then
        ok "Tesseract Vietnamese language pack installed"
    else
        warn "Vietnamese tesseract data not found"
    fi
else
    step "[1/4] APT - SKIPPED (--skip-apt)"
fi

# === 2. pip - requirements.txt ===
step "[2/4] pip - requirements.txt (--break-system-packages)"
if [ ! -f requirements.txt ]; then
    fail "requirements.txt not found in $REPO_DIR"
fi
sudo pip install --break-system-packages --upgrade pip
sudo pip install --break-system-packages -r requirements.txt
ok "Python deps installed"

# === 3. YOLOv5 backend (default) ===
if [ "$SKIP_YOLO" -eq 0 ]; then
    step "[3/4] YOLOv5 backend (torch CPU + yolov5)"
    if [ ! -x tools/setup_yolov5_pi5.sh ]; then
        warn "tools/setup_yolov5_pi5.sh khong ton tai/khong executable"
        warn "Skip YOLOv5 - dung tesseract/onnx backend trong config.yaml"
    else
        bash tools/setup_yolov5_pi5.sh
        ok "YOLOv5 cai xong"
    fi
else
    step "[3/4] YOLOv5 - SKIPPED (--skip-yolo)"
fi

# === 4. Tao thu muc data + verify ===
step "[4/4] Khoi tao thu muc + verify"
mkdir -p data/plates data/test_images data/models logs
ok "data/ + logs/ ready"

python3 - <<'PY'
import sys

ok, warn = [], []
def check(label, lazy):
    try:
        v = lazy()
        ok.append(f"{label}: {v}")
    except Exception as e:
        warn.append(f"{label}: {e}")

check("OpenCV",      lambda: __import__("cv2").__version__)
check("NumPy",       lambda: __import__("numpy").__version__)
check("PyYAML",      lambda: __import__("yaml").__version__)
check("Flask",       lambda: __import__("flask").__version__)
check("pytesseract", lambda: __import__("pytesseract").get_tesseract_version())
check("ONNX Runtime",lambda: __import__("onnxruntime").__version__)
check("gpiozero",    lambda: __import__("gpiozero").__version__)
check("picamera2",   lambda: "OK" if __import__("picamera2") else "?")
check("smbus2",      lambda: "OK" if __import__("smbus2") else "?")

try:
    import torch  # noqa
    ok.append(f"torch: {torch.__version__} (CPU)")
except ImportError:
    warn.append("torch: NOT installed (chay tools/setup_yolov5_pi5.sh neu can yolov5 backend)")

try:
    import yolov5  # noqa
    ok.append("yolov5: package OK")
except ImportError:
    warn.append("yolov5: NOT installed (chay tools/setup_yolov5_pi5.sh neu can default backend)")

print("--- Verify ---")
for line in ok:   print(f"  [OK]    {line}")
for line in warn: print(f"  [WARN]  {line}", file=sys.stderr)

# Smoke test orchestrator import (without running)
try:
    sys.path.insert(0, ".")
    from park_term import ParkTerm  # noqa
    print("  [OK]    park_term import OK")
except Exception as e:
    print(f"  [FAIL]  park_term import: {e}", file=sys.stderr)
    sys.exit(1)
PY

step "DONE"
cat <<EOF
He thong san sang. Buoc tiep theo:

  1. (TUY CHON) Sua cau hinh: nano config/config.yaml
       - Pin GPIO cho gates.gate_in / gates.gate_out
       - device_id cho cameras.gate_in / gate_out / overview
       - parking.mode: all | whitelist

  2. Chay thu manually:
       python3 main.py
       # Web: http://192.168.1.26:5000

  3. (KHUYEN NGHI) Cai systemd auto-start:
       sudo bash tools/install_systemd.sh
       sudo systemctl status parking_lot

  4. Test full suite (KHONG can hardware - tat ca stub):
       bash run_tests.sh
EOF
