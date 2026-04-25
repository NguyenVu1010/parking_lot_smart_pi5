# Config - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua cau hinh toan bo he thong PLsm.

## Files

### config.yaml
Cau hinh chinh cua he thong, bao gom:
- `cameras`: device_id, resolution, enabled cho 2 camera (gate + overview)
- `servo`: enabled, name, GPIO pin, goc mo/dong, thoi gian giu barrier (BarrierServo)
- `led_7_segment`: enabled, data_pin, clock_pin, load_pin, num_digits, common_anode, reverse_order (74HC595 daisy-chain)
- `parking`: tong so cho, che do hoat dong (all/whitelist)
- `detection`: nguong phat hien chuyen dong, nguong cho do, chu ky kiem tra
- `recognition`: backend (tesseract/onnx), duong dan model ONNX
- `storage`: duong dan thu muc anh bien so, file log
- `web`: enabled, host (0.0.0.0), port (5000) cho Flask dashboard
- `debug`: enabled, thu muc anh test, fps (dung anh test thay camera)
- `direction`: toa do 2 virtual line (line_a_y, line_b_y), min_contour_area

### parking_map.json
Toa do ROI (Region of Interest) cua 10 cho do xe:
- 2 hang (A, B) x 5 cot (1-5) = 10 cho
- Moi cho do co: id, label, toa do (x1, y1, x2, y2)
- Toa do tuong ung voi pixel tren frame camera toan canh (1280x720)

## Cac flag enabled
Tat ca component co the bat/tat doc lap:
- `cameras.gate.enabled`: camera cong
- `cameras.overview.enabled`: camera toan canh
- `servo.enabled`: servo barrier (BarrierServo)
- `led_7_segment.enabled`: LED 7 doan 74HC595 daisy-chain
- `web.enabled`: web dashboard
- `debug.enabled`: debug mode (anh test thay camera)

## Quy tac khi sua config
- LUON giu dinh dang YAML hop le cho config.yaml
- LUON giu dinh dang JSON hop le cho parking_map.json
- Khong thay doi ten key, chi thay doi value
- GPIO pin phai khop voi ket noi phan cung thuc te
- device_id camera co the thay doi tuy he thong (0, 2, 4...)
- Resolution phai la boi so hop ly (640x480, 1280x720, 1920x1080)
- Khi tat 1 component (enabled: false), he thong tu dong bo qua va log warning
