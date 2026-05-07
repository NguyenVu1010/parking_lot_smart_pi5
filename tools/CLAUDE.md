# Tools - Huong dan cho sub-agent

## Pham vi
Thu muc nay chua cac script tien ich ho tro phat trien va debug.
Khong phai module chinh - khong duoc import boi he thong khi chay.

**Luu y**: cac script setup he thong (yolov5, camera udev, systemd) DA GOM
vao `setup.sh` o root repo (1 file lam tat ca). Tools day chi con script
sinh data + train CNN + test hardware + anh test debug.

## Files

### generate_synthetic_parking_data.py
- Sinh anh huan luyen tong hop 64x64 cho parking classifier khi chua co
  data thuc tu site (~2000 anh, 1000/class).
- Output: `data/training/{empty,occupied}/syn_*.jpg`.
- Augmentation: brightness, gamma, shadow, jpeg artifacts, vach son random.
- Args: `--count 2000`, `--out data/training`, `--size 64`, `--seed 42`.

### train_parking_classifier.py
- Train MobileNetV3-Small (ImageNet pretrained) binary classifier
  empty/occupied tu `data/training/`.
- Output: `data/models/parking_classifier.pt` (TorchScript) +
  `parking_classifier_meta.json` (norm, classes, val_acc, confusion).
- 8 epoch CPU laptop ~20s, val acc tren synthetic ~98%.
- Args: `--epochs 8`, `--batch 64`, `--lr 1e-3`, `--image-size 64`,
  `--unfreeze-from-epoch 4` (fine-tune toan bo backbone tu epoch nay).
- Train transfer learning: backbone frozen 3 epoch dau, sau do unfreeze
  toan bo + lr giam 10x.
- Pipeline tu dong: synthetic data -> train -> export TorchScript.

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
