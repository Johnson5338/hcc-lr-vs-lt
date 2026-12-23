"""
25_model_v2.py — 去重複後重新比較 NTR 模型，並和臨床醫師的舊分數（0–10 分，原切點 4）比較辨識力。

輸入：data_clean/lr_clean_v2.csv、lt_clean_v2.csv（24_clean_v2.py）
輸出：outputs/model_v2.md、data_clean/risk_v2_lr.csv、data_clean/risk_v2_lt.csv

族群：全部切除、其中術前 Milan 內。評估：重複分層 5-fold × 3 的交叉驗證，以及時間外驗證（2000–2012 訓練 → 2013–2018 測試）。
訓練範圍：「Milan」只用 Milan 內的病人訓練；「全部」用全部切除病人訓練，一律在同一批病人上評估。
選模型規則（看結果前先寫下）：只考慮移植組也能算的變項；取 Milan 內「交叉驗證 C 與時間外 C 的平均」最高者；差距 < 0.01 選較簡單的。
差異的 95% CI：同一批病人配對 bootstrap 1,000 次。
"""
import importlib.util
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.impute import SimpleImputer
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.pipeline import make_pipeline
from sksurv.ensemble import GradientBoostingSurvivalAnalysis, RandomSurvivalForest
from sksurv.metrics import concordance_index_censored, cumulative_dynamic_auc
from sksurv.util import Surv

sys.path.insert(0, str(Path(__file__).parent))
warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
DC = ROOT / "data_clean"
spec = importlib.util.spec_from_file_location("p2", Path(__file__).parent / "05_p2_competing.py")
P2 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P2)
SEED = 42
FT = P2.FEATS_T
F4 = ["max_size_cm", "multi_tumor", "log_afp", "albi"]
FS = ["max_size_cm", "multi_tumor", "log_afp", "nlr", "albumin"]       # 舊分數用的 5 個變項，改用連續值


def cohort() -> pd.DataFrame:
    d = P2.prep(pd.read_csv(DC / "lr_clean_v2.csv"))
    c = d[(d.dup == 0) & (d.event_type_unknown == 0) & (d.time_bad == 0) & d.ntr_event.notna() & d.milan_in.notna()].copy()
    c["ntr_event"], c["ntr_time"] = c.ntr_event.astype(int), c.ntr_time.clip(lower=0.1)
    return c.reset_index(drop=True)


def cif60(tr, te, feats):
    return P2.at(P2.predict_cif(P2.fit_cr(tr, feats), te, feats), 60)


def forest(tr, te, feats):
    y = Surv.from_arrays(event=(tr.ntr_event == 1).values, time=tr.ntr_time.values)
    return make_pipeline(SimpleImputer(strategy="median"), RandomSurvivalForest(
        n_estimators=300, min_samples_leaf=15, max_features="sqrt", n_jobs=-1, random_state=SEED)).fit(tr[feats], y).predict(te[feats])


def boosting(tr, te, feats):
    y = Surv.from_arrays(event=(tr.ntr_event == 1).values, time=tr.ntr_time.values)
    return make_pipeline(SimpleImputer(strategy="median"), GradientBoostingSurvivalAnalysis(
        n_estimators=200, learning_rate=0.05, max_depth=2, subsample=0.8, random_state=SEED)).fit(tr[feats], y).predict(te[feats])


def predict_all(tr: pd.DataFrame, te: pd.DataFrame) -> dict:
    """每個模型回傳測試病人的風險（越大越危險）。"""
    out = {"舊分數": te.old_score.values.astype(float)}
    for nm, t in (("Milan", tr[tr.milan_in == 1]), ("全部", tr)):
        out[f"舊分數的 5 變項，連續值 Cox｜{nm}"] = cif60(t, te, FS)
        out[f"4 變項 Cox｜{nm}"] = cif60(t, te, F4)
        a = out[f"14 變項 Cox｜{nm}"] = cif60(t, te, FT)
        b = out[f"隨機存活森林｜{nm}"] = forest(t, te, FT)
        g = out[f"梯度提升｜{nm}"] = boosting(t, te, FT)
        out[f"集成（Cox＋森林＋提升）｜{nm}"] = sum(rankdata(v) / len(v) for v in (a, b, g)) / 3
    return out


def cidx(d, r):
    return concordance_index_censored((d.ntr_event == 1).values, d.ntr_time.values, r)[0]


def auc60(ref, d, r):
    s = lambda x: Surv.from_arrays(event=(x.ntr_event == 1).values, time=x.ntr_time.values)  # noqa: E731
    return cumulative_dynamic_auc(s(ref), s(d), r, np.array([60]))[0][0]


def boot_diff(d, a, b, n=1000):
    rng, v = np.random.default_rng(SEED), []
    for _ in range(n):
        i = rng.integers(0, len(d), len(d))
        v.append(cidx(d.iloc[i], a[i]) - cidx(d.iloc[i], b[i]))
    return np.percentile(v, [2.5, 97.5])


