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
  - --zoom（第 3 次訓練起可用）：一半的訓練影像改成「以腫瘤為中心放大 1.25–2 倍」的視野，讓小腫瘤在訓練時以較大的尺寸出現；
    推論時除了原尺寸，另存放大 1.5 倍輸入的預測（pred_segformer_run{n}_x15_fold{k}.npy），兩者之後取平均。
    測試影像的放大不使用任何標註。
  - --refine（第 4 次訓練起可用）：第二階段模型，「先定位、再放大重畫」。訓練影像一律裁成以單一腫瘤為中心的視窗
    （視窗邊長是腫瘤外接框的 1.6–3.4 倍，中心加隨機偏移；另有兩成是隨機位置的視窗，讓模型學會在沒有腫瘤的視窗不畫），
    放大回 512 再訓練。測試影像的視窗位置來自第一階段的 out-of-fold 預測（前三次訓練的平均、第三次取兩種尺寸，門檻 0.15，
    取機率總和最大的三個區域），完全不使用測試影像的標註；每個區域用 2.4 倍和 3.0 倍兩個視窗各預測一次，
    縮回原尺寸貼回整張影像後取平均。輸出同樣是整張影像的腫瘤機率（pred_segformer_run{n}_fold{k}.npy）。
用法：python analysis/12_seg_train_cv.py [--folds 0 1 2 3 4] [--epochs 40] [--run 3 --zoom] [--run 4 --refine --epochs 30]
"""
import argparse
import gc
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from scipy import ndimage as ndi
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
    def __init__(self, images: np.ndarray, masks: np.ndarray, train: bool, zoom: bool = False):
        self.x, self.y, self.train, self.zoom = images, masks, train, zoom
        self.geo = v2.RandomAffine(degrees=10, translate=(0.05, 0.05), scale=(0.85, 1.15),
                                   fill={tv_tensors.Image: 0, tv_tensors.Mask: 0})
        self.color = v2.ColorJitter(brightness=0.2, contrast=0.25)

    def __len__(self) -> int:
        return len(self.x)

    @staticmethod
    def zoom_in(img: torch.Tensor, msk: torch.Tensor):
        """以腫瘤為中心（加上隨機偏移）裁出 1/1.25 到 1/2 大小的視窗，再放大回原尺寸。只用在訓練影像。"""
        n = img.shape[-1]
        win = int(round(n / float(torch.empty(1).uniform_(1.25, 2.0))))
        pos = (msk == 1).nonzero()
        cy, cx = pos.float().mean(0).tolist() if len(pos) else (n / 2, n / 2)
        jit = torch.empty(2).uniform_(-0.25, 0.25) * win
        y0 = int(min(max(cy + float(jit[0]) - win / 2, 0), n - win))
        x0 = int(min(max(cx + float(jit[1]) - win / 2, 0), n - win))
        img = F.interpolate(img[None, :, y0:y0 + win, x0:x0 + win], size=(n, n), mode="bilinear", align_corners=False)[0]
        msk = F.interpolate(msk[None, None, y0:y0 + win, x0:x0 + win].float(), size=(n, n), mode="nearest")[0, 0].long()
        return tv_tensors.Image(img), tv_tensors.Mask(msk)

    def __getitem__(self, i: int):
        img = tv_tensors.Image(torch.from_numpy(self.x[i]).unsqueeze(0).float() / 255)
        msk = tv_tensors.Mask(torch.from_numpy(self.y[i]).long())
        if self.train and self.zoom and float(torch.rand(1)) < 0.5:
            img, msk = self.zoom_in(img, msk)
        if self.train:
            img, msk = self.geo(img, msk)
            img = self.color(img)
            img = img.clamp(0, 1) ** float(torch.empty(1).uniform_(0.75, 1.35))  # torch 亂數：各 worker 不重複
        img = (img.repeat(3, 1, 1) - MEAN) / STD
        return img.as_subclass(torch.Tensor), msk.as_subclass(torch.Tensor)


def crop_resize(img: torch.Tensor, msk: torch.Tensor | None, cy: float, cx: float, win: float):
    """以 (cy, cx) 為中心、邊長 win 的方形視窗（夾在影像範圍內），放大回原尺寸。回傳影像、遮罩與視窗 (y0, x0, 邊長)。"""
    n = img.shape[-1]
    w = int(round(min(max(win, 48), n)))
    y0 = int(min(max(round(cy - w / 2), 0), n - w))
    x0 = int(min(max(round(cx - w / 2), 0), n - w))
    out = F.interpolate(img[None, :, y0:y0 + w, x0:x0 + w], size=(n, n), mode="bilinear", align_corners=False)[0]
    if msk is not None:
        msk = F.interpolate(msk[None, None, y0:y0 + w, x0:x0 + w].float(), size=(n, n), mode="nearest")[0, 0].long()
    return out, msk, (y0, x0, w)


def lesion_boxes(mask: np.ndarray, min_px: int = 30) -> list:
    """每顆腫瘤（連通區域，至少 min_px 像素）的外接框 (y0, y1, x0, x1)。"""
    lab, n = ndi.label(mask == 1)
    out = []
    for j, sl in enumerate(ndi.find_objects(lab), start=1):
        if (lab[sl] == j).sum() >= min_px:
            out.append((sl[0].start, sl[0].stop, sl[1].start, sl[1].stop))
    return out


class RefineData(Dataset):
    """第二階段（--refine）的訓練資料：以單一腫瘤為中心的放大視窗，另有兩成隨機視窗。"""

    def __init__(self, images: np.ndarray, masks: np.ndarray):
        self.x, self.y = images, masks
        self.boxes = [lesion_boxes(m) for m in masks]
        self.geo = v2.RandomAffine(degrees=10, translate=(0.04, 0.04), scale=(0.9, 1.1),
                                   fill={tv_tensors.Image: 0, tv_tensors.Mask: 0})
        self.color = v2.ColorJitter(brightness=0.2, contrast=0.25)

    def __len__(self) -> int:
        return len(self.x)

    def __getitem__(self, i: int):
        img = torch.from_numpy(self.x[i]).unsqueeze(0).float() / 255
        msk = torch.from_numpy(self.y[i]).long()
        n, boxes = img.shape[-1], self.boxes[i]
        if boxes and float(torch.rand(1)) < 0.8:
            y0, y1, x0, x1 = boxes[int(torch.randint(len(boxes), (1,)))]
            win = max(y1 - y0, x1 - x0) * float(torch.empty(1).uniform_(1.6, 3.4))
            jit = torch.empty(2).uniform_(-0.15, 0.15) * win
            cy, cx = (y0 + y1) / 2 + float(jit[0]), (x0 + x1) / 2 + float(jit[1])
        else:
            win = float(torch.empty(1).uniform_(64, 320))
            cy, cx = (torch.rand(2) * n).tolist()
        img, msk, _ = crop_resize(img, msk, cy, cx, win)
        img, msk = self.geo(tv_tensors.Image(img), tv_tensors.Mask(msk))
        img = self.color(img)
        img = img.clamp(0, 1) ** float(torch.empty(1).uniform_(0.75, 1.35))
        img = (img.repeat(3, 1, 1) - MEAN) / STD
        return img.as_subclass(torch.Tensor), msk.as_subclass(torch.Tensor)


def stage1_prob(folds=range(5)) -> np.ndarray:
    """第一階段的 out-of-fold 機率：前三次訓練的平均，第三次取原尺寸與 1.5 倍兩種輸入的平均（0–1）。"""
    meta = pd.read_csv(DATA / "meta.csv", dtype={"patient": str})
    P = np.zeros((len(meta), 512, 512), np.float32)
    for k in folds:
        r = [np.load(DATA / f"pred_segformer{t}_fold{k}.npy").astype(np.float32) for t in ("", "_run2", "_run3", "_run3_x15")]
        P[meta.fold.values == k] = (r[0] + r[1] + (r[2] + r[3]) / 2) / 3 / 255
    return P


def stage1_regions(prob: np.ndarray, thr: float = 0.15, top: int = 3, min_px: int = 30) -> list:
    """第一階段找到的區域（機率 > thr、至少 min_px 像素），取機率總和最大的 top 個；回傳外接框。"""
    lab, n = ndi.label(prob > thr)
    if n == 0:
        return []
    idx = range(1, n + 1)
    size, mass = np.asarray(ndi.sum(prob > thr, lab, idx)), np.asarray(ndi.sum(prob, lab, idx))
    sl = ndi.find_objects(lab)
    order = [j for j in np.argsort(-mass) if size[j] >= min_px][:top]
    return [(sl[j][0].start, sl[j][0].stop, sl[j][1].start, sl[j][1].stop) for j in order]


@torch.no_grad()
def predict_refine(model, images: np.ndarray, prob1: np.ndarray, device, scales=(2.4, 3.0)) -> np.ndarray:
    """對第一階段找到的每個區域，裁出放大視窗重新預測，縮回原尺寸貼回整張影像；兩個視窗重疊處取平均。不使用標註。"""
    model.eval()
    n = images.shape[-1]
    out = np.zeros(images.shape, np.uint8)
    for i in range(len(images)):
        boxes = stage1_regions(prob1[i])
        if not boxes:
            continue
        img = torch.from_numpy(images[i]).unsqueeze(0).float() / 255
        crops, wins = [], []
        for y0, y1, x0, x1 in boxes:
            for s in scales:
                c, _, w = crop_resize(img, None, (y0 + y1) / 2, (x0 + x1) / 2, max(max(y1 - y0, x1 - x0) * s, 64))
                crops.append((c.repeat(3, 1, 1) - MEAN) / STD)
                wins.append(w)
        with torch.autocast("cuda", dtype=torch.float16):
            logits = model(pixel_values=torch.stack(crops).to(device)).logits
        pr = F.interpolate(logits.float(), size=(n, n), mode="bilinear", align_corners=False).softmax(1)[:, 1:2]
        acc, cnt = torch.zeros(n, n, device=device), torch.zeros(n, n, device=device)
        for j, (y0, x0, w) in enumerate(wins):
            acc[y0:y0 + w, x0:x0 + w] += F.interpolate(pr[j:j + 1], size=(w, w), mode="bilinear", align_corners=False)[0, 0]
            cnt[y0:y0 + w, x0:x0 + w] += 1
        out[i] = (acc / cnt.clamp(min=1) * 255).round().byte().cpu().numpy()
    return out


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
def predict(model, images: np.ndarray, device, scale: float = 1.0) -> np.ndarray:
    """scale > 1：整張影像放大後再預測（不使用標註），機率縮回原尺寸。"""
    model.eval()
    out = []
    ds = SegData(images, np.zeros_like(images), train=False)
    size = int(round(images.shape[-1] * scale))
    for xb, _ in DataLoader(ds, batch_size=8 if scale <= 1.0 else 4):
        xb = xb.to(device)
        if scale != 1.0:
            xb = F.interpolate(xb, size=(size, size), mode="bilinear", align_corners=False)
        with torch.autocast("cuda", dtype=torch.float16):
            logits = model(pixel_values=xb).logits
        logits = F.interpolate(logits.float(), size=images.shape[-2:], mode="bilinear", align_corners=False)
        out.append((logits.softmax(1)[:, 1] * 255).round().byte().cpu().numpy())
    return np.concatenate(out)


def train_fold(k: int, epochs: int, bs: int, X, Y, meta: pd.DataFrame, device, log: list, run: int = 1, zoom: bool = False,
               refine: bool = False, dry: bool = False) -> None:
    tr, te = np.where(meta.fold != k)[0], np.where(meta.fold == k)[0]
    seed, tag = k + 1000 * (run - 1), run_tag(run)    # run 1 與原本完全相同；之後的 run 換亂數種子、另存檔名
    torch.manual_seed(seed)
    np.random.seed(seed)
    model = SegformerForSemanticSegmentation.from_pretrained(
        "nvidia/mit-b2", num_labels=2, id2label={0: "background", 1: "tumor"},
        label2id={"background": 0, "tumor": 1}).to(device)
    enc = [p for n, p in model.named_parameters() if n.startswith("segformer.")]
    head = [p for n, p in model.named_parameters() if not n.startswith("segformer.")]
    opt = torch.optim.AdamW([{"params": enc, "lr": 6e-5}, {"params": head, "lr": 6e-4}], weight_decay=0.01)
    # 資料增強在 CPU 上做，單執行緒會拖慢 GPU；用多個 worker 平行處理
    data = RefineData(X[tr], Y[tr]) if refine else SegData(X[tr], Y[tr], train=True, zoom=zoom)
    dl = DataLoader(data, batch_size=bs, shuffle=True, drop_last=True, num_workers=6, persistent_workers=True, pin_memory=True)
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
            if dry and len(losses) >= 20:              # --dry：只跑 20 步，確認流程
                break
        log.append({"fold": k, "epoch": ep + 1, "train_loss": float(np.mean(losses)), "minutes": (time.time() - t0) / 60})
        print(f"fold {k} epoch {ep + 1}/{epochs} loss {np.mean(losses):.4f} ({(time.time() - t0) / 60:.1f} min)", flush=True)
    if dry:                                            # --dry：預測前 12 張測試影像，不存任何檔案
        j = te[:12]
        pr = predict_refine(model, X[j], stage1_prob([k])[j], device) if refine else predict(model, X[j], device)
        d = [2 * ((pr[a] > 127) & (Y[j[a]] == 1)).sum() / max(((pr[a] > 127).sum() + (Y[j[a]] == 1).sum()), 1) for a in range(len(j))]
        print(f"dry run fold {k}: {len(losses)} steps, loss {np.mean(losses):.3f}, Dice of {len(j)} test images {np.round(d, 2).tolist()}", flush=True)
        return
    if refine:                                         # 第二階段：視窗位置來自第一階段的 out-of-fold 預測
        np.save(DATA / f"pred_segformer{tag}_fold{k}.npy", predict_refine(model, X[te], stage1_prob([k])[te], device))
        print(f"fold {k} done: {len(tr)} train / {len(te)} test images, {(time.time() - t0) / 60:.1f} min", flush=True)
        return
    if zoom:                                           # 放大 1.5 倍輸入的預測先存，原尺寸的預測檔最後才寫（它是「這一折已完成」的記號）
        np.save(DATA / f"pred_segformer{tag}_x15_fold{k}.npy", predict(model, X[te], device, scale=1.5))
    pred = predict(model, X[te], device)
    np.save(DATA / f"pred_segformer{tag}_fold{k}.npy", pred)
    if run == 1:                                       # 重複訓練只留預測結果，不另存權重
        MODELS.mkdir(exist_ok=True)
        torch.save({k_: v.half() for k_, v in model.state_dict().items()}, MODELS / f"segformer_b2_fold{k}.pt")
    print(f"fold {k} done: {len(tr)} train / {len(te)} test images, {(time.time() - t0) / 60:.1f} min", flush=True)


def run_tag(run: int) -> str:
    return "" if run == 1 else f"_run{run}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, nargs="+", default=[0, 1, 2, 3, 4])
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--bs", type=int, default=4)  # 8 會超過 6 GB 顯示卡記憶體
    ap.add_argument("--run", type=int, default=1)  # 2 以上：用不同亂數種子重複訓練，檢查訓練本身的變異
    ap.add_argument("--zoom", action="store_true")  # 以腫瘤為中心放大的增強＋1.5 倍輸入的預測（只給 run 3 以後用）
    ap.add_argument("--refine", action="store_true")  # 第二階段：以第一階段找到的腫瘤為中心放大重畫（只給 run 4 以後用）
    ap.add_argument("--dry", action="store_true")  # 只跑 20 步並預測 12 張影像，不存檔
    args = ap.parse_args()
    assert not (args.zoom and args.run < 3), "--zoom 只用在第 3 次以後的訓練，前兩次的做法不變"
    assert not (args.refine and (args.run < 4 or args.zoom)), "--refine 只用在第 4 次以後的訓練，且不和 --zoom 併用"
    device = torch.device("cuda")
    X, Y = np.load(DATA / "images.npy"), np.load(DATA / "masks.npy")
    meta = pd.read_csv(DATA / "meta.csv", dtype={"patient": str})
    tag = run_tag(args.run)
    log_path = ROOT / "outputs" / f"seg_train_log{tag}.csv"
    for k in args.folds:
        if (DATA / f"pred_segformer{tag}_fold{k}.npy").exists() and not args.dry:
            print(f"fold {k}: prediction exists, skipped (delete the file to retrain)")
            continue
        log: list = []
        train_fold(k, args.epochs, args.bs, X, Y, meta, device, log, args.run, args.zoom, args.refine, args.dry)
        gc.collect()                 # 釋放上一折佔用的顯示卡記憶體；不釋放的話下一折會溢出到共用記憶體而變得極慢
        torch.cuda.empty_cache()
        if args.dry:
            continue
        old = pd.read_csv(log_path) if log_path.exists() else pd.DataFrame()
        pd.concat([old[old.get("fold", pd.Series(dtype=int)) != k] if len(old) else old, pd.DataFrame(log)]
                  ).to_csv(log_path, index=False)


if __name__ == "__main__":
    main()
