#!/bin/bash
# PLsm - Setup hop nhat cho Raspberry Pi 5 (Bookworm) + may dev.
#
# Lam tat ca trong 1 file: APT system deps, pip Python deps, YOLOv5 (torch CPU),
# camera udev mapping (fix cong USB vat ly), systemd auto-start, verify.
# Idempotent - chay nhieu lan an toan.
#
# Usage:
#   bash setup.sh                       # full setup (interactive prompt udev + systemd)
#   bash setup.sh --minimal             # chi apt + pip + yolov5 (khong udev/systemd)
#   bash setup.sh --skip-apt            # bo qua phase apt
#   bash setup.sh --skip-pip            # bo qua phase pip
#   bash setup.sh --skip-yolo           # bo qua phase yolov5
#   sudo bash setup.sh --udev           # CHI chay camera udev wizard
#   bash setup.sh --udev-show           # xem mapping camera hien tai
#   sudo bash setup.sh --udev-uninstall # go udev rule
#   sudo bash setup.sh --systemd        # CHI cai systemd
#   sudo bash setup.sh --systemd-uninstall # go systemd
#   bash setup.sh --user pi5            # override user cho systemd
#   bash setup.sh --help

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO_DIR"

# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
step() { echo ""; echo "============================================"; echo "  $*"; echo "============================================"; }
ok()   { echo "  [OK]   $*"; }
warn() { echo "  [WARN] $*" >&2; }
fail() { echo "  [FAIL] $*" >&2; exit 1; }
info() { echo "  [..]   $*"; }
need_root() { [ "$EUID" -eq 0 ] || fail "Phai chay voi sudo: sudo bash setup.sh $*"; }

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
RULE_FILE="/etc/udev/rules.d/99-parking-cameras.rules"
ROLES=("gate_in" "gate_out" "overview")
SERVICE_TARGET="/etc/systemd/system/parking_lot.service"
PIP_OPTS="--break-system-packages --timeout 300 --retries 5"

# ---------------------------------------------------------------------------
# Defaults & arg parsing
# ---------------------------------------------------------------------------
DO_APT=1; DO_PIP=1; DO_YOLO=1
ASK_UDEV=1; ASK_SYSTEMD=1
TARGET_USER="${SUDO_USER:-${USER:-pi5}}"
PHASE=""

while [ $# -gt 0 ]; do
    case "$1" in
        --minimal)            ASK_UDEV=0; ASK_SYSTEMD=0 ;;
        --skip-apt)           DO_APT=0 ;;
        --skip-pip)           DO_PIP=0 ;;
        --skip-yolo)          DO_YOLO=0 ;;
        --skip-udev)          ASK_UDEV=0 ;;
        --skip-systemd)       ASK_SYSTEMD=0 ;;
        --udev)               PHASE="udev" ;;
        --udev-show)          PHASE="udev-show" ;;
        --udev-uninstall)     PHASE="udev-uninstall" ;;
        --systemd)            PHASE="systemd" ;;
        --systemd-uninstall)  PHASE="systemd-uninstall" ;;
        --user)               TARGET_USER="$2"; shift ;;
        --help|-h)
            grep '^#' "$0" | head -25 | sed 's/^# \?//'
            exit 0 ;;
        *) fail "Unknown arg: $1 (--help de xem usage)" ;;
    esac
    shift
done

# ---------------------------------------------------------------------------
# Phase 1: APT - system packages + tesseract
# ---------------------------------------------------------------------------
phase_apt() {
    step "[1/5] APT - system packages + tesseract"
    sudo apt update
    sudo apt install -y \
        python3-dev python3-pip python3-numpy python3-opencv \
        python3-yaml python3-picamera2 python3-smbus python3-gpiozero \
        libatlas-base-dev libgl1-mesa-glx libglib2.0-0 libcamera-dev \
        tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng libtesseract-dev
    ok "apt packages installed"
    if tesseract --list-langs 2>&1 | grep -q '^vie$'; then
        ok "Tesseract Vietnamese pack: OK"
    else
        warn "Vietnamese tesseract data not found"
    fi
}

