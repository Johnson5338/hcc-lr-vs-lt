"""
21_model_headroom.py — 只用現有的術前臨床資料，換更強的模型或加衍生特徵，P1、P2 的區辨力還能提升多少？

比較（同一組重複分層 5-fold × 3 切分；cause-specific，競爭事件當設限）：
  Cox        目前報告用的（ridge α = 100，17 個術前變項）
  Cox+       加上衍生特徵：APRI、FIB-4、AST/ALT、白蛋白與膽紅素（分開）、up-to-7、腫瘤總徑、顆數、
             AFP ≥ 200、單核球比例
  RSF        Random Survival Forest（同 Cox+ 特徵）
  GB         Gradient Boosting 存活模型（同 Cox+ 特徵）
  集成       Cox+、RSF、GB 三者風險排名的平均
另做時間外驗證：來源 X（2000–2012）訓練 → 來源 Y（2013–2018）測試。

輸入：data_clean/lr_clean.csv
輸出：outputs/model_headroom.md
"""
import importlib.util
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.impute import SimpleImputer
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sksurv.ensemble import GradientBoostingSurvivalAnalysis, RandomSurvivalForest
from sksurv.linear_model import CoxPHSurvivalAnalysis
from sksurv.metrics import concordance_index_censored, cumulative_dynamic_auc
from sksurv.util import Surv

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
SEED = 42

BASE = ["age", "male", "hbv", "hcv", "log_afp", "platelet", "wbc", "nlr", "albi", "inr", "cp_ge6",
        "multi_tumor", "max_size_cm", "log_ttv", "log_ast", "log_alt", "icg_r15"]
EXTRA = ["log_apri", "log_fib4", "ast_alt", "albumin", "bilirubin", "up_to_7", "sum_size_cm", "n_tumor",
         "afp_ge200", "mono_pct"]
PLUS = BASE + EXTRA


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def add_features(c: pd.DataFrame) -> pd.DataFrame:
    c = c.copy()
    c["multi_tumor"] = (c.n_tumor >= 2).astype(float)
    c["cp_ge6"] = (c.child_pugh >= 6).astype(float).where(c.child_pugh.notna())
    c["log_ast"] = np.log10(c.ast)
    c["log_alt"] = np.log10(c.alt.clip(lower=1))
    plt_ = c.platelet.where(c.platelet > 0)
    c["log_apri"] = np.log10((c.ast / 40) / plt_ * 100)
    c["log_fib4"] = np.log10(c.age * c.ast / (plt_ * np.sqrt(c.alt.clip(lower=1))))
    c["ast_alt"] = c.ast / c.alt.clip(lower=1)
    c["afp_ge200"] = (c.afp >= 200).astype(float).where(c.afp.notna())
    return c


def cohorts() -> dict:
    p2 = load_module("p2", "05_p2_competing.py").load_lr()
    p1 = load_module("p1", "08_p1_recurrence.py").load()
    return {name: (add_features(c).reset_index(drop=True), t, e)
            for name, c, t, e in [("P2 不可移植復發", p2, "ntr_time", "ntr_event"), ("P1 任何復發", p1, "t", "ev")]}


def models() -> dict:
    imp = lambda: SimpleImputer(strategy="median")
    return {
        "Cox（目前）": (BASE, lambda: make_pipeline(imp(), StandardScaler(), CoxPHSurvivalAnalysis(alpha=100))),
        "Cox＋衍生特徵": (PLUS, lambda: make_pipeline(imp(), StandardScaler(), CoxPHSurvivalAnalysis(alpha=100))),
        "RSF": (PLUS, lambda: make_pipeline(imp(), RandomSurvivalForest(
            n_estimators=500, min_samples_leaf=15, max_features="sqrt", n_jobs=-1, random_state=SEED))),
        "Gradient Boosting": (PLUS, lambda: make_pipeline(imp(), GradientBoostingSurvivalAnalysis(
            n_estimators=300, learning_rate=0.05, max_depth=2, subsample=0.8, random_state=SEED))),
    }


