# Module direction_detector - Huong dan cho sub-agent

## Pham vi
Phat hien huong di chuyen cua xe (VAO/RA) tu video frame camera cong.

## Cau truc
```
direction_detector/
├── __init__.py             # export BaseDirectionDetector, MOG2DirectionDetector
├── base.py                 # BaseDirectionDetector (ABC)
├── mog2_detector.py        # MOG2DirectionDetector - bg subtraction + 2 virtual line
└── CLAUDE.md
```

## Class chinh

### `BaseDirectionDetector` (ABC)
- `detect(frame) -> "IN" | "OUT" | None` (abstract)
- `reset()`: xoa state tracking, default no-op

### `MOG2DirectionDetector(BaseDirectionDetector)`
- `__init__(line_a_y=200, line_b_y=400, min_contour_area=3000)`
- Dung `cv2.createBackgroundSubtractorMOG2()` phat hien chuyen dong
- Track centroid: cat line A roi B = IN, cat B roi A = OUT
- `_MATCH_DISTANCE = 50` pixel: gioi han ghep centroid voi object da theo doi

## Quy tac mo rong
- Backend moi (optical flow, YOLO+SORT tracker, ...) tao file `<name>_detector.py`
- Phai tra ve dung 1 trong 3 gia tri: `"IN"`, `"OUT"`, `None`
- Override `reset()` neu giu state ben trong
- Phai chay duoc `__main__` doc lap (vd voi USB cam 0)
