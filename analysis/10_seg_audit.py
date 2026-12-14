"""
10_seg_audit.py — 盤點 hcc_masks.zip：影像狀況、標註來源，以及先前 U-Net 腫瘤分割的吻合度。

輸入：hcc_masks.zip（直接從 zip 讀取，不解壓）
輸出：outputs/seg_audit.md、outputs/seg_audit_per_image.csv、outputs/figures/10_*.png、11_*.png

評估方式
  「標準答案」= 同一張影像上所有腫瘤 mask 的聯集（README 的建議做法）。
  注意：這些 mask 本身沒有經過醫師確認邊界；而且 U-Net 很可能就是用 used_as_training_label = True
  的 mask 訓練的（zip 內沒有訓練/測試切分紀錄），所以對這些影像的分數是「訓練集表現」，會偏樂觀。
  影像依 mask 品質分層：
    source       醫師審閱的代表切片（Method A 經醫師勾選正確，或醫師圈位置後由 SAM 描邊）
    prop_clean   由代表切片對位到其他期別，QC 無異常（多數用作訓練標註）
    prop_flagged 對位品質不確定（poor_alignment 等），README 建議不要當標註
"""
import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
ZIP = ROOT / "hcc_masks.zip"
P = "hcc_masks_2026-11-20/"
FIG = ROOT / "outputs" / "figures"
ps.apply()
TIERS = {"source": "醫師審閱的代表切片", "prop_clean": "對位到其他期別（QC 正常）", "prop_flagged": "對位到其他期別（QC 有疑慮）"}


def read_png(z: zipfile.ZipFile, name: str) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(z.read(P + name))))


def dice(a: np.ndarray, b: np.ndarray) -> float:
    s = a.sum() + b.sum()
    return 2 * (a & b).sum() / s if s else np.nan


