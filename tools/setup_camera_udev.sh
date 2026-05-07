#!/bin/bash
# setup_camera_udev.sh - Map USB physical port -> /dev/cam_<role> symlink
#
# Pi 5 co 4 cong USB vat ly (2x USB 3.0 + 2x USB 2.0), moi cong co duong
# kernel path on dinh (vd "1-1.1", "1-1.2", "2-1", "2-2"). Script nay:
#   1. Yeu cau ban cam tung camera vao cong USB ban muon dung lam role
#      (gate_in, gate_out, overview).
#   2. Doc /dev/video* moi xuat hien -> lay KERNELS path.
#   3. Sinh /etc/udev/rules.d/99-parking-cameras.rules.
#   4. Reload udev -> /dev/cam_gate_in / cam_gate_out / cam_overview san sang.
#
# Sau khi setup, doi cong cam => symlink van tro toi cong vat ly da chon
# qua udev (cam vao cong khac thi symlink khong xuat hien -> tu nhac ban
# cam dung).
#
# Usage:
#   sudo bash tools/setup_camera_udev.sh                 # interactive
#   sudo bash tools/setup_camera_udev.sh --uninstall     # xoa rule
#   sudo bash tools/setup_camera_udev.sh --show          # xem trang thai
#
# Sau khi chay xong, sua config/config.yaml:
#   cameras.gate_in.device_id: /dev/cam_gate_in
#   cameras.gate_out.device_id: /dev/cam_gate_out
#   cameras.overview.device_id: /dev/cam_overview

set -euo pipefail

RULE_FILE="/etc/udev/rules.d/99-parking-cameras.rules"
ROLES=("gate_in" "gate_out" "overview")

require_root() {
    if [ "$EUID" -ne 0 ]; then
        echo "[FAIL] Phai chay voi sudo: sudo bash $0"
        exit 1
    fi
}

list_videos() {
    find /dev -maxdepth 1 -name 'video*' 2>/dev/null | sort
}

# Lay USB kernel path tu interface tang gan device nhat
# (vd "1-1.1:1.0" - cong 1.1 cua hub 1, USB interface 1.0)
get_kernels() {
    udevadm info -a -n "$1" 2>/dev/null \
        | grep -oE 'KERNELS=="[0-9]+-[0-9.]+:[0-9.]+"' \
        | head -1 \
        | sed -E 's/.*KERNELS=="([^"]+)".*/\1/'
}

cmd_show() {
    echo "=== Current camera mapping ==="
    if [ -f "$RULE_FILE" ]; then
        echo "Rule file: $RULE_FILE"
        echo "----"
        cat "$RULE_FILE"
        echo "----"
    else
        echo "(rule file chua co - chay setup truoc)"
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

cmd_uninstall() {
    require_root
    if [ -f "$RULE_FILE" ]; then
        rm -f "$RULE_FILE"
        echo "[OK] Removed $RULE_FILE"
        udevadm control --reload-rules
        udevadm trigger --action=add --subsystem-match=video4linux
        echo "[OK] udev reloaded"
    else
        echo "[--] $RULE_FILE khong ton tai"
    fi
}

cmd_setup() {
    require_root

    echo "=== PLsm: Map camera USB ports -> /dev/cam_<role> ==="
    echo ""
    echo "Quy trinh:"
    echo "  1. Rut TAT CA camera ra khoi Pi."
    echo "  2. Voi tung role (gate_in, gate_out, overview), script nhac ban"
    echo "     cam camera vao cong USB ban muon co dinh cho role do."
    echo "  3. Script doc /dev/video* moi -> lay KERNELS path -> ghi rule."
    echo ""
    echo "Tip: dat label vat ly tren cong USB cua Pi5 ngay khi cam, de sau"
    echo "     nay khi reboot ban biet cong nao gan voi role nao."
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
            echo "[--] Bo qua $role"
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
            echo "[FAIL] Khong phat hien camera moi sau 10s. Bo qua $role."
            echo ""
            continue
        fi

        KERNELS=$(get_kernels "$NEW")
        if [ -z "$KERNELS" ]; then
            echo "[FAIL] Khong lay duoc KERNELS cho $NEW. Bo qua."
            echo ""
            continue
        fi

        ROLE_KERNELS[$role]=$KERNELS
        ROLE_DEV[$role]=$NEW
        echo "[OK] $role: $NEW (KERNELS=$KERNELS)"
        echo ""
    done

    if [ ${#ROLE_KERNELS[@]} -eq 0 ]; then
        echo "[FAIL] Khong co role nao duoc map. KHONG ghi rule file."
        exit 1
    fi

    # Check trung KERNELS (user cam 2 cam vao cung 1 cong)
    declare -A SEEN
    for role in "${ROLES[@]}"; do
        k="${ROLE_KERNELS[$role]:-}"
        [ -z "$k" ] && continue
        if [ -n "${SEEN[$k]:-}" ]; then
            echo "[FAIL] $role va ${SEEN[$k]} cung KERNELS=$k - chac la cam"
            echo "       cung 1 cong. Hay chay lai script + cam khac cong."
            exit 1
        fi
        SEEN[$k]=$role
    done

    {
        echo "# Auto-generated by tools/setup_camera_udev.sh on $(date)"
        echo "# Map USB physical port -> /dev/cam_<role> symlink"
        echo "# Doi mapping: chay lai script."
        echo "# Go bo: sudo bash tools/setup_camera_udev.sh --uninstall"
        echo ""
        for role in "${ROLES[@]}"; do
            kernels="${ROLE_KERNELS[$role]:-}"
            [ -z "$kernels" ] && continue
            echo "SUBSYSTEM==\"video4linux\", KERNELS==\"$kernels\", ATTR{index}==\"0\", SYMLINK+=\"cam_$role\""
        done
    } > "$RULE_FILE"
    chmod 644 "$RULE_FILE"
    echo "[OK] Wrote $RULE_FILE"

    echo "[*] Reload udev rules..."
    udevadm control --reload-rules
    udevadm trigger --action=add --subsystem-match=video4linux
    sleep 2

    echo ""
    echo "=== Verify symlinks ==="
    OK_COUNT=0
    for role in "${ROLES[@]}"; do
        [ -z "${ROLE_KERNELS[$role]:-}" ] && continue
        if [ -e "/dev/cam_$role" ]; then
            target=$(readlink -f "/dev/cam_$role")
            echo "[OK] /dev/cam_$role -> $target"
            OK_COUNT=$((OK_COUNT + 1))
        else
            echo "[WARN] /dev/cam_$role: chua xuat hien (kiem tra lai)"
        fi
    done

    echo ""
    if [ "$OK_COUNT" -gt 0 ]; then
        echo "=== Buoc ke tiep ==="
        echo "1. Sua config/config.yaml (neu chua):"
        echo "     cameras.gate_in.device_id: /dev/cam_gate_in"
        echo "     cameras.gate_out.device_id: /dev/cam_gate_out"
        echo "     cameras.overview.device_id: /dev/cam_overview"
        echo "2. Restart app:"
        echo "     sudo systemctl restart parking_lot"
        echo "3. Verify:"
        echo "     sudo bash tools/setup_camera_udev.sh --show"
    fi
}

# ----- Dispatch -----
case "${1:-setup}" in
    --uninstall|-u) cmd_uninstall ;;
    --show|-s)      cmd_show ;;
    --help|-h)
        grep '^#' "$0" | head -30 | sed 's/^# \?//'
        ;;
    setup|"")       cmd_setup ;;
    *)
        echo "Unknown arg: $1"
        echo "Usage: sudo bash $0 [--uninstall | --show | --help]"
        exit 2
        ;;
esac
