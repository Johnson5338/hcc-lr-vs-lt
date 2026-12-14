"""
17_mvi_more.py — MVI 影像 pilot 的第二輪：還能不能更好，以及「MVI 當中介標籤」到底能幫 P2 多少。

第一部分：預測 MVI（同 14_mvi_pilot.py 的病人、切分與模型，只換影像特徵）
  多期別平均   同一位病人所有有標註的影像（不只代表切片）各算一次特徵再平均，降低單張影像的雜訊。
  多尺度分割   改用 16_seg_tta.py 的多尺度推論結果當腫瘤範圍。
  紋理特徵     加上 radiomics 常用的灰階共生矩陣（GLCM）與一階統計特徵。
  只用邊緣形狀 臨床＋圓度、凸度、邊緣不規則度（文獻指出的 MVI 徵象），特徵少、較不容易過度擬合。

第二部分：MVI 當中介標籤（課程簡報第 18 頁）
  影像組病人都是 2013–2014 年的切除病人。用 2000–2012 年資料訓練的 P2 模型（沒看過他們）算臨床 NTR 風險，
  再看加上 MVI 之後，預測 NTR 的 C-index 增加多少：
    病理 MVI      術後才知道，代表「影像若能完美預測 MVI」的上限。
    預測的 MVI    交叉驗證的預測機率（自動分割版、現有標註版）。

輸入：data_clean/mvi_features.csv（14 產生）、data_clean/seg512/、影像病人臨床資料 去辨識化.xlsx、data_clean/lr_clean.csv
輸出：outputs/mvi_more.md
"""
import importlib.util
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from lifelines.utils import concordance_index
from scipy import stats
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import RepeatedStratifiedKFold

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
SEG = ROOT / "data_clean" / "seg512"
SEED = 42
N_REP = 20
TEX = ["glcm_contrast", "glcm_homogeneity", "glcm_energy", "glcm_correlation", "glcm_entropy", "skewness", "kurtosis"]
SHAPE = ["circularity", "solidity", "irregularity"]


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M14 = load_module("mvi", "14_mvi_pilot.py")
P2 = load_module("p2", "05_p2_competing.py")
CLIN, IMG = M14.CLIN, M14.IMG


def texture_features(img: np.ndarray, mask: np.ndarray, levels: int = 16) -> dict:
    """腫瘤範圍內的灰階共生矩陣（距離 1、四個方向、對稱）與一階統計。"""
    m, _ = M14.largest_component(mask)
    out = {k: np.nan for k in TEX}
    if m.sum() < M14.MIN_PX:
        return out
    g = img.astype(float)
    t = g[m]
    lo, hi = np.percentile(t, [1, 99])
    q = np.clip(((g - lo) / max(hi - lo, 1e-6) * levels).astype(int), 0, levels - 1)
    glcm = np.zeros((levels, levels))
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        m2, q2 = np.roll(m, (-dy, -dx), axis=(0, 1)), np.roll(q, (-dy, -dx), axis=(0, 1))
        pair = m & m2
        if dy:
            pair[-dy:, :] = False
        if dx > 0:
            pair[:, -dx:] = False
        if dx < 0:
            pair[:, :-dx] = False
        np.add.at(glcm, (q[pair], q2[pair]), 1)
    if glcm.sum() == 0:
        return out
    p = (glcm + glcm.T) / (2 * glcm.sum())
    i, j = np.indices(p.shape)
    mu = (i * p).sum()
    sd = np.sqrt(((i - mu) ** 2 * p).sum())
    out.update(glcm_contrast=((i - j) ** 2 * p).sum(), glcm_homogeneity=(p / (1 + (i - j) ** 2)).sum(),
               glcm_energy=(p ** 2).sum(), glcm_correlation=(((i - mu) * (j - mu) * p).sum() / sd ** 2) if sd > 0 else 0.0,
               glcm_entropy=-(p[p > 0] * np.log2(p[p > 0])).sum(), skewness=stats.skew(t), kurtosis=stats.kurtosis(t))
    return out


