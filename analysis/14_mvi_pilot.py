"""
14_mvi_pilot.py — 影像 pilot：用術前臨床＋CT 影像特徵預測病理微血管侵犯（MVI），並檢查 MVI 與 NTR 的關係。

輸入：影像病人臨床資料 去辨識化.xlsx、data_clean/seg512/（images、masks、meta、pred_segformer_fold*）、models/segformer_b2_fold*.pt
輸出：outputs/mvi_pilot.md、outputs/figures/14_mvi_roc.png、data_clean/mvi_features.csv

設計
  每位病人用醫師審閱的代表切片。腫瘤範圍用 SegFormer 的交叉驗證預測（沒看過該病人的模型），
  模擬「術前全自動」流程；另以現有 mask 計算一次做敏感度分析。
  影像特徵（截圖沒有 HU 與像素間距，所以只用形狀與相對強度）：
    形狀  圓度、凸度（solidity）、偏心率、邊緣不規則度（周長 / 凸包周長）、切片上的腫瘤數
    強度  腫瘤 / 周邊 2–10 像素環的中位數比、腫瘤內變異係數與熵、周邊環的異質性、
          邊緣銳利度（邊界梯度 / 腫瘤平均）、外圈 / 核心強度比（環狀強化或中心壞死）
  深度特徵：SegFormer 編碼器第 3、4 層特徵在預測腫瘤範圍內平均（832 維），交叉驗證內做 PCA 取 10 維。
  模型：L2 logistic regression。重複分層 5-fold 交叉驗證 20 次。
    A 臨床（術前）
    B 影像手工特徵
    C 臨床＋影像手工特徵
    D 臨床＋深度特徵
  MVI 與 NTR：在同一批病人中，以 cause-specific Cox 看病理 MVI 與預測 MVI 機率對 NTR 的關係。
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from scipy import ndimage as ndi
from scipy.spatial import ConvexHull
from sklearn.decomposition import PCA
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score, roc_curve
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
SEG = ROOT / "data_clean" / "seg512"
FIG = ROOT / "outputs" / "figures"
ps.apply()
SEED = 42
MIN_PX = 30

CLIN = ["age", "male", "hbv", "hcv", "log_afp", "platelet", "albi", "icg_r15", "log_ast", "cp_ge6",
        "size_cm", "multi", "log_ttv"]
IMG = ["circularity", "solidity", "eccentricity", "irregularity", "n_slice_lesions", "contrast_ratio",
       "tumor_cv", "tumor_entropy", "ring_heterogeneity", "margin_sharpness", "rim_core_ratio"]
LABELS = {"age": "年齡", "male": "男性", "hbv": "HBsAg 陽性", "hcv": "Anti-HCV 陽性", "log_afp": "log10 AFP",
          "platelet": "血小板", "albi": "ALBI", "icg_r15": "ICG R15", "log_ast": "log10 AST", "cp_ge6": "Child-Pugh ≥ 6",
          "size_cm": "最大腫瘤徑", "multi": "多顆腫瘤", "log_ttv": "log10 腫瘤體積",
          "circularity": "圓度", "solidity": "凸度", "eccentricity": "偏心率", "irregularity": "邊緣不規則度",
          "n_slice_lesions": "切片上腫瘤數", "contrast_ratio": "腫瘤/周邊強度比", "tumor_cv": "腫瘤內變異係數",
          "tumor_entropy": "腫瘤內熵", "ring_heterogeneity": "周邊環異質性", "margin_sharpness": "邊緣銳利度",
          "rim_core_ratio": "外圈/核心強度比"}


# ---------------- 臨床資料 ----------------
def load_clinical() -> pd.DataFrame:
    raw = pd.read_excel(ROOT / "影像病人臨床資料 去辨識化.xlsx")
    num = lambda s: pd.to_numeric(s.astype(str).str.replace(",", "").str.replace("<", "").str.strip(), errors="coerce")
    d = pd.DataFrame({"pid": raw["收案號"]})
    d["age"] = raw["Agen"]
    d["male"] = raw["Sex"].map({1: 1.0, 2: 0.0})  # 0 當缺值
    d["hbv"] = raw["HBsAg"].map({1: 1.0, 2: 0.0})
    d["hcv"] = raw["Anti-HCV"].map({1: 1.0, 2: 0.0})
    d["log_afp"] = np.log10(num(raw["PreopAFP"]).clip(lower=1))
    d["platelet"] = raw["Platelet (×10^9/L)"]
    d["albi"] = np.log10(raw["Bil-T"] * 17.1) * 0.66 + (raw["Alb"] * 10) * -0.085
    d["icg_r15"] = raw["ICG_R15_percent"]
    d["log_ast"] = np.log10(raw["AST"])
    d["cp_ge6"] = (raw["CTP_score"] >= 6).astype(float)
    d["size_cm"] = raw["Pre_TumorA1"]
    d["multi"] = (raw["PreOP_number"] >= 2).astype(float)
    d["log_ttv"] = np.log10(raw["TTV_preOP"])
    d["mvi"] = raw["microvascular invasion_01"]
    # NTR（首次復發超出 Milan）時間：術後到復發日或最後追蹤日
    op = pd.to_datetime(raw["OP_date"])
    rec = pd.to_datetime(raw["Recurrence_date"], errors="coerce")
    fu = pd.to_datetime(raw["Last_followup_date"], errors="coerce")
    recur = raw["DFS_code"] == 1
    d["t"] = np.where(recur & rec.notna(), (rec - op).dt.days, (fu - op).dt.days) / 30.4375
    d["ntr"] = (recur & (raw["RecurBeyondMilan_01"] == 1)).astype(int)
    d.loc[~raw["DFS_code"].isin([0, 1]), "t"] = np.nan
    # 同一收案號兩列（73、196）：MVI 取「任一顆有」，其餘取第一列
    agg = {c: "first" for c in d.columns if c not in ("pid", "mvi")}
    agg["mvi"] = "max"
    return d.groupby("pid", as_index=False).agg(agg)


# ---------------- 影像手工特徵 ----------------
def largest_component(m: np.ndarray) -> tuple[np.ndarray, int]:
    lab, n = ndi.label(m)
    if n == 0:
        return m, 0
    sizes = ndi.sum(m, lab, range(1, n + 1))
    keep = np.where(sizes >= MIN_PX)[0]
    if len(keep) == 0:
        return np.zeros_like(m), 0
    return lab == (1 + int(np.argmax(sizes))), len(keep)


def entropy(x: np.ndarray) -> float:
    h, _ = np.histogram(x, bins=32, range=(0, 255))
    p = h[h > 0] / h.sum()
    return float(-(p * np.log2(p)).sum())


def image_features(img: np.ndarray, mask: np.ndarray) -> dict:
    m, n_les = largest_component(mask)
    out = {k: np.nan for k in IMG}
    out["n_slice_lesions"] = n_les
    if m.sum() < MIN_PX:
        return out
    g = img.astype(float)
    area = m.sum()
    edges = np.abs(np.diff(m.astype(int), axis=0)).sum() + np.abs(np.diff(m.astype(int), axis=1)).sum()
    perim = edges * np.pi / 4
    yx = np.argwhere(m)
    hull = ConvexHull(yx)
    cov = np.cov(yx.T)
    ev = np.sort(np.linalg.eigvalsh(cov))
    out["circularity"] = min(4 * np.pi * area / perim ** 2, 1.0)
    out["solidity"] = area / max(hull.volume, 1)
    out["eccentricity"] = np.sqrt(1 - ev[0] / ev[1]) if ev[1] > 0 else 0.0
    out["irregularity"] = perim / max(hull.area, 1)
    ring = ndi.binary_dilation(m, iterations=10) & ~ndi.binary_dilation(m, iterations=2) & (g > 0)
    t = g[m]
    out["contrast_ratio"] = np.median(t) / max(np.median(g[ring]), 1) if ring.any() else np.nan
    out["tumor_cv"] = t.std() / max(t.mean(), 1)
    out["tumor_entropy"] = entropy(t)
    if ring.any():
        q = np.percentile(g[ring], [25, 50, 75])
        out["ring_heterogeneity"] = (q[2] - q[0]) / max(q[1], 1)
    grad = np.hypot(ndi.sobel(g, 0), ndi.sobel(g, 1))
    boundary = m & ~ndi.binary_erosion(m)
    out["margin_sharpness"] = grad[boundary].mean() / max(t.mean(), 1)
    depth = ndi.distance_transform_edt(m)
    rim, core = m & (depth <= 3), depth > max(depth.max() * 0.5, 3)
    out["rim_core_ratio"] = g[rim].mean() / max(g[core].mean(), 1) if core.any() else np.nan
    return out


# ---------------- 深度特徵 ----------------
def deep_features(meta: pd.DataFrame, X: np.ndarray, P: np.ndarray) -> np.ndarray:
    cache = SEG / "deep_feats_source.npy"
    if cache.exists():
        return np.load(cache)
    import torch
    import torch.nn.functional as F
    from transformers import SegformerConfig, SegformerForSemanticSegmentation
    dev = torch.device("cuda")
    cfg = SegformerConfig.from_pretrained("nvidia/mit-b2", num_labels=2)
    mean = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1).to(dev)
    std = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1).to(dev)
    feats = np.full((len(meta), 64 + 128 + 320 + 512), np.nan, dtype=np.float32)
    for k in sorted(meta.fold.unique()):
        model = SegformerForSemanticSegmentation(cfg)
        model.load_state_dict({n: v.float() for n, v in torch.load(ROOT / "models" / f"segformer_b2_fold{k}.pt").items()})
        model.to(dev).eval()
        for i in np.where(meta.fold.values == k)[0]:
            x = torch.from_numpy(X[i]).float().div(255).view(1, 1, 512, 512).to(dev).repeat(1, 3, 1, 1)
            with torch.no_grad():
                hs = model(pixel_values=(x - mean) / std, output_hidden_states=True).hidden_states
            m = torch.from_numpy((P[i] > 127).astype(np.float32)).view(1, 1, 512, 512).to(dev)
            if m.sum() < MIN_PX:
                continue
            pooled = []
            for h in hs:
                w = F.adaptive_avg_pool2d(m, h.shape[-2:])
                pooled.append(((h * w).sum((2, 3)) / w.sum().clamp(min=1e-6)).squeeze(0).cpu().numpy())
            feats[i] = np.concatenate(pooled)
        del model
        torch.cuda.empty_cache()
    np.save(cache, feats)
    return feats


def build_features() -> tuple[pd.DataFrame, np.ndarray]:
    meta = pd.read_csv(SEG / "meta.csv", dtype={"patient": str})
    X, Y = np.load(SEG / "images.npy"), np.load(SEG / "masks.npy")
    P = np.zeros_like(X)
    for k in sorted(meta.fold.unique()):
        P[meta.fold.values == k] = np.load(SEG / f"pred_segformer_fold{k}.npy")
    src = meta[meta.is_source].copy()
    rows = []
    for i in src.index:
        a = image_features(X[i], P[i] > 127)
        b = image_features(X[i], Y[i] == 1)
        rows.append({"pid": int(src.loc[i, "patient"]), **a, **{f"ref_{k}": v for k, v in b.items()}})
    f = pd.DataFrame(rows).groupby("pid", as_index=False).mean()
    deep_all = deep_features(meta, X, P)
    deep = pd.DataFrame(deep_all[src.index], index=src.patient.astype(int).values).groupby(level=0).mean()
    deep = deep.iloc[:, 64 + 128:]  # 第 3、4 層（320 + 512 維）
    return f, deep


# ---------------- 模型 ----------------
def clf(n_pca: int | None = None):
    steps = [SimpleImputer(strategy="median"), StandardScaler()]
    if n_pca:
        steps.append(PCA(n_components=n_pca, random_state=SEED))
    return make_pipeline(*steps, LogisticRegression(C=0.3, max_iter=5000))


class Combo:
    """臨床特徵 + 深度特徵：深度特徵在訓練折內做 PCA，再和臨床特徵合併。"""

    def __init__(self, n_clin: int, n_pca: int = 10):
        self.n_clin, self.n_pca = n_clin, n_pca

    def fit(self, X, y):
        self.deep = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), PCA(self.n_pca, random_state=SEED))
        Z = self.deep.fit_transform(X[:, self.n_clin:])
        self.m = clf().fit(np.hstack([X[:, :self.n_clin], Z]), y)
        return self

    def predict_proba(self, X):
        return self.m.predict_proba(np.hstack([X[:, :self.n_clin], self.deep.transform(X[:, self.n_clin:])]))


def run_cv(d: pd.DataFrame, deep: np.ndarray, n_rep: int = 20) -> tuple[pd.DataFrame, dict]:
    y = d.mvi.values.astype(int)
    designs = {
        "A 臨床（術前）": (d[CLIN].values, lambda: clf()),
        "B 影像手工特徵": (d[IMG].values, lambda: clf()),
        "C 臨床＋影像手工特徵": (d[CLIN + IMG].values, lambda: clf()),
        "D 臨床＋深度特徵": (np.hstack([d[CLIN].values, deep]), lambda: Combo(len(CLIN))),
        "C′ 臨床＋影像手工特徵（現有 mask）": (d[CLIN + [f"ref_{k}" for k in IMG]].values, lambda: clf()),
    }
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=n_rep, random_state=SEED)
    splits = list(rskf.split(d, y))
    res, probs = [], {}
    for name, (Xd, make) in designs.items():
        oof = np.zeros((n_rep, len(d)))
        for j, (tr, te) in enumerate(splits):
            oof[j // 5, te] = make().fit(Xd[tr], y[tr]).predict_proba(Xd[te])[:, 1]
        aucs = [roc_auc_score(y, o) for o in oof]
        res.append({"model": name, "auc_mean": np.mean(aucs), "auc_sd": np.std(aucs, ddof=1),
                    "brier": np.mean([brier_score_loss(y, o) for o in oof]), "aucs": aucs})
        probs[name] = oof.mean(0)
        print(f"  {name}: AUC {np.mean(aucs):.3f}")
    return pd.DataFrame(res), probs


def boot_diff(y: np.ndarray, p1: np.ndarray, p0: np.ndarray, n: int = 2000) -> tuple[float, float]:
    rng = np.random.default_rng(SEED)
    diffs = []
    for _ in range(n):
        i = rng.integers(0, len(y), len(y))
        if y[i].min() == y[i].max():
            continue
        diffs.append(roc_auc_score(y[i], p1[i]) - roc_auc_score(y[i], p0[i]))
    return tuple(np.percentile(diffs, [2.5, 97.5]))


def fig_roc(y: np.ndarray, probs: dict, res: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(5.6, 5.2))
    colors = {"A 臨床（術前）": ps.SERIES[0], "B 影像手工特徵": ps.TEXT_2, "C 臨床＋影像手工特徵": ps.SERIES[1],
              "D 臨床＋深度特徵": ps.SERIES[2], "C′ 臨床＋影像手工特徵（現有 mask）": ps.SERIES[1]}
    for name, col in colors.items():
        fpr, tpr, _ = roc_curve(y, probs[name])
        auc = res.set_index("model").loc[name, "auc_mean"]
        dashed = name.startswith(("B", "C′"))
        ax.plot(fpr, tpr, color=col, label=f"{name}  AUC {auc:.2f}",
                linestyle=(0, (4, 2)) if dashed else "-", linewidth=1.6 if dashed else 2)
    ax.plot([0, 1], [0, 1], color=ps.GRID, linewidth=1)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1.01)
    ax.set_aspect("equal")
    ax.set_xlabel("1 − 特異度")
    ax.set_ylabel("敏感度")
    ax.set_title(f"術前預測病理 MVI（n={len(y)}，交叉驗證）", loc="left")
    ax.legend(loc="lower right", fontsize=8.5)
    fig.savefig(FIG / "14_mvi_roc.png")
    plt.close(fig)


def main() -> None:
    clin = load_clinical()
    f, deep = build_features()
    d = clin.merge(f, on="pid", how="inner")
    d = d[d.mvi.notna()].reset_index(drop=True)
    deep = deep.loc[d.pid].values
    print(f"n={len(d)}, MVI={int(d.mvi.sum())}")
    d.to_csv(ROOT / "data_clean" / "mvi_features.csv", index=False, encoding="utf-8-sig")
    res, probs = run_cv(d, deep)
    y = d.mvi.values.astype(int)
    fig_roc(y, probs, res)

    # 全資料擬合 C，看哪些特徵貢獻（標準化係數）
    full = clf().fit(d[CLIN + IMG].values, y)
    coef = pd.Series(full[-1].coef_[0], index=CLIN + IMG).sort_values(key=np.abs, ascending=False)
    # 單變項：影像特徵與 MVI
    uni = []
    for k in IMG:
        a = [roc_auc_score(y[d[c].notna()], d[c].dropna()) for c in (k, f"ref_{k}")]
        uni.append((k, a[0], a[1], d[k].corr(d[f"ref_{k}"])))
    shape_r = np.mean([r[3] for r in uni if r[0] in ("circularity", "solidity", "irregularity")])
    inten_r = np.mean([r[3] for r in uni if r[0] in ("contrast_ratio", "tumor_cv", "tumor_entropy", "ring_heterogeneity",
                                                     "margin_sharpness", "rim_core_ratio")])

    # MVI 與 NTR
    s = d[d.t.notna() & (d.t > 0)].copy()
    s["mvi_pred_C"] = probs["C 臨床＋影像手工特徵"][s.index]
    s["mvi_pred_A"] = probs["A 臨床（術前）"][s.index]
    cox_rows = []
    for col, name, scale in [("mvi", "病理 MVI（有 vs 無）", 1), ("mvi_pred_A", "預測 MVI 機率 A（每 10 個百分點）", 10),
                             ("mvi_pred_C", "預測 MVI 機率 C（每 10 個百分點）", 10)]:
        df = pd.DataFrame({"T": s.t, "E": s.ntr, "x": s[col] * scale})
        c = CoxPHFitter().fit(df, "T", "E")
        r = c.summary.loc["x"]
        cox_rows.append(f"| {name} | {r['exp(coef)']:.2f} ({r['exp(coef) lower 95%']:.2f}–{r['exp(coef) upper 95%']:.2f}) | "
                        f"{r['p']:.3f} | {c.concordance_index_:.2f} |")

    ref = res.set_index("model")
    md = ["# 影像 pilot：術前預測微血管侵犯（MVI）\n",
          f"病人：影像組中有臨床資料、也有醫師審閱代表切片的 {len(d)} 人，其中病理 MVI 陽性 {int(y.sum())} 人（{y.mean():.0%}）。"
          "影像特徵使用 SegFormer 的交叉驗證預測範圍，不需要人工圈選。\n",
          "## 交叉驗證（重複分層 5-fold × 20 次）\n",
          "| 模型 | AUC（平均 ± SD） | Brier | 與 A 的 AUC 差（bootstrap 95% CI） |", "|---|---|---|---|"]
    for _, r in res.iterrows():
        if r.model.startswith("A"):
            diff = "—"
        else:
            lo, hi = boot_diff(y, probs[r.model], probs["A 臨床（術前）"])
            diff = f"{roc_auc_score(y, probs[r.model]) - roc_auc_score(y, probs['A 臨床（術前）']):+.3f}（{lo:+.3f} 至 {hi:+.3f}）"
        md.append(f"| {r.model} | {r.auc_mean:.3f} ± {r.auc_sd:.3f} | {r.brier:.3f} | {diff} |")
    gap = ref.loc[[m for m in ref.index if m.startswith("C′")][0], "auc_mean"] - ref.loc["C 臨床＋影像手工特徵", "auc_mean"]
    md.append(f"\nC′ 和 C 的特徵與模型都相同，只差在腫瘤範圍：C′ 用現有 mask，C 用 SegFormer 自動分割。"
              f"C′ 的 AUC 比 C 高 {gap:.3f}。差距來自邊緣形狀特徵（圓度、凸度、邊緣不規則度）："
              f"這些特徵在自動分割和現有 mask 之間的平均相關只有 {shape_r:.2f}，強度特徵則是 {inten_r:.2f}。"
              "自動分割的邊界比較平滑，會抹掉 MVI 最相關的「邊緣不平整」訊號。\n")
    md.append("![ROC](figures/14_mvi_roc.png)\n")
    md.append("## 單一影像特徵與 MVI（AUC > 0.5 表示 MVI 陽性者數值較高，< 0.5 表示較低）\n")
    md.append("| 特徵 | 單變項 AUC（自動分割） | 單變項 AUC（現有 mask） | 兩種範圍的相關 |\n|---|---|---|---|")
    for k, a0, a1, r in sorted(uni, key=lambda r: -abs(r[2] - 0.5)):
        md.append(f"| {LABELS[k]} | {a0:.2f} | {a1:.2f} | {r:.2f} |")
    md.append("\nMVI 陽性的腫瘤在現有 mask 上較不圓、較不凸、邊緣較不規則。這和文獻中的「腫瘤邊緣不平整」是 MVI 徵象一致。")
    md.append("\n模型 C 的標準化係數（前 8 名）：" + "、".join(f"{LABELS[k]} {v:+.2f}" for k, v in coef.head(8).items()) + "\n")
    md.append(f"## MVI 與不可移植復發（同一批病人，n = {len(s)}，NTR {int(s.ntr.sum())}）\n")
    md.append("| 變項 | NTR HR (95% CI) | p | C-index |\n|---|---|---|---|")
    md += cox_rows
    md.append("\n## 解讀與限制\n")
    md.append("- 影像是 JPG 截圖：沒有 HU 值、像素間距，期相也不一致，所以只能用相對強度與形狀；"
              "標準 radiomics（IBSI）需要原始 DICOM。")
    md.append("- 只用一張代表切片，沒有 3D 腫瘤與周邊 5 mm 的完整資訊。")
    md.append("- 邊緣形狀需要精確的邊界。現有 mask 也是 SAM 描出、未經醫師確認邊界，"
              "所以若要用邊緣特徵，分割模型需要以醫師修過邊界的 mask 重新訓練。")
    md.append("- 樣本 167 人，AUC 的信賴區間約 ±0.08；要確認影像的額外價值，需要等 1,000+ 位病人的影像去識別化完成。")
    md.append("- 這批病人包含超出 Milan 的大腫瘤（最大 16.7 cm），和主分析的 Milan 內族群不同。")
    out = ROOT / "outputs" / "mvi_pilot.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
