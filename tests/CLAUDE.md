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
- Direction Detector (4 tests): detect IN, OUT, no motion, reset
- Parking Detector (3 tests): all free, some occupied, count free
- Dung frame gia (numpy array) de test logic, khong can camera

### test_hardware.py (4 tests)
- `test_servo_init`: khoi tao ServoController (stub mode khi khong co GPIO)
- `test_servo_open_close`: open/close barrier khong crash
- `test_display_init`: khoi tao DisplayController 74HC595
- `test_display_show_number`: hien so 0-99, edge cases (-1, 100)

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

## Quy tac test
- Moi test file chay doc lap: `python3 tests/test_xxx.py`
- KHONG can phan cung that - tat ca module co stub/fallback mode
- Dung `sys.path.insert` de import tu thu muc goc
- In `[PASS]` hoac `[SKIP]` cho moi test
- Ket thuc bang `=== All xxx tests passed ===`
- Test tren Pi 5: tat ca 23+ tests phai PASS (tru SKIP khi thieu dependency)