def extra_features(pids: np.ndarray) -> pd.DataFrame:
    meta = pd.read_csv(SEG / "meta.csv", dtype={"patient": str})
    X, Y = np.load(SEG / "images.npy"), np.load(SEG / "masks.npy")
    P = np.zeros_like(X)
    for k in sorted(meta.fold.unique()):
        P[meta.fold.values == k] = np.load(SEG / f"pred_segformer_fold{k}.npy")
    T = np.load(SEG / "pred_segformer_tta.npy") if (SEG / "pred_segformer_tta.npy").exists() else None
    meta["pid"] = meta.patient.astype(int)
    rows = []
    for pid in pids:
        g = meta[meta.pid == pid]
        src = g[g.is_source]
        r = {"pid": pid, "n_phases": len(g)}
        mp = pd.DataFrame([M14.image_features(X[i], P[i] > 127) for i in g.index]).mean()          # 多期別平均
        r.update({f"mp_{k}": mp[k] for k in IMG})
        if T is not None:
            tt = pd.DataFrame([M14.image_features(X[i], T[i] > 127) for i in src.index]).mean()   # 多尺度分割
            r.update({f"tta_{k}": tt[k] for k in IMG})
        a = pd.DataFrame([texture_features(X[i], P[i] > 127) for i in src.index]).mean()
        b = pd.DataFrame([texture_features(X[i], Y[i] == 1) for i in src.index]).mean()
        r.update({k: a[k] for k in TEX})
        r.update({f"ref_{k}": b[k] for k in TEX})
        rows.append(r)
    return pd.DataFrame(rows)


