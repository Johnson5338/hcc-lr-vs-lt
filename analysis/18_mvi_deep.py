"""
18_mvi_deep.py — 直接用腫瘤影像預測 MVI 的端到端深度學習分類器，病人層級 5-fold（沿用分割的分折）。

目的：14、17 用的是「先畫輪廓、再算特徵」；這支程式改讓網路自己從影像學，看能不能補上自動輪廓丟掉的資訊。

輸入：data_clean/seg512/（影像、分折）
      data_clean/seg512/pred_segformer*_fold{k}.npy（第一階段分割的 out-of-fold 機率，用來定位腫瘤；不使用標註）
      models/segformer_b2_fold{k}.pt（第一次分割訓練的權重，當作 encoder 的起點；第 k 折的權重沒看過第 k 折的病人）
      data_clean/mvi_features.csv（病理 MVI）
輸出：data_clean/mvi_deep_scores.csv（每位病人的 out-of-fold 分數，每個亂數種子一欄）
      outputs/mvi_deep_log.csv
      data_clean/mvi_deep_features.npz（--frozen：不訓練，只取各折分割 encoder 的 512 維特徵）

設計
  - 每張影像以第一階段找到的最強區域為中心裁出視窗（邊長是區域外接框的 2.4 倍，至少 64 像素），縮放到 256 × 256。
    第一階段沒找到區域的影像用整張影像。
  - 模型：MiT-B2 encoder（由該折的分割權重起始）→ 全域平均 → dropout → 線性層，輸出 MVI 的 logit。
  - 訓練：同一位病人的各期相影像都用（標籤相同），增強為視窗大小與位置的抖動、旋轉、翻轉、亮度／對比／gamma。
  - 測試：每張影像取原圖與三種翻轉的平均，再對同一位病人的影像取平均。
  - --frozen：不做任何訓練。每一折的分割 encoder（沒看過該折病人）對所有腫瘤視窗取全域平均特徵，
    之後由 paper/src/more_analyses.py（mvi_deep）在同樣的分折上接一個 logistic regression。
用法：python analysis/18_mvi_deep.py [--seeds 0 1 2] [--epochs 12] [--dry [--device cpu]]
      python analysis/18_mvi_deep.py --frozen --device cpu
"""
import argparse
import importlib.util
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
spec = importlib.util.spec_from_file_location("S12", ROOT / "analysis" / "12_seg_train_cv.py")
S12 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S12)
SIZE = 256


class Crops(Dataset):
    def __init__(self, images, boxes, labels, train: bool):
        self.x, self.b, self.y, self.train = images, boxes, labels, train
        self.rot = v2.RandomAffine(degrees=15, fill=0)
        self.color = v2.ColorJitter(brightness=0.2, contrast=0.25)

    def __len__(self) -> int:
        return len(self.x)

    def __getitem__(self, i: int):
        img = torch.from_numpy(self.x[i]).unsqueeze(0).float() / 255
        n, box = img.shape[-1], self.b[i]
        if box is None:
            cy, cx, win = n / 2, n / 2, float(n)
        else:
            y0, y1, x0, x1 = box
            cy, cx, win = (y0 + y1) / 2, (x0 + x1) / 2, max(max(y1 - y0, x1 - x0) * 2.4, 64)
            if self.train:
                win *= float(torch.empty(1).uniform_(0.85, 1.25))
                jit = torch.empty(2).uniform_(-0.1, 0.1) * win
                cy, cx = cy + float(jit[0]), cx + float(jit[1])
        img = S12.crop_resize(img, None, cy, cx, win)[0]
        img = F.interpolate(img[None], size=(SIZE, SIZE), mode="bilinear", align_corners=False)[0]
        if self.train:
            img = self.color(self.rot(tv_tensors.Image(img))).as_subclass(torch.Tensor)
            if float(torch.rand(1)) < 0.5:
                img = img.flip(-1)
            if float(torch.rand(1)) < 0.5:
                img = img.flip(-2)
            img = img.clamp(0, 1) ** float(torch.empty(1).uniform_(0.75, 1.35))
        return (img.repeat(3, 1, 1) - S12.MEAN) / S12.STD, torch.tensor(float(self.y[i]))


class Net(torch.nn.Module):
    def __init__(self, weights: Path | None):
        super().__init__()
        seg = SegformerForSemanticSegmentation.from_pretrained("nvidia/mit-b2", num_labels=2)
        if weights is not None:
            seg.load_state_dict({k: v.float() for k, v in torch.load(weights, map_location="cpu").items()})
        self.enc = seg.segformer
        self.head = torch.nn.Sequential(torch.nn.Dropout(0.3), torch.nn.Linear(512, 1))

    def forward(self, x):
        return self.head(self.enc(pixel_values=x).last_hidden_state.mean((2, 3))).squeeze(1)


@torch.no_grad()
def predict(model, ds, device) -> np.ndarray:
    model.eval()
    out = []
    for xb, _ in DataLoader(ds, batch_size=16):
        xb = xb.to(device)
        with torch.autocast(device.type, dtype=torch.float16, enabled=device.type == "cuda"):
            p = torch.stack([model(v).float().sigmoid() for v in (xb, xb.flip(-1), xb.flip(-2), xb.flip(-1).flip(-2))]).mean(0)
        out.append(p.cpu().numpy())
    return np.concatenate(out)


