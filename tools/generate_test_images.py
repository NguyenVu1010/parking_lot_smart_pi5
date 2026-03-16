"""Generate test images with simulated Vietnamese license plates.

Tao anh 1280x720 co bien so xe Vietnam de test OCR pipeline.
Bien so duoc ve ro rang, kich thuoc lon, nen trang chu den.
Chay: python3 tools/generate_test_images.py
"""

import os
import random

import cv2
import numpy as np

OUTPUT_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "test_images",
)

# Bien so mau Vietnam (1 dong)
PLATES = [
    "59A-12345",
    "51G-67890",
    "30H-45678",
    "43A-11122",
    "92C-33344",
    "36B-55566",
    "74D-77788",
    "29A-99900",
]


def draw_plate(frame, plate_text, cx, cy, scale=1.0):
    """Ve bien so xe tren frame - nen trang, chu den, vien xanh.

    Args:
        frame: anh BGR
        plate_text: vd "59A-12345"
        cx, cy: tam cua bien so
        scale: he so phong to
    """
    pw = int(320 * scale)
    ph = int(80 * scale)
    x1 = cx - pw // 2
    y1 = cy - ph // 2
    x2 = x1 + pw
    y2 = y1 + ph

    # Nen trang
    cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 255, 255), -1)
    # Vien xanh dam
    cv2.rectangle(frame, (x1, y1), (x2, y2), (180, 0, 0), 3)

    # Text bien so - to, dam, giua bien
    font = cv2.FONT_HERSHEY_SIMPLEX
    font_scale = 1.8 * scale
    thickness = max(3, int(3 * scale))

    text_size = cv2.getTextSize(plate_text, font, font_scale, thickness)[0]
    tx = cx - text_size[0] // 2
    ty = cy + text_size[1] // 2

    cv2.putText(frame, plate_text, (tx, ty), font, font_scale,
                (0, 0, 0), thickness, cv2.LINE_AA)


def make_scene(plate_text, frame_w=1280, frame_h=720):
    """Tao 1 frame giong canh bai do xe co xe voi bien so."""
    frame = np.zeros((frame_h, frame_w, 3), dtype=np.uint8)

    # Background: asphalt gray
    gray = random.randint(55, 85)
    frame[:] = (gray, gray, gray)

    # Ve xe (hinh chu nhat to)
    car_w = random.randint(450, 650)
    car_h = random.randint(280, 420)
    car_x = (frame_w - car_w) // 2 + random.randint(-80, 80)
    car_y = (frame_h - car_h) // 2 + random.randint(-40, 40)
    car_color = (
        random.randint(40, 220),
        random.randint(40, 220),
        random.randint(40, 220),
    )
    cv2.rectangle(frame, (car_x, car_y), (car_x + car_w, car_y + car_h),
                  car_color, -1)

    # Den xe (2 hinh tron)
    den_y = car_y + 40
    cv2.circle(frame, (car_x + 50, den_y), 25, (200, 200, 255), -1)
    cv2.circle(frame, (car_x + car_w - 50, den_y), 25, (200, 200, 255), -1)

    # Bien so o giua phia duoi xe
    plate_cx = car_x + car_w // 2
    plate_cy = car_y + car_h - 70
    scale = random.uniform(0.9, 1.3)
    draw_plate(frame, plate_text, plate_cx, plate_cy, scale)

    return frame


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # Xoa anh cu
    for f in os.listdir(OUTPUT_DIR):
        if f.endswith((".jpg", ".png")):
            os.remove(os.path.join(OUTPUT_DIR, f))

    for i, plate in enumerate(PLATES):
        frame = make_scene(plate)
        safe = plate.replace("-", "").replace(".", "")
        filename = f"test_{i:02d}_{safe}.jpg"
        path = os.path.join(OUTPUT_DIR, filename)
        cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, 95])
        print(f"[{i + 1}/{len(PLATES)}] {filename} - bien so: {plate}")

    # Anh khong co bien so
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[:] = (65, 65, 65)
    cv2.rectangle(frame, (300, 200), (900, 500), (120, 90, 70), -1)
    path = os.path.join(OUTPUT_DIR, "test_99_no_plate.jpg")
    cv2.imwrite(path, frame)
    print(f"[{len(PLATES) + 1}] test_99_no_plate.jpg - khong co bien so")

    print(f"\nTao {len(PLATES) + 1} anh test tai: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
