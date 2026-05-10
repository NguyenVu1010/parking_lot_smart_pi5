# Kế hoạch — Train CNN Parking Classifier với Real Data

> **Mục tiêu**: Thay model synthetic hiện tại bằng model train trên 400 ảnh
> thật từ `cam_overview` Pi5. Target val_acc ≥85%.
>
> **Kết luận thiết kế** (đã chốt qua brainstorm):
> - Label: thủ công 100% qua web UI grid (E/O/skip phím tắt)
> - Train: trên laptop (CPU/GPU), copy `.pt` lên Pi5
> - Volume: 200/class = 400 ảnh
> - Strategy: real-only (bỏ synthetic)

## Phase 1 — Implement web tool (~30 phút code)

### 1.1 File structure mới trên Pi5
```
data/training_real/
├── _unlabeled/              # capture queue (chờ user label)
├── empty/                   # đã label = empty
└── occupied/                # đã label = occupied
```
*Synthetic data cũ ở `data/training/{empty,occupied}/` giữ nguyên (không
ảnh hưởng).*

### 1.2 Backend — `modules/web_ui/server.py` (+3 endpoint, +1 image serve)

| Endpoint | Method | Chức năng |
|---|---|---|
| `/api/training/capture` | POST | Đọc 1 frame `cam_overview` → crop 10 spot theo polygon → resize 64×64 → save `_unlabeled/{ts}_{spot}.jpg` → trả list |
| `/api/training/queue` | GET | List `_unlabeled/` + count `empty/` & `occupied/` |
| `/api/training/label` | POST | Body `{filename, label: "empty"|"occupied"|"skip"}` → move/delete |
| `/api/training/image/<filename>` | GET | Serve crop JPEG cho UI |

### 1.3 Frontend — Tab "Training data"
- Tab button thêm cạnh "Map editor"
- Tab pane:
  - Toolbar: nút **Capture snapshot** + counter `Empty: x/200 | Occupied: y/200`
  - Grid 5×2 cards (đúng layout A1-A5 / B1-B5)
  - Mỗi card: thumbnail + nhãn spot + 3 nút `Empty (E)` / `Occupied (O)` / `Skip (S)`
  - Phím tắt: số 1-9,0 chọn card, E/O/S label, Space = capture mới
  - Toast khi save xong

### 1.4 CSS
Grid 5 cột, card 64×64 zoom 3× (192px), phân biệt màu khi hover/selected.

## Phase 2 — Collect + label (~30 phút thao tác)

**Hướng dẫn capture đa dạng:**
1. Sáng (nắng đầy) — 10 snapshot
2. Trưa (ánh sáng đỉnh) — 10 snapshot
3. Chiều/tối (ánh đèn) — 10 snapshot
4. Có nhiều xe loại khác nhau — 10 snapshot
5. Trống/lẫn lộn — 10 snapshot

Mỗi snapshot = 10 crop, total ~50 snapshot × 10 = 500 crop. Sau khi skip
các crop xấu, đạt ~200/class.

**Mỗi session label**:
1. Click **Capture snapshot**
2. Web UI hiển thị 10 crop A1-A5/B1-B5
3. Bấm phím E/O/S cho từng card
4. Lặp lại cho đến đủ 200/class

## Phase 3 — Train trên laptop (~10 phút)

```bash
# 1. Sync data Pi5 → laptop
rsync -av --delete pi5@raspberrypi.local:~/workspace/parking_lot_smart_pi5/data/training_real/{empty,occupied}/ \
                   ~/workspace/parking_lot_smart_pi5/data/training_real/

# 2. Train (script đã có, dùng --data)
cd ~/workspace/parking_lot_smart_pi5
python3 tools/train_parking_classifier.py \
    --data data/training_real \
    --epochs 8 \
    --batch 64 \
    --out data/models/parking_classifier.pt

# Output:
#   data/models/parking_classifier.pt           (TorchScript, ~3MB)
#   data/models/parking_classifier_meta.json    (norm, classes, val_acc, confusion)
```

## Phase 4 — Deploy (~1 phút)

```bash
# 1. Copy model + meta lên Pi5
scp data/models/parking_classifier.pt \
    data/models/parking_classifier_meta.json \
    pi5@raspberrypi.local:~/workspace/parking_lot_smart_pi5/data/models/

# 2. Đảm bảo backend = cnn trong config (mặc định đã là)
ssh pi5@raspberrypi.local 'grep -A1 "^detection:" ~/workspace/parking_lot_smart_pi5/config/config.yaml'

# 3. Restart
ssh pi5@raspberrypi.local 'sudo systemctl restart parking_lot'

# 4. Verify (log không còn "model file KHONG ton tai")
ssh pi5@raspberrypi.local 'sleep 5; tail -20 ~/workspace/parking_lot_smart_pi5/logs/app.log | grep -i cnn'
```

## Phase 5 — Evaluate (~15 phút)

1. **Test thực tế**: Đặt xe vào nhiều spot khác nhau → check `/api/spots` xem
   `is_occupied` có đổi đúng không.

2. **So sánh edge vs cnn**: Đổi `config.detection.backend` giữa `edge` và
   `cnn`, restart service, cùng 1 cảnh, đếm spot detect đúng.

3. **Document**: ghi val_acc, confusion matrix, edge case (xe nhỏ/lớn,
   ánh sáng yếu, mưa).

## Risk & mitigation

| Risk | Mitigation |
|---|---|
| Class imbalance (toàn empty hoặc toàn occupied) | UI hiển thị counter live → user biết khi nào cần thêm class nào |
| Polygon ROI lệch khỏi spot thực | Verify Map editor trước Phase 2 |
| Crop quality thấp (mờ, méo) | UI có nút Skip; train augmentation đã mạnh |
| 64×64 quá nhỏ → mất chi tiết | Có thể nâng `image_size: 96` hoặc `128` ở phase 5 nếu val_acc thấp |
| Overfitting (200/class ít) | Augmentation mạnh + early stopping (đã có sẵn) |

## Acceptance criteria

- [ ] 4 endpoint hoạt động end-to-end (capture, queue, label, image serve)
- [ ] Web UI tab "Training data" render đúng, phím tắt hoạt động
- [ ] Capture được ≥200 ảnh/class (`empty/`, `occupied/`)
- [ ] Train xong với `val_acc ≥ 85%`
- [ ] Deploy `.pt` lên Pi5, log không còn "model file KHONG ton tai"
- [ ] CNN backend chạy trên `cam_overview` thực tế, classify đúng ≥80% trên test thực

---

## File changes (Phase 1)

| File | Loại | Note |
|---|---|---|
| `modules/web_ui/server.py` | Edit | +4 routes (~100 dòng) |
| `modules/web_ui/templates/dashboard.html` | Edit | +1 tab button, +1 tab pane |
| `modules/web_ui/static/app.js` | Edit | +TrainingLabel module (~150 dòng) |
| `modules/web_ui/static/style.css` | Edit | +training tab styles (~30 dòng) |
| `data/training_real/` | New dir | tạo runtime bởi capture endpoint |
| Script train | KHÔNG đổi | `tools/train_parking_classifier.py` đã có sẵn |
