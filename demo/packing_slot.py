import cv2
from ultralytics import YOLO

# ================= LOAD MODEL =================
model = YOLO("yolov8n.pt")

# ================= LOAD IMAGE =================
img = cv2.imread("parking.png")
if img is None:
    print("❌ Không đọc được ảnh")
    exit()

img = cv2.resize(img, (1280, 720))

# ================= DEFINE SLOT (TUNE CHUẨN) =================
parking_slots = []

# thông số đã tune theo ảnh bạn
start_x = 140
slot_w = 70
gap = 90

rows_y = [110, 270, 430, 590]  # 4 hàng chuẩn
slot_h = 140

for y in rows_y:
    for i in range(11):
        x = start_x + i * gap
        parking_slots.append((x, y, slot_w, slot_h))

print("✅ Total slots:", len(parking_slots))  # ~44

# ================= YOLO DETECT =================
results = model(img)

cars = []
for r in results:
    for box in r.boxes:
        cls = int(box.cls[0])

        # lấy đủ loại xe
        if cls in [2, 3, 5, 7]:  # car, motorbike, bus, truck
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            cars.append((x1, y1, x2, y2))

            # vẽ xe
            cv2.rectangle(img, (x1,y1),(x2,y2),(255,0,0),2)

# ================= OVERLAP FUNCTION (TUNE CHUẨN) =================
def is_occupied(slot, car):
    sx, sy, sw, sh = slot
    cx1, cy1, cx2, cy2 = car

    sx2 = sx + sw
    sy2 = sy + sh

    # intersection
    ix1 = max(sx, cx1)
    iy1 = max(sy, cy1)
    ix2 = min(sx2, cx2)
    iy2 = min(sy2, cy2)

    iw = max(0, ix2 - ix1)
    ih = max(0, iy2 - iy1)

    inter_area = iw * ih
    car_area = (cx2 - cx1) * (cy2 - cy1)

    if car_area == 0:
        return False

    overlap_ratio = inter_area / car_area

    return overlap_ratio > 0.25   # 🔥 tuned

# ================= CHECK SLOT =================
occupied = [False] * len(parking_slots)

for i, slot in enumerate(parking_slots):
    for car in cars:
        if is_occupied(slot, car):
            occupied[i] = True
            break

# ================= DRAW =================
empty = 0

for i, slot in enumerate(parking_slots):
    x, y, w, h = slot

    if occupied[i]:
        color = (0,0,255)
    else:
        color = (0,255,0)
        empty += 1

    cv2.rectangle(img, (x,y), (x+w,y+h), color, 2)

# ================= TEXT =================
cv2.putText(img, f"Empty: {empty}/{len(parking_slots)}",
            (40,50), cv2.FONT_HERSHEY_SIMPLEX,
            1, (255,0,0), 2)

cv2.imshow("FINAL TUNED", img)
cv2.waitKey(0)
cv2.destroyAllWindows()