def main() -> None:
    c = cohort()
    inm = (c.milan_in == 1).values
    folds = list(RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED).split(c, c.ntr_event + 10 * inm))
    cv, oof = [], {}
    for k, (tr, te) in enumerate(folds):
        dt, dv = c.iloc[tr], c.iloc[te]
        for m, r in predict_all(dt, dv).items():
            s = inm[te]
            cv.append({"m": m, "all": cidx(dv, r), "mil": cidx(dv[s], r[s]), "all5": auc60(dt, dv, r), "mil5": auc60(dt, dv[s], r[s])})
            rank = rankdata(r) / len(r) if m != "舊分數" and "Cox｜" not in m else r
            oof.setdefault(m, np.zeros(len(c)))[te] += rank / 3
        print(f"fold {k + 1}/15", flush=True)
    cv = pd.DataFrame(cv).groupby("m", sort=False).agg(["mean", "std"])
    tr, te = c[c.source == "X"], c[c.source == "Y"].reset_index(drop=True)
    tm = (te.milan_in == 1).values
    tv = predict_all(tr, te)

    n = lambda x: f"{len(x):,} 人、NTR {int((x.ntr_event == 1).sum())}"  # noqa: E731
    md = ["# 去重複後的 NTR 模型比較，以及和舊分數的比較\n",
          f"全部切除 {n(c)}；Milan 內 {n(c[inm])}。時間外測試（2013–2018）：全部 {n(te)}；Milan 內 {n(te[tm])}。\n"]
    score = {}
    for sub, key, mask in (("Milan 內", "mil", tm), ("全部切除", "all", np.ones(len(te), bool))):
        d, o = te[mask].reset_index(drop=True), tv["舊分數"][mask]
        md += [f"## {sub}\n", "| 模型｜訓練範圍 | CV C（±SD） | CV 5 年 AUC | 時間外 C | 時間外 5 年 AUC | 時間外 C 和舊分數的差（95% CI） |", "|---|---|---|---|---|---|"]
        for m, r in tv.items():
            r = r[mask]
            lo, hi = boot_diff(d, r, o) if m != "舊分數" else (0, 0)
            diff = "—" if m == "舊分數" else f"{cidx(d, r) - cidx(d, o):+.3f}（{lo:+.3f} 至 {hi:+.3f}）"
            md.append(f"| {m} | {cv.loc[m, (key, 'mean')]:.3f} ± {cv.loc[m, (key, 'std')]:.3f} | {cv.loc[m, (key + '5', 'mean')]:.3f} | {cidx(d, r):.3f} | {auc60(tr, d, r):.3f} | {diff} |")
            if key == "mil":
                score[m] = (cv.loc[m, (key, "mean")] + cidx(d, r)) / 2
        # 交叉驗證的配對差（OOF）
        mm = inm if key == "mil" else np.ones(len(c), bool)
        dd = c[mm].reset_index(drop=True)
        md.append("\n交叉驗證（3 次平均的 out-of-fold 分數）和舊分數的配對差：\n")
        for m in ("4 變項 Cox｜全部", "14 變項 Cox｜全部", "集成（Cox＋森林＋提升）｜全部"):
            lo, hi = boot_diff(dd, oof[m][mm], oof["舊分數"][mm])
            md.append(f"- {m}：{cidx(dd, oof[m][mm]) - cidx(dd, oof['舊分數'][mm]):+.3f}（{lo:+.3f} 至 {hi:+.3f}）")
        md.append("")
        # 醫師實際給的分數（不是反推）
        a = c[mm & c.old_actual.notna().values].reset_index(drop=True)
        ia = np.where(mm & c.old_actual.notna().values)[0]
        md.append(f"只看有醫師實際分數的病人（{n(a)}）：實際舊分數 C {cidx(a, a.old_actual.values):.3f}、反推舊分數 {cidx(a, a.old_score.values.astype(float)):.3f}、"
                  f"14 變項 Cox {cidx(a, oof['14 變項 Cox｜全部'][ia]):.3f}、集成 {cidx(a, oof['集成（Cox＋森林＋提升）｜全部'][ia]):.3f}")
        lo, hi = boot_diff(a, oof["14 變項 Cox｜全部"][ia], a.old_actual.values.astype(float))
        md.append(f"；14 變項 Cox 比實際舊分數多 {cidx(a, oof['14 變項 Cox｜全部'][ia]) - cidx(a, a.old_actual.values):+.3f}（{lo:+.3f} 至 {hi:+.3f}）。\n")
    md += ["## 選模型（Milan 內，交叉驗證 C 與時間外 C 的平均）\n"] + [f"- {m}：{v:.3f}" for m, v in sorted(score.items(), key=lambda x: -x[1])]
    (ROOT / "outputs" / "model_v2.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    pd.DataFrame({"lr_row": c.lr_row, **{f"oof|{m}": v for m, v in oof.items()}}).to_csv(DC / "risk_v2_lr.csv", index=False, encoding="utf-8-sig")


if __name__ == "__main__":
    main()
