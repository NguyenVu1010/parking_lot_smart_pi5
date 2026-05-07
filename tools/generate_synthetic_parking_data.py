"""Sinh anh huan luyen tong hop cho parking classifier.

Khi chua co PKLot/CNRPark hoac chua chup duoc anh thuc tu site,
script nay sinh ~2000 anh 64x64 mo phong "o trong" vs "o co xe":

  empty/    : nen mat dat (asphalt texture, vach son, bong nhe)
  occupied/ : nen mat dat + "xe" (rectangle dam mau bat ky, co highlight,
              shadow, kinh chan gio mo phong)

Output: data/training/{empty,occupied}/*.jpg

Cac yeu to noise/var de model hoc:
  - lighting: brightness 0.6-1.4, gamma 0.7-1.3
  - contrast: clahe, hist equalization random
  - shadow: gradient overlays (mo phong bong cay/cot den)
  - rain droplets: random small specular dots
  - perspective: random affine warp nhe
  - color: hue/sat shift cho asphalt va xe

Usage:
    python3 tools/generate_synthetic_parking_data.py
    python3 tools/generate_synthetic_parking_data.py --count 1500 --out data/training/
"""

from __future__ import annotations

import argparse
import os
import random

import cv2
import numpy as np


SIZE = 64

# Asphalt-like base colors
ASPHALT_TONES = [
    (60, 60, 60), (80, 78, 75), (100, 96, 92), (52, 50, 48),
    (90, 88, 86), (120, 115, 110), (75, 73, 72),
]

# Common car colors
CAR_TONES = [
    (30, 30, 30), (220, 220, 220), (150, 30, 30), (30, 30, 150),
    (180, 180, 180), (70, 70, 90), (40, 80, 40), (120, 60, 30),
    (200, 150, 80), (180, 0, 0), (10, 10, 10), (240, 240, 240),
]


def _brightness_contrast(img: np.ndarray, b: float, c: float) -> np.ndarray:
    """Apply brightness multiplier b and contrast multiplier c."""
    out = img.astype(np.float32) * b
    mean = out.mean()
    out = (out - mean) * c + mean
    return np.clip(out, 0, 255).astype(np.uint8)


def _gamma(img: np.ndarray, gamma: float) -> np.ndarray:
    inv = 1.0 / max(0.05, gamma)
    table = (np.power(np.arange(256) / 255.0, inv) * 255).astype(np.uint8)
    return cv2.LUT(img, table)


def _add_shadow(img: np.ndarray) -> np.ndarray:
    """Random gradient shadow (vertical or diagonal)."""
    h, w = img.shape[:2]
    grad = np.zeros((h, w), dtype=np.float32)
    direction = random.choice(["v", "h", "d1", "d2"])
    intensity = random.uniform(0.3, 0.7)
    if direction == "v":
        grad = np.linspace(0, intensity, h)[:, None].repeat(w, axis=1)
    elif direction == "h":
        grad = np.linspace(0, intensity, w)[None, :].repeat(h, axis=0)
    elif direction == "d1":
        grad = (np.linspace(0, 1, h)[:, None] + np.linspace(0, 1, w)[None, :]) / 2 * intensity
    else:
        grad = (np.linspace(1, 0, h)[:, None] + np.linspace(0, 1, w)[None, :]) / 2 * intensity
    if random.random() < 0.5:
        grad = intensity - grad
    factor = (1 - grad)[:, :, None]
    return np.clip(img.astype(np.float32) * factor, 0, 255).astype(np.uint8)


def _add_noise(img: np.ndarray, sigma: float = 8) -> np.ndarray:
    noise = np.random.normal(0, sigma, img.shape).astype(np.float32)
    return np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def _make_asphalt(size: int = SIZE) -> np.ndarray:
    """Sinh nen mat dat random."""
    base = random.choice(ASPHALT_TONES)
    img = np.full((size, size, 3), base, dtype=np.uint8)
    img = _add_noise(img, random.uniform(6, 18))

    # Random vach son trang/vang (chac chan co trong cho do)
    if random.random() < 0.6:
        color = random.choice([(245, 245, 245), (200, 200, 50), (220, 220, 220)])
        thickness = random.randint(1, 3)
        if random.random() < 0.5:
            # Vach doc
            x = random.randint(2, size - 4)
            cv2.line(img, (x, 0), (x, size), color, thickness)
        else:
            # Vach ngang ngan
            y = random.randint(size - 8, size - 2)
            cv2.line(img, (0, y), (size, y), color, thickness)

    # Vet ban / scratch
    if random.random() < 0.3:
        for _ in range(random.randint(1, 3)):
            x1, y1 = random.randint(0, size), random.randint(0, size)
            x2, y2 = x1 + random.randint(-15, 15), y1 + random.randint(-15, 15)
            cv2.line(img, (x1, y1), (x2, y2),
                     (random.randint(40, 70),) * 3, random.randint(1, 2))

    # Bong rai rac (spotted shadows tu la cay)
    if random.random() < 0.3:
        for _ in range(random.randint(2, 6)):
            cx, cy = random.randint(0, size), random.randint(0, size)
            r = random.randint(3, 10)
            overlay = img.copy()
            cv2.circle(overlay, (cx, cy), r, (0, 0, 0), -1)
            alpha = random.uniform(0.15, 0.35)
            img = cv2.addWeighted(overlay, alpha, img, 1 - alpha, 0)
    return img


