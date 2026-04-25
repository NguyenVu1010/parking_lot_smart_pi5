# Module plate_recognition - Huong dan cho sub-agent

## Pham vi
Nhan dien bien so xe Viet Nam tu frame camera. Modular: nhieu backend OCR.

## Cau truc
```
plate_recognition/
├── __init__.py                  # export tat ca classes + create_recognizer()
├── base.py                      # BasePlateRecognizer (ABC) + recognize() pipeline
├── contour_detector.py          # ContourPlateDetector (shared, dung cho ca 2 backend)
├── tesseract_recognizer.py      # TesseractRecognizer
├── onnx_recognizer.py           # ONNXRecognizer (YOLOv8n + CRNN)
├── factory.py                   # create_recognizer(backend, **kwargs)
└── CLAUDE.md
```

## Class chinh

### `BasePlateRecognizer` (ABC)
- `__init__(plates_dir="data/plates/")`: tao thu muc luu anh bien so
- `_detect_plate(frame) -> np.ndarray | None` (abstract)
- `_read_plate(plate_img) -> (text, confidence) | None` (abstract)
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

### Factory
- `create_recognizer(backend="tesseract"|"onnx", **kwargs)`
- Raise `ValueError` neu backend khong hop le

## Quy tac mo rong
- Backend moi (PaddleOCR, EasyOCR, ...) tao file `<name>_recognizer.py` ke thua `BasePlateRecognizer`
- Dang ky vao `factory.py::create_recognizer` + `__init__.py`
- Phai thread-safe: nhieu thread co the goi `recognize()` cung luc
- Anh bien so luu voi format `{timestamp}_{plate_number}.jpg` trong `plates_dir`
