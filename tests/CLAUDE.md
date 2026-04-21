# Tests - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua tat ca test cho he thong PLsm.
Chay toan bo: `bash run_tests.sh` hoac tung file: `python3 tests/test_db.py`

## Cac file test

### test_db.py (5 tests)
- `test_init_db`: tao CSV files voi header
- `test_vehicles_crud`: them/xoa/kiem tra whitelist
- `test_parking_log`: ghi log IN/OUT, kiem tra active vehicles
- `test_parking_spots`: khoi tao spots, update trang thai, dem cho trong
- `test_thread_safety`: doc/ghi CSV tu nhieu thread dong thoi

### test_detection.py (7 tests)
- Direction Detector (4 tests): detect IN, OUT, no motion, reset (`MOG2DirectionDetector`)
- Parking Detector (3 tests): all free, some occupied, count free (`EdgeParkingDetector`)
- Dung frame gia (numpy array) de test logic, khong can camera

### test_hardware.py (6 tests)
- `test_servo_init`: khoi tao BarrierServo (stub mode khi khong co GPIO/pin factory)
- `test_servo_open_close`: open/close barrier khong crash
- `test_servo_set_angle_generic`: PWMServoController nhan name + set_angle generic
- `test_servo_base_validates_name`: BaseServoController reject name rong/None
- `test_display_init`: khoi tao HC595Display
- `test_display_show_number`: hien so 0-99, edge cases (-1, 100, None)

### test_plate.py (6 tests)
- `test_contour_detector_finds_plate`: phat hien bien so tren anh gia
- `test_contour_detector_no_plate`: khong false positive
- `test_contour_detector_aspect_ratio`: loc ty le sai
- `test_base_class_interface`: kiem tra abstract methods
- `test_create_recognizer_invalid`: factory reject backend sai
- `test_recognizer_pipeline`: end-to-end OCR (SKIP neu khong co Tesseract)

### test_pipeline.py (9 tests)
- Gate Pipeline (5 tests): vehicle in, out, whitelist denied/allowed, full parking
- Parking Pipeline (1 test): detect spots va cap nhat display
- Integration (3 tests): direction->gate flow, full in/out cycle, concurrent pipelines

### test_led_hc595.py (16 tests)
- Init validation: pin type/range/duplicate, num_digits [1, 16], retry counts
- Variable digit count (1..16)
- Method robustness: show_number/show_hex/show_text no raise on bad input
- Stub mode buffer update
- Cleanup idempotent, context manager (normal + exception)
- Concurrent writes tu 8 thread
- Protocol (FakeChain mo phong dung 74HC595):
  - Shift MSB first, 4-digit chain: chip[0] nearest Pi = leftmost digit
  - reverse_order=True: flip byte order
  - common_anode: segment byte bi invert
  - cleanup() shift blank + load tat LED truoc khi close GPIO
- Auto-degrade sau N loi lien tiep
- Pin-in-use exception handled gracefully

## Quy tac test
- Moi test file chay doc lap: `python3 tests/test_xxx.py`
- KHONG can phan cung that - tat ca module co stub/fallback mode
- Dung `sys.path.insert` de import tu thu muc goc
- In `[PASS]` hoac `[SKIP]` cho moi test
- Ket thuc bang `=== All xxx tests passed ===`
- Test tren Pi 5: tat ca 50+ tests phai PASS (tru SKIP khi thieu dependency)
