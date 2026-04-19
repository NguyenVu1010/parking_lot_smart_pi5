#!/bin/bash
# Chay tat ca test cho he thong PLsm
set -e

cd "$(dirname "$0")"

echo "============================================"
echo "  PLsm - Test Suite"
echo "============================================"

echo ""
echo "--- [1/6] Database Tests ---"
python3 tests/test_db.py

echo ""
echo "--- [2/6] Detection Tests ---"
python3 tests/test_detection.py

echo ""
echo "--- [3/6] Hardware Tests (stub) ---"
python3 tests/test_hardware.py

echo ""
echo "--- [4/6] Plate Recognition Tests ---"
python3 tests/test_plate.py

echo ""
echo "--- [5/6] Pipeline Tests ---"
python3 tests/test_pipeline.py

echo ""
echo "--- [6/6] LED 7-segment (TM1637) Tests ---"
python3 tests/test_led_tm1637.py

echo ""
echo "============================================"
echo "  ALL TESTS PASSED"
echo "============================================"