def audit(z: zipfile.ZipFile, idx: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for stem, g in idx.groupby("stem"):
        img = np.asarray(Image.open(io.BytesIO(z.read(P + f"images/{stem}.jpg"))).convert("RGB")).astype(int)
        gt = np.zeros(img.shape[:2], bool)
        for f in g.mask_file:
            gt |= read_png(z, f) > 127
        prob = read_png(z, f"model_pred/{stem}.png").astype(float) / 255
        pred = prob > 0.5
        liver = read_png(z, f"liver_B/{stem}.png") > 127

        if (g.kind == "source").any():
            tier = "source"
        elif g.qc_flags.isna().all():
            tier = "prop_clean"
        else:
            tier = "prop_flagged"

        lab, n = ndi.label(pred)
        near_gt = ndi.binary_dilation(gt, iterations=5)
        fp_comp = sum(1 for i in range(1, n + 1) if not (near_gt & (lab == i)).any())
        chroma = np.abs(img[..., 0] - img[..., 1]) + np.abs(img[..., 1] - img[..., 2])
        body = img.max(-1) > 30
        rows.append({
            "stem": stem, "patient": g.patient.iloc[0], "series_no": stem.split("-")[1].rstrip("a"),
            "tier": tier, "trained": bool(g.used_as_training_label.any()), "n_masks": len(g),
            "h": img.shape[0], "w": img.shape[1],
            "gt_area_frac": gt.mean(), "dice": dice(pred, gt), "iou": (pred & gt).sum() / max((pred | gt).sum(), 1),
            "recall": (pred & gt).sum() / gt.sum(), "precision": (pred & gt).sum() / pred.sum() if pred.sum() else np.nan,
            "detected": bool((pred & gt).any()), "pred_empty": not pred.any(), "max_prob": prob.max(),
            "fp_components": fp_comp, "tumor_in_liver": (gt & liver).sum() / gt.sum(),
            "liver_frac_of_body": liver.sum() / max(body.sum(), 1),
            "annot_px": int((chroma > 60).sum()),
        })
    return pd.DataFrame(rows)


def contour(m: np.ndarray) -> np.ndarray:
    return m & ~ndi.binary_erosion(m, iterations=3)


def fig_dice(d: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(7, 3.8))
    bins = np.linspace(0, 1, 21)
    for i, t in enumerate(TIERS):
        x = d.loc[d.tier == t, "dice"]
        ax.hist(x, bins=bins, histtype="step", linewidth=2, color=ps.SERIES[i], density=True,
                label=f"{TIERS[t]}（n={len(x)}，中位 {x.median():.2f}）")
    ax.set_xlabel("Dice（U-Net 預測 vs 腫瘤 mask）")
    ax.set_ylabel("密度")
    ax.set_title("先前 U-Net 的腫瘤分割吻合度（偏樂觀：多數影像可能在訓練集內）", loc="left")
    ax.legend(loc="upper center")
    fig.savefig(FIG / "10_seg_dice_by_tier.png")
    plt.close(fig)


def fig_overlays(z: zipfile.ZipFile, d: pd.DataFrame, idx: pd.DataFrame) -> None:
    """代表切片：依 Dice 由高到低各取幾張（亮綠 = mask，橘 = U-Net）。"""
    s = d[d.tier == "source"].sort_values("dice", ascending=False).reset_index(drop=True)
    pick = s.iloc[np.linspace(0, len(s) - 1, 12).round().astype(int)]
    fig, axes = plt.subplots(3, 4, figsize=(12, 9.4))
    for ax, (_, r) in zip(axes.flat, pick.iterrows()):
        img = np.asarray(Image.open(io.BytesIO(z.read(P + f"images/{r.stem}.jpg"))).convert("L"))
        gt = np.zeros(img.shape, bool)
        for f in idx.loc[idx.stem == r.stem, "mask_file"]:
            gt |= read_png(z, f) > 127
        pred = read_png(z, f"model_pred/{r.stem}.png") > 127
        rgb = np.stack([img] * 3, -1).astype(float) / 255
        rgb[contour(gt)] = [0.0, 0.85, 0.45]
        rgb[contour(pred)] = [0.96, 0.45, 0.19]
        ys, xs = np.where(gt | pred) if (gt | pred).any() else np.where(gt)
        cy, cx = int(ys.mean()), int(xs.mean())
        half = max(120, int(max(np.ptp(ys), np.ptp(xs)) * 0.9))
        y0, x0 = max(cy - half, 0), max(cx - half, 0)
        ax.imshow(rgb[y0:cy + half, x0:cx + half])
        ax.set_title(f"{r.stem}  Dice {r.dice:.2f}", fontsize=10, loc="left")
        ax.axis("off")
    fig.suptitle("代表切片的分割比對（亮綠：現有 mask；橘：U-Net 預測），依 Dice 由高到低", x=0.01, ha="left",
                 fontsize=12, fontweight="bold", color=ps.TEXT)
    fig.tight_layout()
    fig.savefig(FIG / "11_seg_overlays.png")
    plt.close(fig)


def main() -> None:
    z = zipfile.ZipFile(ZIP)
    idx = pd.read_csv(io.BytesIO(z.read(P + "index.csv")), dtype={"patient": str})
    pts = pd.read_csv(io.BytesIO(z.read(P + "patients.csv")), dtype={"patient": str})
    d = audit(z, idx)
    d.to_csv(ROOT / "outputs" / "seg_audit_per_image.csv", index=False, encoding="utf-8-sig")
    fig_dice(d)
    fig_overlays(z, d, idx)

    md = ["# 腫瘤分割與影像盤點（hcc_masks_2026-11-20）\n"]
    ans = pts.doctor_round1_answer.fillna("未作答").value_counts()
    md.append("## 先前的分割方法與醫師審閱\n")
    md.append(f"- 醫師第一輪審閱 {len(pts)} 位病人的代表切片：Method A 正確 {ans.get('A', 0)}、兩者都不對 {ans.get('neither', 0)}、"
              f"沒有腫瘤 {ans.get('notumor', 0)}、未作答 {ans.get('未作答', 0)}。Method B 從未被選為正確。")
    has_tumor = ans.get("A", 0) + ans.get("neither", 0)
    md.append(f"- 也就是 Method A 的腫瘤分割，在有腫瘤的病人中約 {ans.get('A', 0) / has_tumor:.0%} 被醫師判定正確。")
    md.append("- 之後以醫師圈的位置＋SAM 描邊補齊，再對位到其他期別，最後訓練了一個 U-Net（`model_pred/`）。\n")

    md.append("## U-Net 腫瘤分割吻合度（機率 > 0.5）\n")
    md.append("| 影像分層 | 影像數 | Dice 中位數 (IQR) | Dice ≥ 0.7 | 有偵測到（重疊 > 0） | 完全沒預測 | 平均偽陽性區塊數 |")
    md.append("|---|---|---|---|---|---|---|")
    for t, name in TIERS.items():
        x = d[d.tier == t]
        q = x.dice.quantile([0.25, 0.5, 0.75])
        md.append(f"| {name} | {len(x)} | {q[0.5]:.2f} ({q[0.25]:.2f}–{q[0.75]:.2f}) | {(x.dice >= 0.7).mean():.0%} | "
                  f"{x.detected.mean():.0%} | {x.pred_empty.mean():.0%} | {x.fp_components.mean():.2f} |")
    tr = d.groupby("trained").dice.median()
    md.append(f"\n有用作訓練標註的影像 Dice 中位數 {tr.get(True, np.nan):.2f}，沒有的 {tr.get(False, np.nan):.2f}"
              "（後者 mask 品質較差，兩者都不是乾淨的測試集）。\n")
    d["size_bin"] = pd.qcut(d.gt_area_frac, 3, labels=["小", "中", "大"])
    sz = d[d.tier == "source"].groupby("size_bin", observed=True).dice.median()
    md.append("代表切片依腫瘤大小（mask 占影像面積）分三組的 Dice 中位數：" + "、".join(f"{k} {v:.2f}" for k, v in sz.items()) + "\n")
    ser = d.groupby("series_no").agg(n=("stem", "size"), dice=("dice", "median"), det=("detected", "mean"))
    md.append("依影像序號（同一病人第幾張）：" + "、".join(f"#{k} Dice {r.dice:.2f}／偵測 {r.det:.0%}（n={int(r.n)}）" for k, r in ser.iterrows()) + "\n")
    md.append("![Dice 分布](figures/10_seg_dice_by_tier.png)\n")
    md.append("![分割比對](figures/11_seg_overlays.png)\n")

    md.append("## 影像狀況\n")
    md.append(f"- {d.patient.nunique()} 位病人、{len(d)} 張影像；每位病人多為 6 張（同一切面附近的不同顯影期，前 4 張與後 2 張常來自不同次 CT）。")
    md.append(f"- 格式：JPG 截圖（RGB 但內容為灰階），不是 DICOM，**沒有 HU 值、像素間距、切片厚度**；"
              f"解析度不一（寬 {d.w.min()}–{d.w.max()}、高 {d.h.min()}–{d.h.max()} px），視野與縮放比例也不一致。")
    ann = d.annot_px > 30
    md.append(f"- {ann.sum()} 張影像有彩色標記（箭頭等，最多 {d.annot_px.max()} 個彩色像素），而且通常指向腫瘤 → 模型可能學到「看箭頭」，訓練前應去除或遮蔽。")
    md.append(f"- 腫瘤 mask 落在肝臟 mask 內的比例中位數 {d.tumor_in_liver.median():.0%}；"
              f"低於 50% 的影像 {(d.tumor_in_liver < 0.5).sum()} 張（肝臟 mask 或腫瘤 mask 至少一個有問題）。")
    md.append(f"- 標註：{len(idx)} 個 mask 全部 `edge_verified_by_doctor = False`；QC 標記有疑慮的對位 mask {idx.qc_flags.notna().sum()} 個。")
    out = ROOT / "outputs" / "seg_audit.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
