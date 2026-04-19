#!/bin/bash
# Chay tat ca test cho he thong PLsm
set -e

cd "$(dirname "$0")"

echo "============================================"
echo "  PLsm - Test Suite"
echo "============================================"

echo ""
echo "--- [1/4] Database Tests ---"
python3 tests/test_db.py

echo ""
echo "--- [2/4] Detection Tests ---"
python3 tests/test_detection.py

echo ""
echo "--- [3/4] Hardware Tests (stub) ---"
python3 tests/test_hardware.py

echo ""
echo "--- [4/4] Plate Recognition Tests ---"
python3 tests/test_plate.py

echo ""
echo "--- [5/5] Pipeline Tests ---"
python3 tests/test_pipeline.py

echo ""
echo "============================================"
echo "  ALL TESTS PASSED"
echo "============================================"
