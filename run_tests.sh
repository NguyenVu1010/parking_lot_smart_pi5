#!/bin/bash
# Chay tat ca test cho he thong PLsm (15 file, 100+ tests).
# Tat ca test chay duoc tren may dev (khong can hardware) nho stub mode.
set -e

cd "$(dirname "$0")"

echo "============================================"
echo "  PLsm - Test Suite (2-gate architecture)"
echo "============================================"

run() {
    local idx="$1" name="$2" path="$3"
    echo ""
    echo "--- [$idx] $name ---"
    python3 "$path"
}

run  "1/15" "Database"                tests/test_db.py
run  "2/15" "Retention scheduler"     tests/test_retention.py
run  "3/15" "Camera (USB + Mock)"     tests/test_camera.py
run  "4/15" "Detection (parking)"     tests/test_detection.py
run  "5/15" "Hardware smoke"          tests/test_hardware.py
run  "6/15" "Servo + MultiServo"      tests/test_servo.py
run  "7/15" "LED 7-seg HC595"         tests/test_led_hc595.py
run  "8/15" "LCD I2C"                 tests/test_lcd.py
run  "9/15" "Gate Cluster"            tests/test_gate_cluster.py
run "10/15" "IR Trigger Handler"      tests/test_ir_trigger.py
run "11/15" "Plate Recognition"       tests/test_plate.py
run "12/15" "Plate Scanner"           tests/test_plate_scanner.py
run "13/15" "Yolov5 Recognizer"       tests/test_yolov5_recognizer.py
run "14/15" "Pipeline (parking + concurrent)"  tests/test_pipeline.py
run "15/15" "CNN Parking Detector"    tests/test_cnn_detector.py

echo ""
echo "============================================"
echo "  ALL TESTS PASSED"
echo "============================================"
