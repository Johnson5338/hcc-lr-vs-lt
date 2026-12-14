"""
13_seg_eval.py — 評估 12_seg_train_cv.py 的交叉驗證結果（每張影像都只被「沒看過該病人」的模型預測）。

輸入：data_clean/seg512/（meta.csv、masks.npy、unet_prob.npy、pred_segformer_fold*.npy）
輸出：outputs/seg_cv_results.md、outputs/seg_cv_per_image.csv、outputs/figures/12_*.png、13_*.png

指標（512×512 空間，機率 > 0.5，移除 < 30 像素的小區塊；忽略區不計）
  Dice           每張影像的 Dice
  影像偵測率     預測與腫瘤 mask 有重疊的影像比例
  病灶偵測率     每顆腫瘤（mask 中 ≥ 30 像素的連通區塊）有被預測碰到的比例；
                 mask 有約 40% 的連通區塊是 < 30 像素的碎點（156 張影像），不是真的病灶，所以不算
  偽陽性區塊     不碰到任何腫瘤（外擴 5 像素）的預測區塊數
比較對象：舊 U-Net（model_pred/）。它很可能看過這些影像的標註，所以它的分數是樂觀上限，不是公平對照。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data_clean" / "seg512"
FIG = ROOT / "outputs" / "figures"
ps.apply()
MIN_PX = 30


def binarize(prob: np.ndarray) -> np.ndarray:
    m = prob > 127
    lab, n = ndi.label(m)
    if n:
        sizes = ndi.sum(m, lab, range(1, n + 1))
        m = np.isin(lab, 1 + np.where(sizes >= MIN_PX)[0])
    return m


def metrics(pred: np.ndarray, mask: np.ndarray) -> dict:
    valid = mask != 255
    gt, pr = (mask == 1), pred & valid
    s = gt.sum() + pr.sum()
    lab_gt, n_gt = ndi.label(gt)
    sizes = ndi.sum(gt, lab_gt, range(1, n_gt + 1)) if n_gt else []
    real = [i + 1 for i, s in enumerate(sizes) if s >= MIN_PX]  # mask 裡 < 30 像素的碎點不算一顆腫瘤
    n_gt = len(real)
    hit = [bool((pr & (lab_gt == i)).any()) for i in real]
    lab_pr, n_pr = ndi.label(pr)
    near = ndi.binary_dilation(gt, iterations=5)
    fp = sum(1 for i in range(1, n_pr + 1) if not (near & (lab_pr == i)).any())
    return {"dice": 2 * (gt & pr).sum() / s if s else np.nan, "detected": bool((gt & pr).any()),
            "n_lesions": n_gt, "lesions_hit": int(sum(hit)), "fp_components": fp, "pred_empty": not pr.any()}


def summary_row(name: str, d: pd.DataFrame, prefix: str) -> str:
    q = d[f"{prefix}_dice"].quantile([0.25, 0.5, 0.75])
    les = d[f"{prefix}_lesions_hit"].sum() / d[f"{prefix}_n_lesions"].sum()
    return (f"| {name} | {len(d)} | {d[f'{prefix}_dice'].mean():.2f} | {q[0.5]:.2f} ({q[0.25]:.2f}–{q[0.75]:.2f}) | "
            f"{(d[f'{prefix}_dice'] >= 0.7).mean():.0%} | {d[f'{prefix}_detected'].mean():.0%} | {les:.0%} | "
            f"{d[f'{prefix}_fp_components'].mean():.2f} |")


def fig_hist(d: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7, 3.8))
    bins = np.linspace(0, 1, 21)
    s = d[d.is_source]
    for i, (p, name) in enumerate([("sf", "SegFormer-B2（交叉驗證，未看過該病人）"), ("unet", "舊 U-Net（可能看過，樂觀上限）")]):
        ax.hist(s[f"{p}_dice"], bins=bins, histtype="step", linewidth=2, color=ps.SERIES[i], density=True,
                label=f"{name}，中位 {s[f'{p}_dice'].median():.2f}")
    ax.set_xlabel("Dice")
    ax.set_ylabel("密度")
    ax.set_title(f"醫師審閱代表切片的腫瘤分割 Dice（n={len(s)}）", loc="left")
    ax.legend(loc="upper left")
    fig.savefig(FIG / "12_seg_cv_dice.png")
    plt.close(fig)


def contour(m: np.ndarray) -> np.ndarray:
    return m & ~ndi.binary_erosion(m, iterations=2)


def fig_overlays(d: pd.DataFrame, X: np.ndarray, Y: np.ndarray, P: np.ndarray) -> None:
    s = d[d.is_source].sort_values("sf_dice", ascending=False).reset_index()
    pick = s.iloc[np.linspace(0, len(s) - 1, 12).round().astype(int)]
    fig, axes = plt.subplots(3, 4, figsize=(12, 9.4))
    for ax, (_, r) in zip(axes.flat, pick.iterrows()):
        i = r["index"]
        gt, pr = Y[i] == 1, binarize(P[i])
        rgb = np.stack([X[i]] * 3, -1).astype(float) / 255
        rgb[contour(gt)] = [0.0, 0.85, 0.45]
        rgb[contour(pr)] = [0.96, 0.45, 0.19]
        ys, xs = np.where(gt | pr)
        cy, cx = int(ys.mean()), int(xs.mean())
        half = max(70, int(max(np.ptp(ys), np.ptp(xs)) * 0.8))
        ax.imshow(rgb[max(cy - half, 0):cy + half, max(cx - half, 0):cx + half])
        ax.set_title(f"{r.stem}  Dice {r.sf_dice:.2f}", fontsize=10, loc="left")
        ax.axis("off")
    fig.suptitle("交叉驗證預測（亮綠：現有 mask；橘：SegFormer-B2），依 Dice 由高到低", x=0.01, ha="left",
                 fontsize=12, fontweight="bold", color=ps.TEXT)
    fig.tight_layout()
    fig.savefig(FIG / "13_seg_cv_overlays.png")
    plt.close(fig)


def main() -> None:
    meta = pd.read_csv(DATA / "meta.csv", dtype={"patient": str})
    X, Y, U = np.load(DATA / "images.npy"), np.load(DATA / "masks.npy"), np.load(DATA / "unet_prob.npy")
    P = np.zeros_like(U)
    done = []
    for k in sorted(meta.fold.unique()):
        f = DATA / f"pred_segformer_fold{k}.npy"
        if f.exists():
            P[meta.fold.values == k] = np.load(f)
            done.append(k)
    d = meta[meta.fold.isin(done)].copy()
    rows = []
    for i in d.index:
        a = metrics(binarize(P[i]), Y[i])
        b = metrics(binarize(U[i]), Y[i])
        rows.append({**{f"sf_{k}": v for k, v in a.items()}, **{f"unet_{k}": v for k, v in b.items()}})
    d = pd.concat([d, pd.DataFrame(rows, index=d.index)], axis=1)
    d.to_csv(ROOT / "outputs" / "seg_cv_per_image.csv", index=False, encoding="utf-8-sig")
    fig_hist(d)
    fig_overlays(d, X, Y, P)

    head = ("| 影像 | n | Dice 平均 | Dice 中位數 (IQR) | Dice ≥ 0.7 | 影像偵測率 | 病灶偵測率 | 偽陽性區塊/張 |\n"
            "|---|---|---|---|---|---|---|---|")
    md = ["# SegFormer MiT-B2 腫瘤分割：病人層級 5-fold 交叉驗證\n",
          f"完成的折：{'、'.join(str(int(k)) for k in done)}；{d.patient.nunique()} 位病人、{len(d)} 張影像（README 建議的訓練標註）。"
          "每張影像的預測都來自沒看過該病人的模型。"
          "指標在 512×512 空間計算：機率 > 0.5、移除 < 30 像素區塊；病灶 = mask 中 ≥ 30 像素的連通區塊。\n",
          "## SegFormer-B2（交叉驗證，可當作真實表現的估計）\n", head,
          summary_row("醫師審閱的代表切片", d[d.is_source], "sf"),
          summary_row("其他期別（對位標註）", d[~d.is_source], "sf"),
          summary_row("全部", d, "sf"),
          "\n## 舊 U-Net（同一批影像；很可能看過，屬樂觀上限）\n", head,
          summary_row("醫師審閱的代表切片", d[d.is_source], "unet"),
          summary_row("其他期別（對位標註）", d[~d.is_source], "unet"),
          summary_row("全部", d, "unet")]
    pf = d[d.is_source].groupby("fold").sf_dice.mean()
    md.append(f"\n代表切片 Dice 平均（各折）：" + "、".join(f"折{k} {v:.2f}" for k, v in pf.items())
              + f"；各折間標準差 {pf.std():.2f}\n")
    d["size_bin"] = pd.qcut(d.tumor_px_512, 3, labels=["小", "中", "大"])
    sz = d.groupby("size_bin", observed=True).agg(dice=("sf_dice", "median"), det=("sf_detected", "mean"))
    md.append("依腫瘤大小三等分（全部影像）：" + "、".join(f"{k} Dice {r.dice:.2f}／偵測 {r.det:.0%}" for k, r in sz.iterrows()) + "\n")
    mk = d.groupby(d.color_mark_px > 0).sf_dice.median()
    md.append(f"有彩色標記（已去除）的影像 Dice 中位數 {mk.get(True, np.nan):.2f}，沒有的 {mk.get(False, np.nan):.2f}。\n")
    md.append("![Dice 分布](figures/12_seg_cv_dice.png)\n")
    md.append("![交叉驗證預測](figures/13_seg_cv_overlays.png)\n")
    out = ROOT / "outputs" / "seg_cv_results.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
