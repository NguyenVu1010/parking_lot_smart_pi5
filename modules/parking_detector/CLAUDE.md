# Module parking_detector - Huong dan cho sub-agent

## Pham vi
Phat hien trang thai cho do xe (trong/da do) tu frame camera toan canh.

## Cau truc
```
parking_detector/
├── __init__.py             # export Base, Edge, CNN + create_detector factory
├── base.py                 # BaseParkingDetector (ABC) + count_free()
├── edge_detector.py        # EdgeParkingDetector - Canny edge density (NHE)
├── cnn_detector.py         # CNNParkingDetector - MobileNetV3 binary (ROBUST)
└── CLAUDE.md
```

## Factory

```python
from modules.parking_detector import create_detector
det = create_detector("edge", spots_config=spots, threshold=50)
det = create_detector("cnn",  spots_config=spots,
                              model_path="data/models/parking_classifier.pt",
                              confidence_threshold=0.5, image_size=64)
```

Switch backend qua config: `detection.backend: edge|cnn`.

## Class chinh

### `BaseParkingDetector` (ABC)
- `__init__(spots_config)`: nhan list dict ROI
- `detect(frame) -> list[dict]` (abstract): tra ve list dict `{id, label, is_occupied}`
- `count_free(results) -> int` (staticmethod): dem so cho trong

### `EdgeParkingDetector(BaseParkingDetector)`
Schema spot (chinh thuc):
```python
{
  "id": int,
  "label": str,
  "polygon": [[x, y], [x, y], [x, y], ...],   # >= 3 dinh, image-space pixel
  # Auto-tinh sau validate:
  "x1": int, "y1": int, "x2": int, "y2": int,  # bbox cho UI table + legacy
}
```

**Backward compat**: spot chi co `x1/y1/x2/y2` (khong co `polygon`) -> tu dong
upgrade thanh 4-vertex polygon CW tu top-left khi `validate_spots()` /
`__init__()` / `update_spots()` chay.

API:
- `__init__(spots_config, threshold=50)`: validate + auto-upgrade. Threshold
  = nguong edge count de coi spot da do (tinh trong polygon mask).
- `detect(frame) -> list[dict]`: pipeline grayscale -> blur -> bbox crop ->
  Canny(50,150) -> **fillPoly mask theo polygon** -> count non-zero trong mask.
  Polygon mask loai bo edge ngoai polygon nhung trong bbox -> chinh xac voi
  o do xeo / hinh khong vuong.
- `update_spots(new_spots) -> int`: validate + atomic swap (thread-safe).
- `update_threshold(t) -> int`: atomic swap threshold.
- `validate_spots(spots) -> list[dict]` (static): validate + auto-upgrade rect.
  Reject: <3 dinh, dup id/label, negative coord, bbox <2px, malformed point.

Thread-safety: `_lock` chi giu khi swap config/threshold; Canny chay ngoai
lock -> WebThread update khong block ParkingThread detect().

### `CNNParkingDetector(BaseParkingDetector)`

MobileNetV3-Small binary classifier (empty/occupied) per ROI polygon.

API (compatible voi Edge - cung interface):
- `__init__(spots_config, model_path, confidence_threshold=0.5, image_size=64, device="cpu")`
- `update_spots(...)`, `update_threshold(t)` (threshold = `confidence * 100`, range 0..100)
- `detect(frame)`: extract polygon ROI -> mask -> resize -> batch infer ->
  return `{id, label, is_occupied, edge_count (=conf*100), confidence, model_status}`
- `is_ready: bool` - True neu model loaded thanh cong
- `model_status` per spot: `ok` / `not_loaded` / `out_of_frame` / `infer_error`

Performance:
- Laptop CPU: ~17ms / 10 spots batch (steady-state)
- Pi5 CPU FP32: ~30-50ms / 10 spots (estimated)
- RAM: ~30-50MB

Workflow tao model:
1. `python3 tools/generate_synthetic_parking_data.py` - sinh 2000 anh tong hop
2. `python3 tools/train_parking_classifier.py` - train MobileNetV3-Small
   8 epoch (~20s laptop CPU) -> `data/models/parking_classifier.pt`
   + `parking_classifier_meta.json` (norm + classes + val_acc)
3. Doi config: `detection.backend: cnn`
4. Restart app

Site-specific tuning: replace synthetic data bang anh thuc tu site
(crop ROI tu snapshot polygon + label empty/occupied) -> re-train.

## Quy tac mo rong
- Backend moi (YOLO car, ResNet, ...) tao file `<name>_detector.py` ke thua `BaseParkingDetector`
- Dang ky vao `__init__.py` (factory + lazy import neu nang dependencies)
- Ket qua detect phai la list dict voi keys: `id`, `label`, `is_occupied`
- Khuyen nghi them `edge_count` (hoac equivalent) cho UI tune threshold
  (CNN dung confidence * 100 lam edge_count tuong duong cho UI compat)
- `count_free()` dung chung - khong override