# ---------------------------------------------------------------------------
# Phase 2: PIP - requirements.txt
# ---------------------------------------------------------------------------
phase_pip() {
    step "[2/5] pip - requirements.txt"
    [ -f requirements.txt ] || fail "requirements.txt not found"
    sudo pip install $PIP_OPTS --upgrade pip
    sudo pip install $PIP_OPTS -r requirements.txt
    ok "Python deps installed"
}

# ---------------------------------------------------------------------------
# Phase 3: YOLOv5 - torch CPU + yolov5 + check models
# ---------------------------------------------------------------------------
phase_yolo() {
    step "[3/5] YOLOv5 - torch CPU + yolov5"
    sudo pip install $PIP_OPTS \
        --index-url https://download.pytorch.org/whl/cpu \
        torch torchvision
    sudo pip install $PIP_OPTS 'yolov5>=7.0.13'
    ok "torch + yolov5 installed"

    if [ -f data/models/LP_detector_nano_61.pt ] && [ -f data/models/LP_ocr_nano_62.pt ]; then
        ok "Plate models OK ($(ls -lh data/models/LP_*.pt | awk '{print $9": "$5}' | xargs))"
    else
        warn "Thieu data/models/LP_*.pt - pull lai tu git"
    fi

    if [ -f data/models/parking_classifier.pt ]; then
        ok "CNN parking model OK ($(ls -lh data/models/parking_classifier.pt | awk '{print $5}'))"
    else
        warn "Thieu data/models/parking_classifier.pt - chay 'python3 tools/train_parking_classifier.py' hoac doi config detection.backend=edge"
    fi
}

# ---------------------------------------------------------------------------
# Phase 4: Camera udev mapping (fix USB physical port -> /dev/cam_<role>)
# ---------------------------------------------------------------------------
list_videos() { find /dev -maxdepth 1 -name 'video*' 2>/dev/null | sort; }

get_kernels() {
    udevadm info -a -n "$1" 2>/dev/null \
        | grep -oE 'KERNELS=="[0-9]+-[0-9.]+:[0-9.]+"' \
        | head -1 \
        | sed -E 's/.*KERNELS=="([^"]+)".*/\1/'
}

phase_udev_show() {
    echo "=== Current camera mapping ==="
    if [ -f "$RULE_FILE" ]; then
        echo "Rule file: $RULE_FILE"
        echo "----"
        cat "$RULE_FILE"
        echo "----"
    else
        echo "(rule file chua co - chay 'sudo bash setup.sh --udev')"
    fi
    echo ""
    echo "=== Symlinks ==="
    for role in "${ROLES[@]}"; do
        if [ -e "/dev/cam_$role" ]; then
            target=$(readlink -f "/dev/cam_$role" 2>/dev/null || echo "?")
            echo "[OK] /dev/cam_$role -> $target"
        else
            echo "[--] /dev/cam_$role: NOT PRESENT"
        fi
    done
    echo ""
    echo "=== Connected video devices ==="
    for v in $(list_videos); do
        kernels=$(get_kernels "$v")
        product=$(udevadm info -q property -n "$v" 2>/dev/null | grep '^ID_MODEL=' | cut -d= -f2 || true)
        echo "  $v (KERNELS=$kernels, $product)"
    done
}

phase_udev_uninstall() {
    need_root --udev-uninstall
    if [ -f "$RULE_FILE" ]; then
        rm -f "$RULE_FILE"
        ok "Removed $RULE_FILE"
        udevadm control --reload-rules
        udevadm trigger --action=add --subsystem-match=video4linux
        ok "udev reloaded"
    else
        info "$RULE_FILE khong ton tai"
    fi
}

