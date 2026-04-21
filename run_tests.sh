#!/bin/bash
# Chay tat ca test cho he thong PLsm
set -e

cd "$(dirname "$0")"

echo "============================================"
echo "  PLsm - Test Suite"
echo "============================================"

echo ""
echo "--- [1/7] Database Tests ---"
python3 tests/test_db.py

echo ""
echo "--- [2/7] Detection Tests ---"
python3 tests/test_detection.py

echo ""
echo "--- [3/7] Hardware Tests (stub) ---"
python3 tests/test_hardware.py

echo ""
echo "--- [4/7] Plate Recognition Tests ---"
python3 tests/test_plate.py

echo ""
echo "--- [5/7] Pipeline Tests ---"
python3 tests/test_pipeline.py

echo ""
echo "--- [6/7] LED 7-segment (74HC595) Tests ---"
python3 tests/test_led_hc595.py

echo ""
echo "--- [7/7] Servo Controller Robustness Tests ---"
python3 tests/test_servo.py

echo ""
echo "============================================"
echo "  ALL TESTS PASSED"
echo "============================================"
