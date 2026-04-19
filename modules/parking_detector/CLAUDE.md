# Module parking_detector - Huong dan cho sub-agent

## Pham vi
Phat hien trang thai cho do xe (trong/da do) tu frame camera toan canh.

## Cau truc
```
parking_detector/
├── __init__.py             # export BaseParkingDetector, EdgeParkingDetector
├── base.py                 # BaseParkingDetector (ABC) + count_free()
├── edge_detector.py        # EdgeParkingDetector - Canny edge density
└── CLAUDE.md
```

## Class chinh

### `BaseParkingDetector` (ABC)
- `__init__(spots_config)`: nhan list dict ROI (`id`, `label`, `x1`, `y1`, `x2`, `y2`)
- `detect(frame) -> list[dict]` (abstract): tra ve list dict `{id, label, is_occupied}`
- `count_free(results) -> int` (staticmethod): dem so cho trong

### `EdgeParkingDetector(BaseParkingDetector)`
- `__init__(spots_config, threshold=50)`: nguong edge count de coi la da do
- Pipeline: grayscale -> GaussianBlur -> crop ROI -> Canny(50,150) -> count non-zero
- Phu hop bai do co mat dat dong nhat

## Quy tac mo rong
- Backend moi (YOLO, CNN classifier, ...) tao file `<name>_detector.py` ke thua `BaseParkingDetector`
- Ket qua detect phai la list dict voi keys: `id`, `label`, `is_occupied`
- Khong duoc modify `spots_config` (doc only)
- `count_free()` dung chung - khong override
