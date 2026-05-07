# Config - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua cau hinh toan bo he thong PLsm (2-gate architecture).

## Files

### config.yaml
Cau hinh chinh, theo kien truc 2-gate (cong vao + cong ra song song doc lap):

| Section | Mo ta |
|---------|-------|
| `cameras.gate_in` | enabled, device_id, resolution - cam cong VAO |
| `cameras.gate_out` | enabled, device_id, resolution - cam cong RA |
| `cameras.overview` | enabled, device_id, resolution - cam toan canh (optional) |
| `gates.gate_in` | enabled, servo_pin, ir_pin, red_led_pin, green_led_pin, open_angle, close_angle, hold_time, ir_invert, ir_bounce_time, safety_hold_on_obstacle, cooldown |
| `gates.gate_out` | (cac key tuong tu) - co the dat `safety_hold_on_obstacle: false` cho cong ra |
| `led_7_segment` | enabled, data_pin, clock_pin, load_pin, num_digits, common_anode, reverse_order |
| `parking` | total_spots, mode (`all`\|`whitelist`) |
| `detection` | spot_occupied_threshold, check_interval - cho ParkingPipeline (overview cam) |
| `recognition` | backend (`yolov5`\|`onnx`\|`tesseract`), detect_model, ocr_model, ocr_conf |
| `storage` | plates_dir, log_file |
| `retention` | enabled, keep_days, interval_hours - auto clear log + anh cu |
| `web` | enabled, host (0.0.0.0 cho LAN), port (5000) |
| `debug` | enabled (true = dung anh test thay 2 camera cong), test_images, fps |

### parking_map.json
Toa do ROI cua 10 cho do (A1-A5, B1-B5). Toa do tinh tren frame
1280x720 cua camera toan canh.

## Cac flag enabled (bat/tat doc lap)

- `cameras.gate_in.enabled` / `cameras.gate_out.enabled` / `cameras.overview.enabled`
- `gates.gate_in.enabled` / `gates.gate_out.enabled`
- `led_7_segment.enabled`
- `web.enabled`
- `retention.enabled`
- `debug.enabled` (debug mode dung anh test cycler)

Khi tat 1 component (`enabled: false`), he thong tu dong bo qua va log warning.
Vi du tat ca hop le:
- Chi 1 cong (`gates.gate_in.enabled: true`, `gates.gate_out.enabled: false`):
  he thong chi mo cong vao, khong xu ly ra
- Khong overview cam (`cameras.overview.enabled: false`): khong ParkingPipeline,
  HC595 chi cap nhat khi DB doi qua API/web

## Quy tac sua config

- LUON giu YAML hop le (config.yaml) + JSON hop le (parking_map.json)
- Khong doi ten key, chi doi value
- GPIO pin phai khop voi connection vat ly
- Pin trong cung 1 cum (servo, ir, red, green) PHAI khac nhau
- Tranh xung dot pin: I2C (2,3), UART (14,15), 74HC595 (5,6,13)
- `device_id` camera ho tro 2 dang:
  - **str path** (KHUYEN NGHI): `/dev/cam_gate_in` / `cam_gate_out` /
    `cam_overview` - on dinh theo cong USB vat ly khi dung udev rule
    (chay `sudo bash tools/setup_camera_udev.sh` 1 lan)
  - **int** (legacy): `0`, `2`, `4` - V4L2 index, shuffle khi reboot/hotplug
- Resolution: 640x480 / 1280x720 / 1920x1080
- `safety_hold_on_obstacle: true` cho gate_in (tranh ket xe), `false` cho
  gate_out (xe chi ra, khong can check)