@torch.no_grad()
def frozen_features(model, ds, device) -> np.ndarray:
    """Global-average features of the encoder (512 numbers per image), mean of the image and its mirror image."""
    model.eval()
    out = []
    for xb, _ in DataLoader(ds, batch_size=16):
        xb = xb.to(device)
        f = [model.enc(pixel_values=v).last_hidden_state.mean((2, 3)).float() for v in (xb, xb.flip(-1))]
        out.append(torch.stack(f).mean(0).cpu().numpy())
    return np.concatenate(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--dry", action="store_true")        # 一折、幾步，不存檔
    ap.add_argument("--frozen", action="store_true")     # 不訓練，只存各折 encoder 的特徵
    args = ap.parse_args()
    device = torch.device(args.device)
    X = np.load(DATA / "images.npy")
    meta = pd.read_csv(DATA / "meta.csv", dtype={"patient": str})
    mv = pd.read_csv(ROOT / "data_clean" / "mvi_features.csv")
    label = dict(zip(mv.pid.astype(int), mv.mvi.astype(int)))
    pid = meta.patient.astype(int).values
    has = np.array([q in label for q in pid])
    y = np.array([label.get(q, -1) for q in pid])
    prob1 = S12.stage1_prob()
    boxes = [(S12.stage1_regions(prob1[i], top=1) or [None])[0] for i in range(len(X))]
    print(f"{has.sum()} images of {len(set(pid[has]))} patients with a pathological MVI status; "
          f"{sum(b is None for b, h in zip(boxes, has) if h)} images without a located tumour", flush=True)
    if args.frozen:
        idx, t0 = np.where(has)[0], time.time()
        ds = Crops(X[idx], [boxes[i] for i in idx], y[idx], False)
        feats = []
        for k in sorted(meta.fold.unique()):
            feats.append(frozen_features(Net(ROOT / "models" / f"segformer_b2_fold{k}.pt").to(device), ds, device))
            print(f"encoder of fold {k}: {feats[-1].shape}, {(time.time() - t0) / 60:.1f} min", flush=True)
        np.savez_compressed(ROOT / "data_clean" / "mvi_deep_features.npz", feat=np.stack(feats).astype(np.float32), image=idx,
                            pid=pid[idx], fold=meta.fold.values[idx], located=np.array([boxes[i] is not None for i in idx]))
        print("written: data_clean/mvi_deep_features.npz")
        return
    scores, log = pd.DataFrame({"pid": sorted(set(pid[has]))}), []
    for seed in args.seeds:
        col = np.full(len(scores), np.nan)
        for k in sorted(meta.fold.unique()):
            tr, te = np.where(has & (meta.fold.values != k))[0], np.where(has & (meta.fold.values == k))[0]
            torch.manual_seed(1000 * seed + k)
            model = Net(ROOT / "models" / f"segformer_b2_fold{k}.pt").to(device)
            opt = torch.optim.AdamW([{"params": model.enc.parameters(), "lr": 3e-5}, {"params": model.head.parameters(), "lr": 1e-3}], weight_decay=0.05)
            dl = DataLoader(Crops(X[tr], [boxes[i] for i in tr], y[tr], True), batch_size=16, shuffle=True, drop_last=True,
                            num_workers=0 if args.dry else 4, persistent_workers=not args.dry)
            total = args.epochs * len(dl)
            sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 30) * max(0.0, 1 - s / total) ** 0.9)
            scaler, t0 = torch.amp.GradScaler(enabled=device.type == "cuda"), time.time()
            for ep in range(args.epochs):
                model.train()
                losses = []
                for xb, yb in dl:
                    xb, yb = xb.to(device), yb.to(device)
                    with torch.autocast(device.type, dtype=torch.float16, enabled=device.type == "cuda"):
                        loss = F.binary_cross_entropy_with_logits(model(xb).float(), yb)
                    opt.zero_grad(set_to_none=True)
                    scaler.scale(loss).backward()
                    scaler.step(opt)
                    scaler.update()
                    sched.step()
                    losses.append(loss.item())
                    if args.dry and len(losses) >= 2:
                        break
                log.append({"seed": seed, "fold": k, "epoch": ep + 1, "train_loss": float(np.mean(losses)), "minutes": (time.time() - t0) / 60})
                if args.dry:
                    break
            te_use = te[:8] if args.dry else te
            p = predict(model, Crops(X[te_use], [boxes[i] for i in te_use], y[te_use], False), device)
            by = pd.Series(p).groupby(pid[te_use]).mean()
            col[scores.pid.isin(by.index).values] = by.reindex(scores.pid[scores.pid.isin(by.index)]).values
            print(f"seed {seed} fold {k}: final loss {log[-1]['train_loss']:.3f}, {len(tr)} train / {len(te_use)} test images, "
                  f"{(time.time() - t0) / 60:.1f} min", flush=True)
            if args.dry:
                print("dry run finished, nothing saved")
                return
        scores[f"seed{seed}"] = col
        scores.to_csv(ROOT / "data_clean" / "mvi_deep_scores.csv", index=False)
        pd.DataFrame(log).to_csv(ROOT / "outputs" / "mvi_deep_log.csv", index=False)
    print("written: data_clean/mvi_deep_scores.csv")


if __name__ == "__main__":
    main()
