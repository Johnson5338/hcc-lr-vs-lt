"""
11_seg_prepare.py — 腫瘤分割訓練資料前處理（給 12_seg_train_cv.py 使用）。

輸入：hcc_masks.zip
輸出：data_clean/seg512/（images.npy、masks.npy、unet_prob.npy、meta.csv）

處理
  1. 只用 README 建議的訓練標註（index.csv 的 used_as_training_label = True，共 576 個 mask、568 張影像）。
     同一張影像多顆腫瘤 → 取聯集；同一張影像上「不建議使用」的 mask 區域標成 255（訓練時忽略）。
  2. 去除影像上的彩色標記（箭頭、量測線）：彩色像素以周圍灰階補平。黑白箭頭無法自動辨識，保留。
  3. 補黑邊成正方形（置中）再縮放到 512×512，保留長寬比（不像 tumor_512/ 是直接拉伸）。
  4. 依病人隨機分成 5 折（同一病人的所有影像在同一折），固定亂數種子。
  5. 舊 U-Net 的預測（model_pred/）做相同轉換，供比較。
"""
import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image
from scipy import ndimage as ndi

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
ZIP = ROOT / "hcc_masks.zip"
P = "hcc_masks_2026-11-20/"
OUT = ROOT / "data_clean" / "seg512"
SIZE = 512
N_FOLDS = 5
SEED = 2026


def read(z: zipfile.ZipFile, name: str, mode: str | None = None) -> np.ndarray:
    im = Image.open(io.BytesIO(z.read(P + name)))
    return np.asarray(im.convert(mode) if mode else im)


def remove_color_marks(rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """CT 本身是灰階（R=G=B，彩度為 0），彩度 > 12 的像素就是後加的標記。
    標記區域以周圍未標記像素的高斯加權平均逐步補平（由小到大的 sigma，適用細線也適用文字）。"""
    rgb = rgb.astype(np.int16)
    gray = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    chroma = np.abs(rgb[..., 0] - rgb[..., 1]) + np.abs(rgb[..., 1] - rgb[..., 2])
    n = int((chroma > 12).sum())
    m = ndi.binary_dilation(chroma > 12, iterations=3)
    w = (~m).astype(float)
    for sigma in (3, 6, 12, 24):
        if not m.any():
            break
        fill = ndi.gaussian_filter(gray * w, sigma) / np.maximum(ndi.gaussian_filter(w, sigma), 1e-6)
        upd = m & (ndi.gaussian_filter(w, sigma) > 0.05)
        gray[upd] = fill[upd]
        w[upd] = 1.0
        m &= ~upd
    return gray.clip(0, 255).astype(np.uint8), n


def to_square(a: np.ndarray, resample: int) -> tuple[np.ndarray, dict]:
    h, w = a.shape
    s = max(h, w)
    canvas = np.zeros((s, s), a.dtype)
    top, left = (s - h) // 2, (s - w) // 2
    canvas[top:top + h, left:left + w] = a
    out = np.asarray(Image.fromarray(canvas).resize((SIZE, SIZE), resample))
    return out, {"orig_h": h, "orig_w": w, "pad_top": top, "pad_left": left, "scale": SIZE / s}


def main() -> None:
    z = zipfile.ZipFile(ZIP)
    idx = pd.read_csv(io.BytesIO(z.read(P + "index.csv")), dtype={"patient": str})
    train_stems = sorted(idx.loc[idx.used_as_training_label, "stem"].unique())

    patients = sorted(idx.loc[idx.used_as_training_label, "patient"].unique())
    rng = np.random.default_rng(SEED)
    fold_of = {p: i % N_FOLDS for i, p in enumerate(rng.permutation(patients))}

    imgs, masks, unet, meta = [], [], [], []
    for stem in train_stems:
        g = idx[idx.stem == stem]
        gray, n_marks = remove_color_marks(read(z, f"images/{stem}.jpg", "RGB"))
        lab = np.zeros(gray.shape, np.uint8)
        for f in g.loc[g.used_as_training_label, "mask_file"]:
            lab[read(z, f) > 127] = 1
        for f in g.loc[~g.used_as_training_label, "mask_file"]:
            lab[(read(z, f) > 127) & (lab == 0)] = 255
        prob = read(z, f"model_pred/{stem}.png")

        im512, geo = to_square(gray, Image.BILINEAR)
        lab512, _ = to_square(lab, Image.NEAREST)
        unet512, _ = to_square(prob, Image.BILINEAR)
        imgs.append(im512)
        masks.append(lab512)
        unet.append(unet512)
        pid = g.patient.iloc[0]
        meta.append({"stem": stem, "patient": pid, "fold": fold_of[pid], "is_source": bool((g.kind == "source").any()),
                     "series_no": stem.split("-")[1].rstrip("a"), "color_mark_px": n_marks,
                     "tumor_px_512": int((lab512 == 1).sum()), **geo})

    OUT.mkdir(parents=True, exist_ok=True)
    np.save(OUT / "images.npy", np.stack(imgs))
    np.save(OUT / "masks.npy", np.stack(masks))
    np.save(OUT / "unet_prob.npy", np.stack(unet))
    m = pd.DataFrame(meta)
    m.to_csv(OUT / "meta.csv", index=False, encoding="utf-8-sig")
    print(f"images {len(m)}, patients {m.patient.nunique()}, source slices {m.is_source.sum()}, "
          f"images with color marks removed {(m.color_mark_px > 0).sum()}")
    print("per fold:", m.groupby("fold").agg(images=("stem", "size"), patients=("patient", "nunique"),
                                             source=("is_source", "sum")).to_dict("index"))
    print("tumor px (512) quantiles:", m.tumor_px_512.quantile([0, .1, .5, .9, 1]).to_dict())


if __name__ == "__main__":
    main()