def _add_car(img: np.ndarray) -> np.ndarray:
    """Ve "xe" len mat dat - random shape, color, orientation."""
    h, w = img.shape[:2]
    color = list(random.choice(CAR_TONES))
    color = [max(0, min(255, c + random.randint(-20, 20))) for c in color]

    # Body: rectangle xeo random angle
    pad = random.randint(2, 6)
    box = np.array([
        [pad, pad],
        [w - pad, pad],
        [w - pad, h - pad],
        [pad, h - pad],
    ], dtype=np.float32)
    # Perspective warp nhe
    jitter = random.randint(2, 6)
    box += np.random.uniform(-jitter, jitter, box.shape).astype(np.float32)
    box = np.clip(box, 0, [w - 1, h - 1])
    cv2.fillPoly(img, [box.astype(np.int32)], color)

    # Roof line (vung sang hon)
    roof_color = [min(255, c + random.randint(20, 60)) for c in color]
    inset = random.randint(8, 16)
    roof = np.array([
        [inset, inset],
        [w - inset, inset],
        [w - inset, h - inset],
        [inset, h - inset],
    ], dtype=np.float32)
    roof += np.random.uniform(-2, 2, roof.shape).astype(np.float32)
    roof = np.clip(roof, 0, [w - 1, h - 1])
    cv2.fillPoly(img, [roof.astype(np.int32)], roof_color)

    # Kinh chan gio (vung sam/blue)
    if random.random() < 0.5:
        gx1, gy1 = random.randint(8, 16), random.randint(6, 12)
        gx2, gy2 = w - random.randint(8, 16), h // 2 + random.randint(-3, 3)
        glass_color = (random.randint(20, 60), random.randint(40, 80),
                       random.randint(60, 100))
        cv2.rectangle(img, (gx1, gy1), (gx2, gy2), glass_color, -1)

    # Highlight specular (mo phong nang phan chieu)
    if random.random() < 0.7:
        hx = random.randint(0, w - 8)
        hy = random.randint(0, h - 4)
        hw = random.randint(4, 16)
        hh = random.randint(2, 5)
        overlay = img.copy()
        cv2.rectangle(overlay, (hx, hy), (hx + hw, hy + hh),
                      (240, 240, 240), -1)
        img = cv2.addWeighted(overlay, random.uniform(0.3, 0.6),
                              img, random.uniform(0.4, 0.7), 0)

    # Shadow duoi xe
    if random.random() < 0.6:
        sy = h - random.randint(2, 5)
        cv2.rectangle(img, (pad - 2, sy), (w - pad + 2, h),
                      (0, 0, 0), -1)
    return img


def _augment_global(img: np.ndarray) -> np.ndarray:
    """Augmentation chung cho ca empty + occupied."""
    # Brightness & contrast
    img = _brightness_contrast(img,
                               random.uniform(0.6, 1.3),
                               random.uniform(0.8, 1.3))
    # Gamma
    img = _gamma(img, random.uniform(0.7, 1.4))
    # Hue shift
    if random.random() < 0.4:
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.int32)
        hsv[..., 0] = (hsv[..., 0] + random.randint(-10, 10)) % 180
        hsv[..., 1] = np.clip(hsv[..., 1] + random.randint(-30, 30), 0, 255)
        img = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR)
    # Shadow gradient
    if random.random() < 0.7:
        img = _add_shadow(img)
    # Blur (out-of-focus / motion)
    if random.random() < 0.3:
        k = random.choice([3, 5])
        img = cv2.GaussianBlur(img, (k, k), 0)
    # Final noise
    img = _add_noise(img, random.uniform(2, 8))
    # Compress jpeg artifacts
    if random.random() < 0.5:
        q = random.randint(40, 90)
        ok, enc = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
        if ok:
            img = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    return img


def gen_empty(size: int = SIZE) -> np.ndarray:
    return _augment_global(_make_asphalt(size))


def gen_occupied(size: int = SIZE) -> np.ndarray:
    base = _make_asphalt(size)
    base = _add_car(base)
    return _augment_global(base)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=2000,
                    help="Tong so anh sinh (chia deu cho 2 class)")
    ap.add_argument("--out", default="data/training",
                    help="Thu muc output (se tao {empty,occupied} sub-dirs)")
    ap.add_argument("--size", type=int, default=SIZE)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)

    n_per = args.count // 2
    base = os.path.abspath(args.out)
    for cls in ("empty", "occupied"):
        os.makedirs(os.path.join(base, cls), exist_ok=True)

    print(f"[*] Generating {args.count} samples ({n_per} per class) at {args.size}x{args.size}")
    print(f"    Output dir: {base}")

    for i in range(n_per):
        e = gen_empty(args.size)
        o = gen_occupied(args.size)
        cv2.imwrite(os.path.join(base, "empty", f"syn_{i:05d}.jpg"), e)
        cv2.imwrite(os.path.join(base, "occupied", f"syn_{i:05d}.jpg"), o)
        if (i + 1) % 200 == 0:
            print(f"  {(i + 1) * 2}/{args.count}")
    print(f"[OK] Done. {n_per} empty + {n_per} occupied saved.")


if __name__ == "__main__":
    main()