def cv(Xd: np.ndarray, y: np.ndarray, splits) -> tuple[list[float], np.ndarray]:
    oof = np.zeros((N_REP, len(y)))
    for j, (tr, te) in enumerate(splits):
        oof[j // 5, te] = M14.clf().fit(Xd[tr], y[tr]).predict_proba(Xd[te])[:, 1]
    return [roc_auc_score(y, o) for o in oof], oof.mean(0)


def p2_risk_for_imaging() -> pd.DataFrame:
    """用來源 X（2000–2012）訓練的 MT 模型，替影像組病人（2013–2014）算 5 年 NTR 風險。"""
    raw = pd.read_excel(ROOT / "影像病人臨床資料 去辨識化.xlsx")
    num = lambda s: pd.to_numeric(s.astype(str).str.replace(",", "").str.replace("<", "").str.strip(), errors="coerce")  # noqa: E731
    q = pd.DataFrame({"pid": raw["收案號"]})
    q["age"] = raw["Agen"]
    q["male"] = raw["Sex"].map({1: 1.0, 2: 0.0})
    q["hbv"] = raw["HBsAg"].map({1: 1.0, 2: 0.0})
    q["hcv"] = raw["Anti-HCV"].map({1: 1.0, 2: 0.0})
    q["log_afp"] = np.log10(num(raw["PreopAFP"]).clip(lower=1))
    q["platelet"] = raw["Platelet (×10^9/L)"]
    wbc = num(raw["White blood cell (×109/L)"])
    q["wbc"] = np.where(wbc > 300, wbc / 1000, wbc)
    q["nlr"] = num(raw["Ratio of Neutrophil (%)"]) / num(raw["Ratio of Lymphocyte (%)"]).replace(0, np.nan)
    q["albi"] = np.log10(raw["Bil-T"] * 17.1) * 0.66 + (raw["Alb"] * 10) * -0.085
    q["inr"] = num(raw["INR"])
    q["cp_ge6"] = (raw["CTP_score"] >= 6).astype(float)
    q["multi_tumor"] = (raw["PreOP_number"] >= 2).astype(float)
    q["max_size_cm"] = raw["Pre_TumorA1"]
    q["log_ttv"] = np.log10(raw["TTV_preOP"].clip(lower=0.01))
    n = raw["PreOP_number"]
    q["milan_in"] = ((n == 1) & (q.max_size_cm <= 5)) | ((n >= 2) & (n <= 3) & (q.max_size_cm <= 3))
    q = q.groupby("pid", as_index=False).first()
    c = P2.load_lr()
    models = P2.fit_cr(c[c.source == "X"], P2.FEATS_T)
    q["p2"] = P2.at(P2.predict_cif(models, q, P2.FEATS_T), 60)
    return q[["pid", "p2", "milan_in"]]


def cox_c(df: pd.DataFrame, cols: list[str]) -> tuple[CoxPHFitter, float]:
    m = CoxPHFitter().fit(df[["T", "E"] + cols], "T", "E")
    return m, concordance_index(df["T"], -m.predict_partial_hazard(df[cols]), df["E"])


def increment(s: pd.DataFrame, add: str, n_boot: int = 500) -> dict:
    """在臨床 NTR 風險之外加上一個變項：HR、C-index 的變化與 bootstrap 95% CI。"""
    base, c0 = cox_c(s, ["risk"])
    full, c1 = cox_c(s, ["risk", add])
    r = full.summary.loc[add]
    rng = np.random.default_rng(SEED)
    d = []
    for _ in range(n_boot):
        b = s.iloc[rng.integers(0, len(s), len(s))]
        try:
            d.append(cox_c(b, ["risk", add])[1] - cox_c(b, ["risk"])[1])
        except Exception:
            pass
    lo, hi = np.percentile(d, [2.5, 97.5])
    return {"hr": r["exp(coef)"], "lo": r["exp(coef) lower 95%"], "hi": r["exp(coef) upper 95%"], "p": r["p"],
            "c0": c0, "c1": c1, "dlo": lo, "dhi": hi}


def main() -> None:
    d = pd.read_csv(ROOT / "data_clean" / "mvi_features.csv")
    d = d.merge(extra_features(d.pid.values), on="pid", how="left")
    y = d.mvi.values.astype(int)
    splits = list(RepeatedStratifiedKFold(n_splits=5, n_repeats=N_REP, random_state=SEED).split(d, y))
    ref = [f"ref_{k}" for k in IMG]
    has_tta = "tta_circularity" in d
    designs = {
        "A 臨床（術前）": CLIN,
        "C 臨床＋影像（代表切片，自動分割）": CLIN + IMG,
        "C′ 臨床＋影像（代表切片，現有標註）": CLIN + ref,
        "臨床＋影像（多期別平均，自動分割）": CLIN + [f"mp_{k}" for k in IMG],
        **({"臨床＋影像（代表切片，多尺度分割）": CLIN + [f"tta_{k}" for k in IMG]} if has_tta else {}),
        "臨床＋影像＋紋理（自動分割）": CLIN + IMG + TEX,
        "臨床＋影像＋紋理（現有標註）": CLIN + ref + [f"ref_{k}" for k in TEX],
        "臨床＋邊緣形狀三特徵（自動分割）": CLIN + SHAPE,
        "臨床＋邊緣形狀三特徵（多期別平均）": CLIN + [f"mp_{k}" for k in SHAPE],
        "臨床＋邊緣形狀三特徵（現有標註）": CLIN + [f"ref_{k}" for k in SHAPE],
    }
    res, probs = {}, {}
    for name, cols in designs.items():
        res[name], probs[name] = cv(d[cols].values, y, splits)
        print(f"  {name}: AUC {np.mean(res[name]):.3f}", flush=True)
    pa = probs["A 臨床（術前）"]

    md = ["# MVI 影像 pilot 第二輪：還能不能更好\n",
          f"病人、切分與模型同 `14_mvi_pilot.py`（n = {len(d)}，MVI 陽性 {int(y.sum())}；L2 logistic，重複 5-fold × {N_REP}）。"
          "只換影像特徵的算法。樣本只有 167 人，AUC 差距小於 0.05 都在誤差範圍內。\n",
          "## 預測 MVI\n",
          "| 模型 | AUC（平均 ± SD） | 與 A 的差（bootstrap 95% CI） |", "|---|---|---|"]
    for name in designs:
        if name.startswith("A "):
            diff = "—"
        else:
            lo, hi = M14.boot_diff(y, probs[name], pa)
            diff = f"{roc_auc_score(y, probs[name]) - roc_auc_score(y, pa):+.3f}（{lo:+.3f} 至 {hi:+.3f}）"
        md.append(f"| {name} | {np.mean(res[name]):.3f} ± {np.std(res[name], ddof=1):.3f} | {diff} |")
    # 單變項：邊緣形狀本身和 MVI 的關係
    def uni(col: str) -> float:
        v = d[col].fillna(d[col].median())
        a = roc_auc_score(y, v)
        return max(a, 1 - a)
    md += ["\n## 邊緣形狀三特徵各自和 MVI 的關係（單變項 AUC）\n",
           "| 特徵 | 現有標註 | 自動分割 | 多期別平均 | 與腫瘤大小的相關（現有標註） |", "|---|---|---|---|---|"]
    for k in SHAPE:
        md.append(f"| {M14.LABELS[k]} | {uni('ref_' + k):.2f} | {uni(k):.2f} | {uni('mp_' + k):.2f} | {d['ref_' + k].corr(d.size_cm):+.2f} |")
    md.append("\nAUC 取 0.5 以上的方向（越不圓、越不凸、邊緣越不規則，MVI 越多）。\n")
    md += ["## 邊緣形狀特徵和「現有標註」算出來的有多一致\n",
           "| 腫瘤範圍 | 圓度 | 凸度 | 邊緣不規則度 | 平均相關 |", "|---|---|---|---|---|"]
    for nm, pre in [("代表切片，自動分割", ""), ("多期別平均，自動分割", "mp_")] + ([("代表切片，多尺度分割", "tta_")] if has_tta else []):
        r = [d[f"{pre}{k}"].corr(d[f"ref_{k}"]) for k in SHAPE]
        md.append(f"| {nm} | {r[0]:.2f} | {r[1]:.2f} | {r[2]:.2f} | {np.mean(r):.2f} |")
    md.append(f"\n每位病人平均有 {d.n_phases.mean():.1f} 張有標註的影像可以平均。\n")
    auto = [n for n in designs if "自動分割" in n or "多尺度" in n or "多期別" in n]
    best_auto = max(auto, key=lambda n: np.mean(res[n]))
    sig = [n for n in designs if not n.startswith("A ") and M14.boot_diff(y, probs[n], pa)[0] > 0]
    concl = ["## 小結\n",
             f"- 用自動分割的 {len(auto)} 種做法，沒有一種超過只用臨床的模型（最好的是「{best_auto}」，AUC {np.mean(res[best_auto]):.3f}，"
             f"臨床 {np.mean(res['A 臨床（術前）']):.3f}）。多期別平均、多尺度分割、紋理特徵都沒有幫助。",
             "- 自動分割和現有標註算出來的邊緣形狀幾乎不相關（上表）。Dice 高不代表邊界的形狀對；影像特徵要有用，卡在邊界的準確度。"]
    if sig:
        concl.append(f"- {len(designs) - 1} 個比較中，信賴區間不含 0 的只有：" + "、".join(f"「{n}」" for n in sig)
                     + "。它用的是現有標註而不是自動分割，而且是多個比較中的一個，要用新資料確認。方向和文獻（邊緣不平整者 MVI 較多）一致。")
    else:
        concl.append(f"- {len(designs) - 1} 個比較的信賴區間都包含 0。")
    md += concl + [""]

    # ---- MVI 當中介標籤 ----
    s = d.merge(p2_risk_for_imaging(), on="pid", how="left")
    s["mvi_pred_auto"] = probs["C 臨床＋影像（代表切片，自動分割）"]
    s["mvi_pred_ref"] = probs["C′ 臨床＋影像（代表切片，現有標註）"]
    s["mvi_pred_clin"] = pa
    s = s[s.t.notna() & (s.t > 0) & s.p2.notna()].copy()
    z = np.log(s.p2 / (1 - s.p2))
    s["risk"] = (z - z.mean()) / z.std()
    for k in ("mvi_pred_auto", "mvi_pred_ref", "mvi_pred_clin"):
        s[k] = s[k] * 10                                   # 每 10 個百分點
    s["T"], s["E"] = s.t, s.ntr
    md += ["## MVI 當中介標籤：加進臨床 NTR 風險後，預測 NTR 能進步多少\n",
           "臨床 NTR 風險來自 2000–2012 年資料訓練的 MT 模型，沒有看過這批 2013–2014 年的病人。"
           "「C 的增加」是在同一批病人上配適再評估，會略偏樂觀。\n"]
    for title, sub in [("全部影像組病人", s), ("其中術前符合 Milan 的病人", s[s.milan_in])]:
        base_c = cox_c(sub, ["risk"])[1]
        md += [f"### {title}（n = {len(sub)}，NTR {int(sub.E.sum())}）\n",
               f"只用臨床 NTR 風險：C-index {base_c:.3f}。\n",
               "| 加上的變項 | HR（95% CI） | p | C-index | C 的增加（95% CI） |", "|---|---|---|---|---|"]
        for col, nm in [("mvi", "病理 MVI（術後才知道，代表上限）"), ("mvi_pred_ref", "預測 MVI：臨床＋影像，現有標註（每 10 個百分點）"),
                        ("mvi_pred_auto", "預測 MVI：臨床＋影像，自動分割（每 10 個百分點）"),
                        ("mvi_pred_clin", "預測 MVI：只用臨床（每 10 個百分點）")]:
            r = increment(sub, col)
            md.append(f"| {nm} | {r['hr']:.2f}（{r['lo']:.2f}–{r['hi']:.2f}） | {r['p']:.3f} | {r['c1']:.3f} | "
                      f"{r['c1'] - r['c0']:+.3f}（{r['dlo']:+.3f} 至 {r['dhi']:+.3f}） |")
        md.append("")
    md += ["- 病理 MVI 本身對 NTR 有額外的預測力，所以「先預測 MVI、再餵給復發模型」的構想有根據。",
           "- 但目前預測出來的 MVI（AUC 0.64–0.71）加進去沒有幫助。要讓這條路有用，MVI 的預測必須比現在準很多。"
           "Xia 2023 的外部驗證 AUC 是 0.72（只用 radiomics）與 0.84（再加上放射科醫師判讀的語意特徵），用的是原始 CT 而不是截圖。",
           "- 影像組只有 2013–2014 年的病人，Milan 內的 NTR 事件不到 20 個，上限的估計很不穩。\n"]
    out = ROOT / "outputs" / "mvi_more.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
