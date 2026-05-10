#!/bin/bash
# Pipeline tự động: sync data Pi5 -> fine-tune local -> deploy lên Pi5 -> restart service
#
# Usage:
#   bash tools/sync_train_deploy.sh                    # default: fine-tune existing
#   bash tools/sync_train_deploy.sh --scratch          # train tu ImageNet pretrained (khong fine-tune)
#   bash tools/sync_train_deploy.sh --epochs 10 --lr 5e-5
#
# Yeu cau: passwordless SSH den pi5@raspberrypi.local

set -e
trap 'echo; echo "[!] Pipeline FAILED tai dong $LINENO"; exit 1' ERR

PI_HOST="${PI_HOST:-pi5@raspberrypi.local}"
PI_REPO="${PI_REPO:-/home/pi5/workspace/parking_lot_smart_pi5}"
LOCAL_REPO="$(cd "$(dirname "$0")/.." && pwd)"

cd "$LOCAL_REPO"

# Parse args
MODE="finetune"
EXTRA_ARGS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        --scratch) MODE="scratch"; shift;;
        *) EXTRA_ARGS+=("$1"); shift;;
    esac
done

echo "============================================================"
echo "  PLsm Train+Deploy Pipeline"
echo "  Local repo: $LOCAL_REPO"
echo "  Pi5 host:   $PI_HOST"
echo "  Mode:       $MODE"
echo "============================================================"

# === Step 1: Sync data Pi5 -> local ===
echo
echo "[1/4] Sync training data from Pi5..."
mkdir -p data/training_real/{empty,occupied}
rsync -av "${PI_HOST}:${PI_REPO}/data/training_real/empty/"    data/training_real/empty/    | tail -3
rsync -av "${PI_HOST}:${PI_REPO}/data/training_real/occupied/" data/training_real/occupied/ | tail -3

EMPTY_COUNT=$(ls data/training_real/empty/*.jpg 2>/dev/null | wc -l)
OCC_COUNT=$(ls data/training_real/occupied/*.jpg 2>/dev/null | wc -l)
TOTAL=$((EMPTY_COUNT + OCC_COUNT))
echo "  empty=$EMPTY_COUNT  occupied=$OCC_COUNT  total=$TOTAL"

if [[ $TOTAL -lt 10 ]]; then
    echo "[!] Khong du data (toi thieu 10). Bo qua train."
    exit 1
fi

# === Step 2: Train ===
echo
if [[ "$MODE" == "scratch" ]]; then
    echo "[2/4] Train tu ImageNet pretrained..."
    python3 tools/train_parking_classifier.py \
        --data data/training_real \
        --batch 8 --epochs 10 --val-split 0.2 "${EXTRA_ARGS[@]}"
else
    echo "[2/4] Fine-tune existing model..."
    if [[ ! -f data/models/parking_classifier.pt ]]; then
        echo "[!] Khong co model cu, fall back train scratch"
        python3 tools/train_parking_classifier.py \
            --data data/training_real --batch 8 --epochs 10 --val-split 0.2
    else
        python3 tools/finetune_parking_classifier.py \
            --data data/training_real \
            --batch 8 --epochs 8 --lr 5e-5 --val-split 0.2 "${EXTRA_ARGS[@]}"
    fi
fi

# === Step 3: Deploy model to Pi5 ===
echo
echo "[3/4] Deploy model + meta lên Pi5..."
scp data/models/parking_classifier.pt \
    data/models/parking_classifier_meta.json \
    "${PI_HOST}:${PI_REPO}/data/models/"

# === Step 4: Restart Pi5 service ===
echo
echo "[4/4] Restart Pi5 service..."
ssh "$PI_HOST" 'sudo systemctl restart parking_lot && sleep 10 && systemctl is-active parking_lot'

# Verify
echo
echo "[*] Verify CNN load..."
ssh "$PI_HOST" "tail -50 ${PI_REPO}/logs/app.log | grep -iE '(cnn|classifier)' | grep -v DEBUG | tail -4"
echo
echo "[*] Live API status..."
ssh "$PI_HOST" 'curl -s http://localhost:5000/api/status' | python3 -c "
import json, sys
d = json.load(sys.stdin)
print(f'  recognizer={d[\"recognizer_available\"]}  free={d[\"free_spots\"]}/{d[\"total_spots\"]}')
"

echo
echo "============================================================"
echo "  PIPELINE DONE"
echo "============================================================"
