"""
12_seg_train_cv.py — SegFormer MiT-B2 腫瘤分割，病人層級 5-fold 交叉驗證。

輸入：data_clean/seg512/（由 11_seg_prepare.py 產生）
輸出：data_clean/seg512/pred_segformer_fold{k}.npy（每折測試病人的腫瘤機率 ×255）
      models/segformer_b2_fold{k}.pt（fp16 權重）
      outputs/seg_train_log.csv

設計
  - 骨幹：ImageNet 預訓練的 nvidia/mit-b2（與團隊 12-01 會議所用的 SegFormer MiT-B2 相同），解碼頭隨機初始化。
  - 每折固定訓練 EPOCHS 個 epoch，不用測試折挑模型（避免資訊洩漏），訓練完直接預測測試折。
  - 損失：交叉熵（忽略 255）＋ soft Dice。
  - 增強：小角度旋轉、平移、縮放；亮度／對比／gamma（模擬不同窗寬窗位）。不做左右翻轉（肝臟在固定一側）。
用法：python analysis/12_seg_train_cv.py [--folds 0 1 2 3 4] [--epochs 40]
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset
from torchvision import tv_tensors
from torchvision.transforms import v2
from transformers import SegformerForSemanticSegmentation
from transformers.utils import logging as hf_logging

sys.stdout.reconfigure(encoding="utf-8")
hf_logging.set_verbosity_error()
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data_clean" / "seg512"
MODELS = ROOT / "models"
MEAN = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
STD = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)


class SegData(Dataset):
    def __init__(self, images: np.ndarray, masks: np.ndarray, train: bool):
        self.x, self.y, self.train = images, masks, train
        self.geo = v2.RandomAffine(degrees=10, translate=(0.05, 0.05), scale=(0.85, 1.15),
                                   fill={tv_tensors.Image: 0, tv_tensors.Mask: 0})
        self.color = v2.ColorJitter(brightness=0.2, contrast=0.25)

    def __len__(self) -> int:
        return len(self.x)

    def __getitem__(self, i: int):
        img = tv_tensors.Image(torch.from_numpy(self.x[i]).unsqueeze(0).float() / 255)
        msk = tv_tensors.Mask(torch.from_numpy(self.y[i]).long())
        if self.train:
            img, msk = self.geo(img, msk)
            img = self.color(img)
            img = img.clamp(0, 1) ** float(torch.empty(1).uniform_(0.75, 1.35))  # torch 亂數：各 worker 不重複
        img = (img.repeat(3, 1, 1) - MEAN) / STD
        return img.as_subclass(torch.Tensor), msk.as_subclass(torch.Tensor)


def loss_fn(logits: torch.Tensor, target: torch.Tensor) -> torch.Tensor:
    logits = F.interpolate(logits, size=target.shape[-2:], mode="bilinear", align_corners=False)
    ce = F.cross_entropy(logits, target, ignore_index=255)
    valid = (target != 255).float()
    p = logits.float().softmax(1)[:, 1] * valid
    t = (target == 1).float()
    inter = (p * t).sum((1, 2))
    dice = 1 - (2 * inter + 1) / (p.sum((1, 2)) + t.sum((1, 2)) + 1)
    return ce + dice.mean()


@torch.no_grad()
def predict(model, images: np.ndarray, device) -> np.ndarray:
    model.eval()
    out = []
    ds = SegData(images, np.zeros_like(images), train=False)
    for xb, _ in DataLoader(ds, batch_size=8):
        with torch.autocast("cuda", dtype=torch.float16):
            logits = model(pixel_values=xb.to(device)).logits
        logits = F.interpolate(logits.float(), size=images.shape[-2:], mode="bilinear", align_corners=False)
        out.append((logits.softmax(1)[:, 1] * 255).round().byte().cpu().numpy())
    return np.concatenate(out)


def train_fold(k: int, epochs: int, bs: int, X, Y, meta: pd.DataFrame, device, log: list) -> None:
    tr, te = np.where(meta.fold != k)[0], np.where(meta.fold == k)[0]
    torch.manual_seed(k)
    np.random.seed(k)
    model = SegformerForSemanticSegmentation.from_pretrained(
        "nvidia/mit-b2", num_labels=2, id2label={0: "background", 1: "tumor"},
        label2id={"background": 0, "tumor": 1}).to(device)
    enc = [p for n, p in model.named_parameters() if n.startswith("segformer.")]
    head = [p for n, p in model.named_parameters() if not n.startswith("segformer.")]
    opt = torch.optim.AdamW([{"params": enc, "lr": 6e-5}, {"params": head, "lr": 6e-4}], weight_decay=0.01)
    # 資料增強在 CPU 上做，單執行緒會拖慢 GPU；用多個 worker 平行處理
    dl = DataLoader(SegData(X[tr], Y[tr], train=True), batch_size=bs, shuffle=True, drop_last=True,
                    num_workers=6, persistent_workers=True, pin_memory=True)
    total, warm = epochs * len(dl), 100
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else (1 - (s - warm) / max(total - warm, 1)) ** 0.9)
    scaler = torch.amp.GradScaler()
    t0 = time.time()
    for ep in range(epochs):
        model.train()
        losses = []
        for xb, yb in dl:
            xb, yb = xb.to(device, non_blocking=True), yb.to(device, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.float16):
                loss = loss_fn(model(pixel_values=xb).logits, yb)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            losses.append(loss.item())
        log.append({"fold": k, "epoch": ep + 1, "train_loss": float(np.mean(losses)), "minutes": (time.time() - t0) / 60})
        print(f"fold {k} epoch {ep + 1}/{epochs} loss {np.mean(losses):.4f} ({(time.time() - t0) / 60:.1f} min)", flush=True)
    pred = predict(model, X[te], device)
    np.save(DATA / f"pred_segformer_fold{k}.npy", pred)
    MODELS.mkdir(exist_ok=True)
    torch.save({k_: v.half() for k_, v in model.state_dict().items()}, MODELS / f"segformer_b2_fold{k}.pt")
    print(f"fold {k} done: {len(tr)} train / {len(te)} test images, {(time.time() - t0) / 60:.1f} min", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--bs", type=int, default=4)  # 8 會超過 6 GB 顯示卡記憶體
    args = ap.parse_args()
    device = torch.device("cuda")
    X, Y = np.load(DATA / "images.npy"), np.load(DATA / "masks.npy")
    meta = pd.read_csv(DATA / "meta.csv", dtype={"patient": str})
    log_path = ROOT / "outputs" / "seg_train_log.csv"
    for k in args.folds:
        if (DATA / f"pred_segformer_fold{k}.npy").exists():
            print(f"fold {k}: prediction exists, skipped (delete the file to retrain)")
            continue
        log: list = []
        train_fold(k, args.epochs, args.bs, X, Y, meta, device, log)
        old = pd.read_csv(log_path) if log_path.exists() else pd.DataFrame()
        pd.concat([old[old.get("fold", pd.Series(dtype=int)) != k] if len(old) else old, pd.DataFrame(log)]
                  ).to_csv(log_path, index=False)


if __name__ == "__main__":
    main()
