# Tools - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua cac script tien ich ho tro phat trien va debug.
Khong phai module chinh - khong duoc import boi he thong khi chay.

## Files

### generate_test_images.py
- Tao anh test 1280x720 voi bien so xe Vietnam gia
- Ve xe (hinh chu nhat) + bien so (nen trang, chu den, font OpenCV)
- 8 bien so mau: 59A-12345, 51G-67890, 30H-45678, ...
- 1 anh negative (khong co bien so)
- Output: `data/test_images/test_*.jpg`
- Chay: `python3 tools/generate_test_images.py`
- Tu dong xoa anh cu truoc khi tao moi

## Cach dung
1. Tao anh test: `python3 tools/generate_test_images.py`
2. Bat debug mode: doi `debug.enabled: true` trong `config/config.yaml`
3. Chay he thong: `python3 main.py` -> MockCameraStream doc anh tu `data/test_images/`
4. Mo dashboard: http://192.168.1.26:5000 -> bam Scan de test OCR

## Them anh test tu ben ngoai
- Copy file .jpg/.png vao `data/test_images/`
- MockCameraStream tu dong load tat ca anh trong thu muc
- Co the dung anh bien so that (da co real_*.jpg tu GitHub datasets)