phase_udev() {
    need_root --udev
    step "[4/5] Camera udev mapping (interactive)"
    echo "Quy trinh:"
    echo "  1. Rut TAT CA camera ra khoi Pi."
    echo "  2. Voi tung role (gate_in, gate_out, overview), script nhac cam"
    echo "     camera vao cong USB ban muon co dinh cho role do."
    echo "  3. Script doc /dev/video* moi -> KERNELS path -> ghi rule."
    echo ""
    echo "Tip: dan nhan vat ly tren cong USB ngay khi cam de sau biet cong nao = role gi."
    echo ""
    read -p "[*] Bam Enter de bat dau (hoac Ctrl+C de huy)..." _
    echo ""

    declare -A ROLE_KERNELS
    declare -A ROLE_DEV

    for role in "${ROLES[@]}"; do
        echo "----- ROLE: $role -----"
        echo "[*] Rut tat ca camera ra (neu chua)."
        read -p "    Bam Enter sau khi rut het..." _
        sleep 1
        BEFORE=$(list_videos)

        echo ""
        echo "[*] Cam camera '$role' vao cong USB ban chon."
        read -p "    Bam Enter sau khi cam vao (hoac 'skip' de bo qua)..." answer

        if [ "${answer:-}" = "skip" ]; then
            info "Bo qua $role"
            echo ""
            continue
        fi

        # Cho UVC enumerate (toi da 10s)
        NEW=""
        for i in $(seq 1 20); do
            sleep 0.5
            AFTER=$(list_videos)
            NEW=$(comm -13 <(echo "$BEFORE") <(echo "$AFTER") | head -1)
            [ -n "$NEW" ] && break
        done

        if [ -z "$NEW" ]; then
            warn "Khong phat hien camera moi sau 10s. Bo qua $role."
            echo ""
            continue
        fi

        KERNELS=$(get_kernels "$NEW")
        if [ -z "$KERNELS" ]; then
            warn "Khong lay duoc KERNELS cho $NEW. Bo qua."
            echo ""
            continue
        fi

        ROLE_KERNELS[$role]=$KERNELS
        ROLE_DEV[$role]=$NEW
        ok "$role: $NEW (KERNELS=$KERNELS)"
        echo ""
    done

    [ ${#ROLE_KERNELS[@]} -eq 0 ] && fail "Khong co role nao duoc map. KHONG ghi rule file."

    # Check trung KERNELS
    declare -A SEEN
    for role in "${ROLES[@]}"; do
        k="${ROLE_KERNELS[$role]:-}"
        [ -z "$k" ] && continue
        if [ -n "${SEEN[$k]:-}" ]; then
            fail "$role va ${SEEN[$k]} cung KERNELS=$k - chac la cam cung 1 cong. Chay lai script + cam khac cong."
        fi
        SEEN[$k]=$role
    done

    {
        echo "# Auto-generated by setup.sh on $(date)"
        echo "# Map USB physical port -> /dev/cam_<role> symlink"
        echo "# Doi mapping: chay lai 'sudo bash setup.sh --udev'"
        echo "# Go bo: sudo bash setup.sh --udev-uninstall"
        echo ""
        for role in "${ROLES[@]}"; do
            kernels="${ROLE_KERNELS[$role]:-}"
            [ -z "$kernels" ] && continue
            echo "SUBSYSTEM==\"video4linux\", KERNELS==\"$kernels\", ATTR{index}==\"0\", SYMLINK+=\"cam_$role\""
        done
    } > "$RULE_FILE"
    chmod 644 "$RULE_FILE"
    ok "Wrote $RULE_FILE"

    info "Reload udev rules..."
    udevadm control --reload-rules
    udevadm trigger --action=add --subsystem-match=video4linux
    sleep 2

    echo ""
    echo "=== Verify symlinks ==="
    for role in "${ROLES[@]}"; do
        [ -z "${ROLE_KERNELS[$role]:-}" ] && continue
        if [ -e "/dev/cam_$role" ]; then
            ok "/dev/cam_$role -> $(readlink -f /dev/cam_$role)"
        else
            warn "/dev/cam_$role: chua xuat hien (kiem tra lai)"
        fi
    done
}

# ---------------------------------------------------------------------------
# Phase 5: Systemd auto-start (inline .service template)
# ---------------------------------------------------------------------------
write_service_unit() {
    cat > "$SERVICE_TARGET" <<EOF
[Unit]
Description=PLsm - He thong bai do xe thong minh (2-gate)
Documentation=file://$REPO_DIR/readme.md
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$TARGET_USER
Group=$TARGET_USER
WorkingDirectory=$REPO_DIR
ExecStart=/usr/bin/python3 main.py

# Restart luon khi crash. 5s delay tranh restart loop bao luc.
Restart=always
RestartSec=5

# Stop graceful: SIGTERM truoc, sau 30s moi SIGKILL (du cho cleanup
# servo/cam/GPIO trong ParkTerm._cleanup()).
KillSignal=SIGTERM
TimeoutStopSec=30

# Logging vao journald (xem: journalctl -u parking_lot -f).
StandardOutput=journal
StandardError=journal
SyslogIdentifier=parking_lot

# Hardening tuong doi (KHONG strict vi can /dev/video* + /dev/gpiomem + /dev/i2c-*).
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=read-only
ReadWritePaths=$REPO_DIR
# Pi 5 RP1 chip: lgpio backend (RPi.GPIO khong support Pi 5)
Environment=GPIOZERO_PIN_FACTORY=lgpio

# Cho phep truy cap GPIO + camera + I2C.
SupplementaryGroups=gpio video i2c

[Install]
WantedBy=multi-user.target
EOF
    chmod 644 "$SERVICE_TARGET"
}

phase_systemd_uninstall() {
    need_root --systemd-uninstall
    info "Uninstalling parking_lot.service..."
    systemctl stop parking_lot 2>/dev/null || true
    systemctl disable parking_lot 2>/dev/null || true
    rm -f "$SERVICE_TARGET"
    systemctl daemon-reload
    ok "parking_lot.service da go bo"
}

phase_systemd() {
    need_root "--systemd --user $TARGET_USER"
    step "[5/5] Systemd auto-start"
    id -u "$TARGET_USER" >/dev/null 2>&1 \
        || fail "User '$TARGET_USER' khong ton tai. Dung --user de chi dinh."
    info "user=$TARGET_USER  repo=$REPO_DIR  target=$SERVICE_TARGET"

    write_service_unit
    ok "Wrote $SERVICE_TARGET"

    systemctl daemon-reload
    systemctl enable parking_lot
    ok "Enabled (auto-start on boot)"

    if systemctl is-active --quiet parking_lot; then
        systemctl restart parking_lot
        ok "Restarted (was running)"
    else
        systemctl start parking_lot
        ok "Started"
    fi

    sleep 2
    if systemctl is-active --quiet parking_lot; then
        ok "parking_lot.service is RUNNING"
        echo ""
        echo "  systemctl status parking_lot"
        echo "  journalctl -u parking_lot -f"
        echo "  tail -f $REPO_DIR/logs/app.log"
    else
        warn "Service KHONG running:"
        echo "  systemctl status parking_lot"
        echo "  journalctl -u parking_lot -n 50 --no-pager"
        exit 1
    fi
}

# ---------------------------------------------------------------------------
# Verify imports
# ---------------------------------------------------------------------------
phase_verify() {
    step "Verify imports"
    python3 - <<'PY'
import sys
ok, warn = [], []
def check(label, lazy):
    try: ok.append(f"{label}: {lazy()}")
    except Exception as e: warn.append(f"{label}: {e}")

check("OpenCV",       lambda: __import__("cv2").__version__)
check("NumPy",        lambda: __import__("numpy").__version__)
check("PyYAML",       lambda: __import__("yaml").__version__)
check("Flask",        lambda: __import__("flask").__version__)
check("pytesseract",  lambda: __import__("pytesseract").get_tesseract_version())
check("ONNX Runtime", lambda: __import__("onnxruntime").__version__)
check("gpiozero",     lambda: __import__("gpiozero").__version__)
check("picamera2",    lambda: "OK" if __import__("picamera2") else "?")
check("smbus2",       lambda: "OK" if __import__("smbus2") else "?")
try:
    import torch
    ok.append(f"torch: {torch.__version__} (CPU)")
except ImportError:
    warn.append("torch: NOT installed (chay 'bash setup.sh' khong --skip-yolo)")
try:
    import yolov5  # noqa
    ok.append("yolov5: package OK")
except ImportError:
    warn.append("yolov5: NOT installed (chay 'bash setup.sh' khong --skip-yolo)")

print("--- Verify ---")
for line in ok:   print(f"  [OK]    {line}")
for line in warn: print(f"  [WARN]  {line}", file=sys.stderr)

try:
    sys.path.insert(0, ".")
    from park_term import ParkTerm  # noqa
    print("  [OK]    park_term import OK")
except Exception as e:
    print(f"  [FAIL]  park_term import: {e}", file=sys.stderr)
    sys.exit(1)
PY
}

# ---------------------------------------------------------------------------
# Sub-phase mode (--udev / --systemd / --udev-show / etc)
# ---------------------------------------------------------------------------
case "$PHASE" in
    udev)              phase_udev; exit 0 ;;
    udev-show)         phase_udev_show; exit 0 ;;
    udev-uninstall)    phase_udev_uninstall; exit 0 ;;
    systemd)           phase_systemd; exit 0 ;;
    systemd-uninstall) phase_systemd_uninstall; exit 0 ;;