def scores(y_tr, t, e, risk) -> tuple:
    c = concordance_index_censored(e, t, risk)[0]
    auc, _ = cumulative_dynamic_auc(y_tr, Surv.from_arrays(event=e, time=t), risk, np.array([24, 60]))
    return c, auc[0], auc[1]


def run(c: pd.DataFrame, tcol: str, ecol: str, splits) -> tuple[pd.DataFrame, dict]:
    ms = models()
    rows = []
    for fold, (tr, te) in enumerate(splits):
        dtr, dte = c.iloc[tr], c.iloc[te]
        y_tr = Surv.from_arrays(event=(dtr[ecol] == 1).values, time=dtr[tcol].values)
        t, e = dte[tcol].values, (dte[ecol] == 1).values
        preds = {}
        for name, (feats, make) in ms.items():
            preds[name] = make().fit(dtr[feats], y_tr).predict(dte[feats])
            rows.append({"model": name, "fold": fold, **dict(zip(["c", "auc24", "auc60"], scores(y_tr, t, e, preds[name])))})
        ens = np.mean([rankdata(preds[k]) for k in ("Cox＋衍生特徵", "RSF", "Gradient Boosting")], axis=0)
        rows.append({"model": "集成（Cox＋、RSF、GB）", "fold": fold, **dict(zip(["c", "auc24", "auc60"], scores(y_tr, t, e, ens)))})
    cv = pd.DataFrame(rows)
    # 時間外驗證
    tr, te = c[c.source == "X"], c[c.source == "Y"]
    y_tr = Surv.from_arrays(event=(tr[ecol] == 1).values, time=tr[tcol].values)
    t, e = te[tcol].values, (te[ecol] == 1).values
    temporal, preds = {}, {}
    for name, (feats, make) in ms.items():
        preds[name] = make().fit(tr[feats], y_tr).predict(te[feats])
        temporal[name] = scores(y_tr, t, e, preds[name])
    ens = np.mean([rankdata(preds[k]) for k in ("Cox＋衍生特徵", "RSF", "Gradient Boosting")], axis=0)
    temporal["集成（Cox＋、RSF、GB）"] = scores(y_tr, t, e, ens)
    return cv, temporal


def main() -> None:
    t0 = time.time()
    md = ["# 只用現有臨床資料，模型還能進步多少？\n",
          "同一組重複分層 5-fold × 3 切分比較各模型（cause-specific，C 為 Harrell C，AUC 為時間相依 AUC）。"
          "「比 Cox 好的折數」是 15 折中，該模型 C 高於目前 Cox 的折數。\n"]
    for name, (c, tcol, ecol) in cohorts().items():
        splits = list(RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED).split(c, c[ecol]))
        cv, temporal = run(c, tcol, ecol, splits)
        base = cv[cv.model == "Cox（目前）"].set_index("fold").c
        md += [f"## {name}（n = {len(c)}，事件 {int((c[ecol] == 1).sum())}）\n",
               "| 模型 | CV C（平均 ± SD） | 與目前 Cox 的差 | 比 Cox 好的折數 | CV AUC 24 月 | CV AUC 60 月 | 時間外 C | 時間外 AUC 60 月 |",
               "|---|---|---|---|---|---|---|---|"]
        for m, g in cv.groupby("model", sort=False):
            g = g.set_index("fold")
            diff = g.c - base
            md.append(f"| {m} | {g.c.mean():.3f} ± {g.c.std():.3f} | {diff.mean():+.3f} | {int((diff > 0).sum())}/15 | "
                      f"{g.auc24.mean():.3f} | {g.auc60.mean():.3f} | {temporal[m][0]:.3f} | {temporal[m][2]:.3f} |")
        md.append("")
        print(f"{name} done ({(time.time() - t0) / 60:.1f} min)", flush=True)
    out = ROOT / "outputs" / "model_headroom.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
