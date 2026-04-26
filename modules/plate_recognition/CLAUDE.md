# Module plate_recognition - Huong dan cho sub-agent

## Pham vi
Nhan dien bien so xe Viet Nam tu frame camera. Modular: nhieu backend OCR.
Default backend hien tai: **yolov5** (PyTorch + 2 nano model .pt).

## Cau truc
```
plate_recognition/
├── __init__.py                  # export tat ca classes + create_recognizer()
├── base.py                      # BasePlateRecognizer (ABC) + recognize() + read_plate()
├── contour_detector.py          # ContourPlateDetector (shared, fallback cho ONNX)
├── tesseract_recognizer.py      # TesseractRecognizer
├── onnx_recognizer.py           # ONNXRecognizer (YOLOv8n + CRNN)
├── yolov5_recognizer.py         # Yolov5Recognizer (default, 2 nano .pt)
├── _yolov5_helpers.py           # deskew + parse_plate_from_chars (1-dong/2-dong)
├── factory.py                   # create_recognizer(backend, **kwargs)
└── CLAUDE.md
```

## Class chinh

### `BasePlateRecognizer` (ABC)
- `__init__(plates_dir="data/plates/")`: tao thu muc luu anh bien so
- `_detect_plate(frame) -> np.ndarray | None` (abstract)
- `_read_plate(plate_img) -> (text, confidence) | None` (abstract)
- `read_plate(plate_img)`: public alias delegate sang `_read_plate` (de web server / external code goi)
- `recognize(frame) -> dict | None`: pipeline detect -> crop -> OCR -> save anh

### `ContourPlateDetector`
- `detect(frame)`: tra ve anh crop bien so hoac None
- `detect_with_bbox(frame)`: tra ve `(crop, (x,y,w,h))` - co toa do bbox
- 2-pass detection: 4-vertex contour truoc, bbox fallback sau
- Gioi han area: 0.2%-8% frame, aspect ratio: 1.5-6.0

### `TesseractRecognizer(BasePlateRecognizer)`
- OCR bang Tesseract (nhe ~50MB RAM)
- `_preprocess(plate_img)` tra LIST 4 anh: Otsu, CLAHE+Otsu, Adaptive, Inverted+Dilate
- Tu dong chon PSM 6 (block/2 dong) hay PSM 7 (1 dong) theo aspect ratio
- Ket hop image_to_string + image_to_data de tang chinh xac

### `ONNXRecognizer(BasePlateRecognizer)`
- Dung 2 ONNX model: YOLOv8n detect + CRNN OCR
- Fallback ve `ContourPlateDetector` neu khong co model file
- Chinh xac cao (>90%), toc do nhanh (~200ms tren Pi 5)

### `Yolov5Recognizer(BasePlateRecognizer)` - DEFAULT
- 2 model PyTorch (.pt) nano qua package `yolov5`
  - `data/models/LP_detector_nano_61.pt` (~3.7MB) - phat hien vung bien so
  - `data/models/LP_ocr_nano_62.pt` (~4MB) - phat hien ky tu
- `__init__(detect_model, ocr_model, ocr_conf=0.60, deskew_attempts=4, plates_dir)`
- Thread-safe via `threading.Lock` (PyTorch model KHONG inherently thread-safe)
- Graceful: thieu deps/model -> log error, set `_available=False`, recognize() tra None
- Hieu nang Pi 5: ~0.5-1 FPS full pipeline, RAM ~600MB voi 2 model nano
- Setup: `bash tools/setup_yolov5_pi5.sh` (cai torch CPU + yolov5 package)
- Helpers o `_yolov5_helpers.py`:
  - `deskew(img, change_contrast, center_thres)`: CLAHE + Hough lines + rotate
  - `parse_plate_from_chars(yolo_results)`: phan biet 1-dong / 2-dong, sort theo x

### Factory
- `create_recognizer(backend="tesseract"|"onnx"|"yolov5", **kwargs)`
- Raise `ValueError` neu backend khong hop le

## Quy tac mo rong
- Backend moi (PaddleOCR, EasyOCR, ...) tao file `<name>_recognizer.py` ke thua `BasePlateRecognizer`
- Dang ky vao `factory.py::create_recognizer` + `__init__.py`
- Phai thread-safe: nhieu thread co the goi `recognize()` cung luc
- Anh bien so luu voi format `{timestamp}_{plate_number}.jpg` trong `plates_dir`
- Backend nang (load PyTorch/ONNX) phai graceful degradation: thieu deps/model -> `_available=False`, KHONG raise