esac

# ---------------------------------------------------------------------------
# Full setup (default)
# ---------------------------------------------------------------------------
step "PLsm - Unified setup"
echo "  Repo:   $REPO_DIR"
echo "  User:   $(whoami)"
echo "  Python: $(python3 --version 2>&1)"

if [ "$DO_APT"  -eq 1 ]; then phase_apt;  else step "[1/5] APT - SKIPPED"; fi
if [ "$DO_PIP"  -eq 1 ]; then phase_pip;  else step "[2/5] PIP - SKIPPED"; fi
if [ "$DO_YOLO" -eq 1 ]; then phase_yolo; else step "[3/5] YOLOv5 - SKIPPED"; fi

mkdir -p data/plates data/test_images data/models logs
ok "data/ + logs/ ready"

phase_verify

# Optional interactive: udev + systemd
if [ "$ASK_UDEV" -eq 1 ]; then
    echo ""
    read -p "[?] Cai dat camera udev mapping (fix cong USB vat ly)? [y/N] " ans
    if [[ "${ans:-}" =~ ^[Yy]$ ]]; then
        if [ "$EUID" -ne 0 ]; then
            warn "Phase udev can sudo. Chay lai: sudo bash setup.sh --udev"
        else
            phase_udev
        fi
    else
        info "Bo qua udev. Chay sau: sudo bash setup.sh --udev"
    fi
