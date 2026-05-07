#!/bin/bash
# Cai dat parking_lot.service vao systemd va enable auto-start.
#
# Idempotent: chay nhieu lan an toan. Disable + reload truoc khi cai lai.
#
# Usage:
#   sudo bash tools/install_systemd.sh           # cai + enable + start
#   sudo bash tools/install_systemd.sh --user X  # override user (default: SUDO_USER hoac $USER)
#   sudo bash tools/install_systemd.sh --uninstall  # stop + disable + remove

set -euo pipefail

if [ "$EUID" -ne 0 ]; then
    echo "[FAIL] Phai chay voi sudo: sudo bash tools/install_systemd.sh"
    exit 1
fi

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
TEMPLATE="$REPO_DIR/parking_lot.service"
TARGET="/etc/systemd/system/parking_lot.service"

# Default user: SUDO_USER (real user khi chay sudo) > $USER > "pi5"
TARGET_USER="${SUDO_USER:-${USER:-pi5}}"
UNINSTALL=0

while [ $# -gt 0 ]; do
    case "$1" in
        --user)      TARGET_USER="$2"; shift 2 ;;
        --uninstall) UNINSTALL=1; shift ;;
        --help|-h)
            grep '^#' "$0" | head -10 | sed 's/^# \?//'
            exit 0 ;;
        *) echo "Unknown arg: $1"; exit 2 ;;
    esac
done

if [ "$UNINSTALL" -eq 1 ]; then
    echo "[*] Uninstalling parking_lot.service..."
    systemctl stop parking_lot 2>/dev/null || true
    systemctl disable parking_lot 2>/dev/null || true
    rm -f "$TARGET"
    systemctl daemon-reload
    echo "[OK] parking_lot.service da go bo"
    exit 0
fi

if [ ! -f "$TEMPLATE" ]; then
    echo "[FAIL] Khong tim thay $TEMPLATE"
    exit 1
fi

if ! id -u "$TARGET_USER" >/dev/null 2>&1; then
    echo "[FAIL] User '$TARGET_USER' khong ton tai. Dung --user de chi dinh."
    exit 1
fi

echo "[*] Cai parking_lot.service:"
echo "    user        = $TARGET_USER"
echo "    repo_dir    = $REPO_DIR"
echo "    target      = $TARGET"

# Render template -> target (replace placeholder)
sed -e "s|__USER__|$TARGET_USER|g" \
    -e "s|__REPO_DIR__|$REPO_DIR|g" \
    "$TEMPLATE" > "$TARGET"
chmod 644 "$TARGET"
echo "[OK] Wrote $TARGET"

# Reload + enable + (re)start
systemctl daemon-reload
systemctl enable parking_lot
echo "[OK] Enabled (auto-start on boot)"

if systemctl is-active --quiet parking_lot; then
    systemctl restart parking_lot
    echo "[OK] Restarted (was running)"
else
    systemctl start parking_lot
    echo "[OK] Started"
fi

sleep 2
if systemctl is-active --quiet parking_lot; then
    echo "[OK] parking_lot.service is RUNNING"
    echo ""
    echo "Kiem tra:"
    echo "  systemctl status parking_lot"
    echo "  journalctl -u parking_lot -f          # live log"
    echo "  tail -f $REPO_DIR/logs/app.log        # app log"
else
    echo "[WARN] Service KHONG running - kiem tra log:"
    echo "  systemctl status parking_lot"
    echo "  journalctl -u parking_lot -n 50 --no-pager"
    exit 1
fi
