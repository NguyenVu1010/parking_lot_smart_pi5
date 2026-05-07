"""Train MobileNetV3-Small binary classifier (empty/occupied) cho parking detection.

Pipeline:
  1. Load anh tu data/training/{empty,occupied}/ (ImageFolder format)
  2. Augmentation manh: rotation, color jitter, blur, perspective
  3. Backbone MobileNetV3-Small ImageNet pretrained, freeze hau het, fine-tune
     classifier + last conv block
  4. Adam optimizer, BCE loss, cosine LR schedule
  5. Train 8 epochs CPU laptop (~10-20 phut), batch 64
  6. Save TorchScript model -> data/models/parking_classifier.pt
  7. In ra train/val accuracy + confusion matrix

Usage:
    python3 tools/train_parking_classifier.py
    python3 tools/train_parking_classifier.py --epochs 15 --batch 32
    python3 tools/train_parking_classifier.py --data data/training --out data/models/parking_classifier.pt

Sau khi xong: copy/sync `data/models/parking_classifier.pt` len Pi5 va doi
`config.detection.backend: cnn` -> system tu nhan model.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from collections import Counter

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, random_split
from torchvision import transforms
from torchvision.datasets import ImageFolder
from torchvision.models import mobilenet_v3_small, MobileNet_V3_Small_Weights


def set_seed(s: int):
    random.seed(s)
    np.random.seed(s)
    torch.manual_seed(s)


def build_model(num_classes: int = 2, freeze_features: bool = True) -> nn.Module:
    """MobileNetV3-Small ImageNet pretrained, replace classifier 2 class.

    freeze_features=True: chi train classifier (~10k params, fast). Du cho
    binary task neu data sufficient.
    """
    weights = MobileNet_V3_Small_Weights.IMAGENET1K_V1
    model = mobilenet_v3_small(weights=weights)

    if freeze_features:
        for p in model.features.parameters():
            p.requires_grad = False

    # Original classifier: Linear(576, 1024) -> Hardswish -> Dropout -> Linear(1024, 1000)
    in_feat = model.classifier[0].in_features
    model.classifier = nn.Sequential(
        nn.Linear(in_feat, 256),
        nn.Hardswish(inplace=True),
        nn.Dropout(0.3),
        nn.Linear(256, num_classes),
    )
    return model


def get_transforms(image_size: int = 64):
    """Augmentation manh + ImageNet normalization (vi dung pretrained)."""
    norm_mean = [0.485, 0.456, 0.406]
    norm_std = [0.229, 0.224, 0.225]

    train_tf = transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomVerticalFlip(p=0.3),
        transforms.RandomRotation(15),
        transforms.RandomAffine(0, translate=(0.1, 0.1), scale=(0.9, 1.1)),
        transforms.ColorJitter(brightness=0.4, contrast=0.4, saturation=0.3, hue=0.1),
        transforms.RandomApply([transforms.GaussianBlur(3, sigma=(0.1, 1.5))], p=0.3),
        transforms.ToTensor(),
        transforms.Normalize(norm_mean, norm_std),
        transforms.RandomErasing(p=0.2, scale=(0.02, 0.15)),
    ])

    val_tf = transforms.Compose([
        transforms.Resize((image_size, image_size)),
        transforms.ToTensor(),
        transforms.Normalize(norm_mean, norm_std),
    ])
    return train_tf, val_tf


def evaluate(model, loader, device, criterion):
    model.eval()
    correct = total = 0
    loss_sum = 0.0
    confusion = [[0, 0], [0, 0]]   # [empty, occupied] x [pred_empty, pred_occupied]
    with torch.no_grad():
        for x, y in loader:
            x, y = x.to(device), y.to(device)
            out = model(x)
            loss = criterion(out, y)
            loss_sum += loss.item() * x.size(0)
            pred = out.argmax(dim=1)
            correct += (pred == y).sum().item()
            total += x.size(0)
            for t, p in zip(y.cpu().tolist(), pred.cpu().tolist()):
                confusion[t][p] += 1
    return correct / total, loss_sum / total, confusion


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/training", help="ImageFolder root")
    ap.add_argument("--out", default="data/models/parking_classifier.pt",
                    help="TorchScript output path")
    ap.add_argument("--meta-out", default="data/models/parking_classifier_meta.json")
    ap.add_argument("--epochs", type=int, default=8)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--image-size", type=int, default=64)
    ap.add_argument("--val-split", type=float, default=0.15)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--unfreeze-from-epoch", type=int, default=4,
                    help="Sau epoch nay, unfreeze toan bo backbone fine-tune all (-1 = never)")
    ap.add_argument("--device", default="auto")
    args = ap.parse_args()

    set_seed(args.seed)

    if args.device == "auto":
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    else:
        device = torch.device(args.device)
    print(f"[*] Device: {device}")

    # ----- Data -----
    train_tf, val_tf = get_transforms(args.image_size)
    full_train = ImageFolder(args.data, transform=train_tf)
    full_val = ImageFolder(args.data, transform=val_tf)
    n = len(full_train)
    if n == 0:
        sys.exit(f"[FAIL] No images in {args.data}. Run generate_synthetic_parking_data.py first.")
    n_val = max(1, int(n * args.val_split))
    n_train = n - n_val

    g = torch.Generator().manual_seed(args.seed)
    train_idx = list(range(n))
    random.shuffle(train_idx)
    val_idx = set(train_idx[:n_val])
    train_idx = train_idx[n_val:]

    train_ds = torch.utils.data.Subset(full_train, train_idx)
    val_ds = torch.utils.data.Subset(full_val, list(val_idx))

    print(f"[*] Classes: {full_train.classes} (n={len(full_train)})")
    print(f"    Train: {len(train_ds)}, Val: {len(val_ds)}")
    counter = Counter(t for _, t in full_train.samples)
    print(f"    Class balance: {dict(counter)}")

    train_dl = DataLoader(train_ds, batch_size=args.batch, shuffle=True,
                          num_workers=args.workers, pin_memory=False)
    val_dl = DataLoader(val_ds, batch_size=args.batch, shuffle=False,
                        num_workers=args.workers, pin_memory=False)

    # ----- Model -----
    model = build_model(num_classes=2, freeze_features=True).to(device)
    n_trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    n_total = sum(p.numel() for p in model.parameters())
    print(f"[*] Model: MobileNetV3-Small (trainable {n_trainable:,} / total {n_total:,})")

    optimizer = torch.optim.Adam(
        filter(lambda p: p.requires_grad, model.parameters()),
        lr=args.lr, weight_decay=1e-4,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)
    criterion = nn.CrossEntropyLoss()

    # ----- Train loop -----
    best_acc = 0.0
    best_state = None
    print(f"\n[*] Training {args.epochs} epochs, batch={args.batch}, lr={args.lr}")
    print("=" * 70)
    t0 = time.time()
    for epoch in range(1, args.epochs + 1):
        # Unfreeze ngay sau epoch chi dinh -> fine-tune ca backbone
        if args.unfreeze_from_epoch > 0 and epoch == args.unfreeze_from_epoch:
            print(f"[*] Epoch {epoch}: unfreeze backbone for fine-tuning")
            for p in model.features.parameters():
                p.requires_grad = True
            optimizer = torch.optim.Adam(model.parameters(), lr=args.lr * 0.1,
                                         weight_decay=1e-4)
            remaining = args.epochs - epoch + 1
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=remaining)

        model.train()
        loss_sum = 0.0
        correct = total = 0
        t_ep = time.time()
        for x, y in train_dl:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            out = model(x)
            loss = criterion(out, y)
            loss.backward()
            optimizer.step()
            loss_sum += loss.item() * x.size(0)
            correct += (out.argmax(dim=1) == y).sum().item()
            total += x.size(0)
        train_acc = correct / total
        train_loss = loss_sum / total

        val_acc, val_loss, conf = evaluate(model, val_dl, device, criterion)
        scheduler.step()
        ep_t = time.time() - t_ep

        marker = ""
        if val_acc > best_acc:
            best_acc = val_acc
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            marker = "  <- best"

        print(f"  Epoch {epoch:2d}/{args.epochs}: "
              f"train_loss={train_loss:.4f} train_acc={train_acc:.4f}  "
              f"val_loss={val_loss:.4f} val_acc={val_acc:.4f}  "
              f"({ep_t:.1f}s){marker}")

    total_t = time.time() - t0
    print("=" * 70)
    print(f"[OK] Training done in {total_t:.1f}s. Best val acc: {best_acc:.4f}")

    # Restore best
    if best_state is not None:
        model.load_state_dict(best_state)
    val_acc, val_loss, conf = evaluate(model, val_dl, device, criterion)
    print(f"[*] Final val: acc={val_acc:.4f}, loss={val_loss:.4f}")
    print(f"    Confusion (rows=true, cols=pred):")
    print(f"               pred_empty  pred_occupied")
    print(f"    empty        {conf[0][0]:6d}        {conf[0][1]:6d}")
    print(f"    occupied     {conf[1][0]:6d}        {conf[1][1]:6d}")
    if val_acc < 0.85:
        print(f"[WARN] Val acc thap ({val_acc:.4f}) - co the can them data hoac tang epoch")

    # ----- Export TorchScript -----
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    model.eval().cpu()
    example = torch.randn(1, 3, args.image_size, args.image_size)
    try:
        traced = torch.jit.trace(model, example)
        traced.save(args.out)
    except Exception as e:
        print(f"[WARN] jit.trace failed ({e}), falling back to torch.save state_dict")
        torch.save(model.state_dict(), args.out)
    sz = os.path.getsize(args.out) / 1024 / 1024
    print(f"[OK] Saved model: {args.out} ({sz:.1f} MB)")

    # ----- Metadata -----
    meta = {
        "classes": full_train.classes,         # ["empty", "occupied"]
        "image_size": args.image_size,
        "norm_mean": [0.485, 0.456, 0.406],
        "norm_std": [0.229, 0.224, 0.225],
        "val_acc": round(val_acc, 4),
        "val_loss": round(val_loss, 4),
        "confusion": conf,
        "epochs": args.epochs,
        "n_train": len(train_ds),
        "n_val": len(val_ds),
        "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "data_dir": os.path.abspath(args.data),
        "framework": f"torch=={torch.__version__}",
    }
    with open(args.meta_out, "w") as f:
        json.dump(meta, f, indent=2)
    print(f"[OK] Saved meta: {args.meta_out}")


if __name__ == "__main__":
    main()