fi

if [ "$ASK_SYSTEMD" -eq 1 ]; then
    echo ""
    read -p "[?] Cai systemd auto-start (chay khi boot)? [y/N] " ans
    if [[ "${ans:-}" =~ ^[Yy]$ ]]; then
        if [ "$EUID" -ne 0 ]; then
            warn "Phase systemd can sudo. Chay lai: sudo bash setup.sh --systemd --user $TARGET_USER"
        else
            phase_systemd
        fi
    else
        info "Bo qua systemd. Chay sau: sudo bash setup.sh --systemd"
    fi
fi

step "DONE"
cat <<EOF
He thong san sang. Buoc tiep theo:

  1. (TUY CHON) Sua cau hinh: nano config/config.yaml
       - cameras.overview.device_id (DEV laptop dang la /dev/video2)
       - parking.mode: all | whitelist
  2. Chay thu manually:
       python3 main.py
       # Web: http://<ip-pi5>:5000
  3. Test full suite (KHONG can hardware - tat ca stub):
       bash run_tests.sh

Lenh quan ly:
  bash setup.sh --udev-show               # xem mapping camera
  sudo bash setup.sh --udev               # map lai camera
  sudo bash setup.sh --udev-uninstall     # go udev rule
  sudo bash setup.sh --systemd            # cai/restart systemd
  sudo bash setup.sh --systemd-uninstall  # go systemd
  sudo systemctl status parking_lot       # trang thai
  journalctl -u parking_lot -f            # log realtime
EOF
