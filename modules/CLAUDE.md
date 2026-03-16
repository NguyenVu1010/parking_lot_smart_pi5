# Modules - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua tat ca module xu ly cua he thong PLsm.
Moi module la 1 class doc lap, co the test rieng.

## Tong quan modules

### camera_manager.py
- Class `CameraStream`: mo USB camera bang OpenCV trong thread rieng
  - `__init__(device_id, resolution)`: mo camera, bat dau thread
  - `read()`: tra ve frame moi nhat (non-blocking, thread-safe)
  - `release()`: dung thread, giai phong camera
  - `_reconnect()`: tu dong ket noi lai khi mat camera (3 lan, exponential backoff)
  - Auto-reconnect sau 30 lan fail lien tiep
- Class `MockCameraStream`: doc anh tu thu muc, cycle nhu video (debug mode)
  - `__init__(images_dir, resolution, fps)`: load tat ca .jpg/.png
  - `read()` / `release()`: cung API nhu CameraStream
  - Dung thay camera that khi `debug.enabled: true` trong config

### plate_recognition.py
- Class `BasePlateRecognizer` (ABC): base class cho moi backend OCR
  - `recognize(frame)`: pipeline chinh: detect -> crop -> OCR -> save anh
  - `_detect_plate(frame)` / `_read_plate(plate_img)`: abstract methods
- Class `ContourPlateDetector`: tim vung bien so bang contour analysis
  - `detect(frame)`: tra ve anh crop bien so hoac None
  - `detect_with_bbox(frame)`: tra ve (crop, (x,y,w,h)) - co toa do bbox
  - 2-pass detection: 4-vertex contour truoc, bbox fallback sau
  - Gioi han area: 0.2%-8% frame, aspect ratio: 1.5-6.0
- Class `TesseractRecognizer`: OCR bang Tesseract
  - `_preprocess(plate_img)`: tra ve LIST 4 anh (Otsu, CLAHE+Otsu, Adaptive, Inverted+Dilate)
  - `_read_plate(plate_img)`: thu tat ca preprocessing x PSM modes, chon ket qua tot nhat
  - Tu dong chon PSM 6 (block/2 dong) hay PSM 7 (1 dong) theo aspect ratio
  - Ket hop image_to_string + image_to_data de tang do chinh xac
- Class `ONNXRecognizer`: OCR bang ONNX models (YOLOv8n detect + CRNN OCR)
  - Fallback ve ContourPlateDetector neu khong co model file
- Factory: `create_recognizer(backend="tesseract"|"onnx", **kwargs)`

### direction_detector.py
- Class `DirectionDetector`: xac dinh xe VAO hay RA
  - `__init__(line_a_y, line_b_y, min_contour_area)`: 2 virtual line
  - `detect(frame)`: tra ve "IN", "OUT", hoac None
  - `reset()`: xoa trang thai tracking
  - Dung `cv2.createBackgroundSubtractorMOG2()` phat hien chuyen dong
  - Theo doi centroid: cat A roi B = IN, cat B roi A = OUT

### parking_detector.py
- Class `ParkingDetector`: phat hien cho trong/da do
  - `__init__(spots_config, threshold)`: nhan ROI tu parking_map.json
  - `detect(frame)`: phan tich tat ca spots, tra ve list dicts
  - `count_free(results)`: static method dem cho trong
  - Canny edge density trong ROI: nhieu edge = co xe, it edge = trong

### servo_controller.py
- Class `ServoController`: dieu khien barrier servo PWM
  - `__init__(pin, open_angle, close_angle, hold_time)`
  - `open_barrier()`: quay den open_angle, tu dong dong sau hold_time giay
  - `close_barrier()`: quay ve close_angle, huy timer
  - `cleanup()`: dong barrier, giai phong GPIO
  - Dung `gpiozero.AngularServo`, stub mode khi khong co hardware

### display_controller.py
- Class `DisplayController`: dieu khien 2-digit 7-segment LED qua 74HC595
  - `__init__(data_pin, clock_pin, latch_pin, dig1_pin, dig2_pin)`
  - `show_number(n)`: hien so 0-99 (clamp)
  - `clear()` / `cleanup()`: tat LED, dung thread, giai phong GPIO
  - `_shift_out(data)`: shift 8 bits MSB first + latch
  - `_multiplex_loop()`: daemon thread, luan phien 2 digit ~100Hz
  - Dung `gpiozero.OutputDevice`, stub mode khi khong co hardware

## Quy tac code trong modules
- Moi module PHAI co `if __name__ == "__main__"` de test doc lap
- Tat ca class PHAI nhan config tu constructor (khong hardcode)
- Dung `logging` module, KHONG dung print() trong production
- Thread-safe: moi thao tac anh huong shared state phai co lock
- Xu ly exception day du, log loi, KHONG de crash chuong trinh chinh
- Graceful degradation: chay stub mode khi khong co hardware (gpiozero missing)
- Docstring cho moi class va method public
