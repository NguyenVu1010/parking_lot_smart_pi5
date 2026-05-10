"""Fine-tune existing parking_classifier.pt (TorchScript) with current data.

Khac voi train_parking_classifier.py (train tu ImageNet pretrained):
- Load TorchScript model hien tai → keep weights da hoc
- Train them voi low LR (1e-4) → fine-tune nhanh, khong de bi catastrophic forgetting
- Save TorchScript de Pi5 cnn_detector load duoc

Usage:
    python3 tools/finetune_parking_classifier.py
    python3 tools/finetune_parking_classifier.py --epochs 5 --lr 5e-5
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, random_split
from torchvision import transforms
from torchvision.datasets import ImageFolder


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/training_real")
    ap.add_argument("--in-model", default="data/models/parking_classifier.pt",
                    help="TorchScript model lam diem khoi dau")
    ap.add_argument("--out", default="data/models/parking_classifier.pt",
                    help="TorchScript output (overwrite)")
    ap.add_argument("--meta-out", default="data/models/parking_classifier_meta.json")
    ap.add_argument("--epochs", type=int, default=5)
    ap.add_argument("--batch", type=int, default=8)
    ap.add_argument("--lr", type=float, default=1e-4,
                    help="Low LR (mac dinh 1e-4) cho fine-tune, tranh forgetting")
    ap.add_argument("--image-size", type=int, default=64)
    ap.add_argument("--val-split", type=float, default=0.2)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    set_seed(args.seed)
    device = torch.device("cpu")
    print(f"[*] Device: {device}")
    print(f"[*] Loading existing TorchScript model: {args.in_model}")

    in_path = Path(args.in_model)
    if not in_path.exists():
        print(f"[!] Model file not found: {in_path}")
        print("    Chay tools/train_parking_classifier.py truoc de tao initial model.")
        return 1

    model = torch.jit.load(str(in_path), map_location=device)
    model.train()
    n_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"[*] Trainable params: {n_params:,}")

    # === Data ===
    tfm_train = transforms.Compose([
        transforms.Resize((args.image_size, args.image_size)),
        transforms.RandomHorizontalFlip(),
        transforms.ColorJitter(brightness=0.3, contrast=0.3, saturation=0.2),
        transforms.RandomRotation(8),
        transforms.ToTensor(),
        transforms.Normalize(mean=(0.485, 0.456, 0.406),
                             std=(0.229, 0.224, 0.225)),
    ])
    tfm_val = transforms.Compose([
        transforms.Resize((args.image_size, args.image_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=(0.485, 0.456, 0.406),
                             std=(0.229, 0.224, 0.225)),
    ])

    full_train = ImageFolder(args.data, transform=tfm_train)
    full_val = ImageFolder(args.data, transform=tfm_val)
    n_total = len(full_train)
    n_val = max(2, int(round(n_total * args.val_split)))
    n_train = n_total - n_val
    print(f"[*] Classes: {full_train.classes} (n={n_total})")
    print(f"    Train: {n_train}, Val: {n_val}")

    g = torch.Generator().manual_seed(args.seed)
    train_idx, val_idx = random_split(range(n_total), [n_train, n_val], generator=g)
    train_set = torch.utils.data.Subset(full_train, list(train_idx))
    val_set = torch.utils.data.Subset(full_val, list(val_idx))

    train_loader = DataLoader(train_set, batch_size=args.batch, shuffle=True,
                              num_workers=args.workers, drop_last=False)
    val_loader = DataLoader(val_set, batch_size=args.batch, shuffle=False,
                            num_workers=args.workers)

    # === Loss/Optim ===
    # CNN parking is binary (2 classes). Output should be [N, 2] logits.
    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.Adam(
        [p for p in model.parameters() if p.requires_grad], lr=args.lr)

    # === Train loop ===
    print(f"\n[*] Fine-tuning {args.epochs} epochs, batch={args.batch}, lr={args.lr}")
    print("=" * 70)
    best_val_acc = 0.0
    best_state = None
    confusion = None

    for epoch in range(1, args.epochs + 1):
        t0 = time.time()
        model.train()
        train_loss, train_correct, train_n = 0.0, 0, 0
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            logits = model(x)
            if logits.dim() == 1 or logits.shape[-1] == 1:
                # Binary single-output: convert to 2-class
                logits = torch.cat([-logits.view(-1, 1), logits.view(-1, 1)], dim=1)
            loss = criterion(logits, y)
            loss.backward()
            optimizer.step()
            train_loss += loss.item() * x.size(0)
            train_correct += (logits.argmax(1) == y).sum().item()
            train_n += x.size(0)

        model.eval()
        val_loss, val_correct, val_n = 0.0, 0, 0
        cm = np.zeros((2, 2), dtype=int)
        with torch.no_grad():
            for x, y in val_loader:
                x, y = x.to(device), y.to(device)
                logits = model(x)
                if logits.dim() == 1 or logits.shape[-1] == 1:
                    logits = torch.cat([-logits.view(-1, 1), logits.view(-1, 1)], dim=1)
                loss = criterion(logits, y)
                val_loss += loss.item() * x.size(0)
                pred = logits.argmax(1)
                val_correct += (pred == y).sum().item()
                val_n += x.size(0)
                for t, p in zip(y.cpu().numpy(), pred.cpu().numpy()):
                    cm[t, p] += 1

        train_acc = train_correct / max(1, train_n)
        val_acc = val_correct / max(1, val_n)
        marker = ""
        if val_acc >= best_val_acc:
            best_val_acc = val_acc
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            confusion = cm.copy()
            marker = " <- best"
        print(f"  Epoch {epoch:>2}/{args.epochs}: "
              f"train_loss={train_loss/train_n:.4f} train_acc={train_acc:.4f}  "
              f"val_loss={val_loss/val_n:.4f} val_acc={val_acc:.4f}  "
              f"({time.time()-t0:.1f}s){marker}")

    print("=" * 70)
    if best_state is not None:
        model.load_state_dict(best_state)

    # === Save ===
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    model.eval()
    torch.jit.save(model, str(out_path))
    print(f"[OK] Saved fine-tuned model: {out_path} ({out_path.stat().st_size/1e6:.1f} MB)")

    if confusion is not None:
        print("    Confusion (rows=true, cols=pred):")
        cls = full_train.classes
        print(f"               pred_{cls[0]}  pred_{cls[1]}")
        print(f"    {cls[0]:>10}    {confusion[0,0]:>5}    {confusion[0,1]:>5}")
        print(f"    {cls[1]:>10}    {confusion[1,0]:>5}    {confusion[1,1]:>5}")

    meta = {
        "classes": list(full_train.classes),
        "image_size": args.image_size,
        "norm_mean": [0.485, 0.456, 0.406],
        "norm_std": [0.229, 0.224, 0.225],
        "val_acc": float(best_val_acc),
        "n_train": n_train,
        "n_val": n_val,
        "fine_tuned_from": str(in_path),
        "epochs": args.epochs,
        "lr": args.lr,
    }
    if confusion is not None:
        meta["confusion"] = confusion.tolist()
    Path(args.meta_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.meta_out).write_text(json.dumps(meta, indent=2))
    print(f"[OK] Saved meta: {args.meta_out}")
    print(f"[OK] Best val acc: {best_val_acc:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
