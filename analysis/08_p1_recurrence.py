"""
08_p1_recurrence.py — P1：切除後任何復發（不分是否超出 Milan）。

輸入：data_clean/lr_clean.csv
輸出：outputs/p1_recurrence.md、outputs/figures/15_p1_cif_by_risk.png、16_p1_early_vs_late.png、
      data_clean/p1_scores_lr.csv

族群：術前符合 Milan 的切除病人。和 P2 不同，「復發但不知是否超出 Milan」的 119 人也能用，因為 P1 不需要知道復發型態。
事件：1 = 復發；2 = 無復發死亡（競爭事件）；0 = 設限。
模型：兩個 cause-specific Cox（ridge α = 100，同 P2）組合成復發累積發生率（CIF）。
  M0 腫瘤大小＋顆數＋AFP；M1 全部術前臨床特徵。
驗證：重複分層 5-fold（3 次）、時間外驗證（來源 X → Y，bootstrap 95% CI）、十分位校準。
早期 vs 晚期復發（landmark）：
  早期 = 術後 24 個月內復發（24 個月時設限）；
  晚期 = 24 個月時仍存活且未復發者，之後的復發。
  分別做多變項 cause-specific Cox，檢驗簡報「早期反映腫瘤、晚期反映病肝」的假設。
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import AalenJohansenFitter, CoxPHFitter
from sklearn.impute import SimpleImputer
from sklearn.model_selection import RepeatedStratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sksurv.linear_model import CoxPHSurvivalAnalysis
from sksurv.metrics import concordance_index_censored, concordance_index_ipcw, cumulative_dynamic_auc
from sksurv.util import Surv

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "outputs" / "figures"
ps.apply()
SEED = 42
ALPHA = 100
GRID = np.arange(0.5, 120.01, 0.5)
LABELS = {"age": "年齡", "male": "男性", "hbv": "HBsAg 陽性", "hcv": "Anti-HCV 陽性", "log_afp": "log10 AFP",
          "platelet": "血小板", "wbc": "白血球", "nlr": "NLR", "albi": "ALBI 分數", "inr": "INR", "cp_ge6": "Child-Pugh ≥ 6",
          "multi_tumor": "多顆腫瘤", "max_size_cm": "最大腫瘤徑", "log_ttv": "log10 總腫瘤體積",
          "log_ast": "log10 AST", "log_alt": "log10 ALT", "icg_r15": "ICG R15"}
FULL = list(LABELS)
MODELS = {"M0 腫瘤負荷＋AFP": ["max_size_cm", "multi_tumor", "log_afp"], "M1 全部臨床特徵": FULL}
BINARY = {"male", "hbv", "hcv", "cp_ge6", "multi_tumor"}


def load() -> pd.DataFrame:
    d = pd.read_csv(ROOT / "data_clean" / "lr_clean.csv")
    d["lr_row"] = d.index
    c = d[(d.milan_in == 1) & (d.time_bad == 0) & d.recur.notna()].copy()
    c["ev"] = np.select([c.recur == 1, c.death == 1], [1, 2], default=0)
    c["t"] = c.dfs_month.clip(lower=0.1)
    c["multi_tumor"] = (c.n_tumor >= 2).astype(float)
    c["cp_ge6"] = (c.child_pugh >= 6).astype(float).where(c.child_pugh.notna())
    c["log_ast"] = np.log10(c.ast)
    c["log_alt"] = np.log10(c.alt.clip(lower=1))
    return c.reset_index(drop=True)


def cox():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), CoxPHSurvivalAnalysis(alpha=ALPHA, ties="efron"))


def fit_cr(df, feats):
    return {k: cox().fit(df[feats], Surv.from_arrays(event=(df.ev == k).values, time=df.t.values)) for k in (1, 2)}


def cum_hazard(pipe, X):
    sf = pipe[-1]._baseline_model.cum_baseline_hazard_
    idx = np.searchsorted(sf.x, GRID, side="right") - 1
    h0 = np.where(idx >= 0, sf.y[np.clip(idx, 0, None)], 0.0)
    return np.exp(pipe.predict(X))[:, None] * h0[None, :]


def predict_cif(models, X, feats):
    H = {k: cum_hazard(m, X[feats]) for k, m in models.items()}
    total = H[1] + H[2]
    s_prev = np.exp(-np.hstack([np.zeros((len(X), 1)), total[:, :-1]]))
    d1 = np.diff(np.hstack([np.zeros((len(X), 1)), H[1]]), axis=1)
    return np.cumsum(s_prev * d1, axis=1)


def at(cif, t):
    return cif[:, np.searchsorted(GRID, t)]


def aj(df, t, k=1, time="t", ev="ev"):
    a = AalenJohansenFitter(calculate_variance=False, seed=0).fit(df[time], df[ev], event_of_interest=k)
    s = a.cumulative_density_.iloc[:, 0]
    s = s[s.index <= t]
    return float(s.iloc[-1]) if len(s) else 0.0


def metrics(y_tr, df_te, risk):
    y_te = Surv.from_arrays(event=(df_te.ev == 1).values, time=df_te.t.values)
    out = {"harrell_c": concordance_index_censored(y_te["event"], y_te["time"], risk)[0]}
    try:
        out["uno_c60"] = concordance_index_ipcw(y_tr, y_te, risk, tau=60)[0]
    except ValueError:
        out["uno_c60"] = np.nan
    auc, _ = cumulative_dynamic_auc(y_tr, y_te, risk, np.array([24, 60]))
    out["auc24"], out["auc60"] = auc
    return out


def cross_validate(c):
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)
    rows, oof = [], np.full((len(c), len(GRID)), np.nan)
    for fold, (tr, te) in enumerate(rskf.split(c, c.ev)):
        dtr, dte = c.iloc[tr], c.iloc[te]
        y_tr = Surv.from_arrays(event=(dtr.ev == 1).values, time=dtr.t.values)
        for name, feats in MODELS.items():
            cif = predict_cif(fit_cr(dtr, feats), dte, feats)
            rows.append({"model": name, **metrics(y_tr, dte, at(cif, 60))})
            if fold < 5 and name.startswith("M1"):
                oof[te] = cif
    return pd.DataFrame(rows), oof


def temporal(c, n_boot=500):
    tr, te = c[c.source == "X"], c[c.source == "Y"].reset_index(drop=True)
    y_tr = Surv.from_arrays(event=(tr.ev == 1).values, time=tr.t.values)
    rng = np.random.default_rng(SEED)
    boots = [rng.integers(0, len(te), len(te)) for _ in range(n_boot)]
    rows, calib, preds = [], [], {}
    for name, feats in MODELS.items():
        cif = predict_cif(fit_cr(tr, feats), te, feats)
        r = at(cif, 60)
        preds[name] = (at(cif, 24), r)
        point = metrics(y_tr, te, r)
        bs = pd.DataFrame([metrics(y_tr, te.iloc[b], r[b]) for b in boots])
        rows.append({"model": name, **{k: (v, *bs[k].quantile([0.025, 0.975]).values) for k, v in point.items()}})
        calib.append(f"| {name} | {at(cif, 24).mean():.1%} | {aj(te, 24):.1%} | {r.mean():.1%} | {aj(te, 60):.1%} |")
    return pd.DataFrame(rows), calib, te, preds


def calibration(c, oof):
    rows = []
    for t in (24, 60):
        p = at(oof, t)
        g = pd.qcut(p, 10, labels=False, duplicates="drop")
        pred = [p[g == k].mean() for k in np.unique(g)]
        obs = [aj(c[g == k], t) for k in np.unique(g)]
        rows.append(f"| {t // 12} 年 | {p.mean():.1%} | {aj(c, t):.1%} | {np.polyfit(pred, obs, 1)[0]:.2f} | "
                    f"{min(pred):.0%}–{max(pred):.0%} | {min(obs):.0%}–{max(obs):.0%} |")
    return ["| 時間點 | 平均預測 | 觀察 | 校準斜率（十分位） | 十分位預測範圍 | 十分位觀察範圍 |", "|---|---|---|---|---|---|"] + rows


def fig_risk(c, oof):
    p = at(oof, 60)
    grp = pd.qcut(p, 3, labels=["低", "中", "高"])
    ramp = ["#8fbbec", "#3d8ae4", "#1c4f9c"]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    rows = []
    for i, g in enumerate(["低", "中", "高"]):
        sub = c[grp == g]
        a = AalenJohansenFitter(calculate_variance=False, seed=0).fit(sub.t, sub.ev, event_of_interest=1)
        cif = a.cumulative_density_.iloc[:, 0]
        cif = cif[cif.index <= 120]
        ax.step(cif.index, cif.values * 100, where="post", color=ramp[i], label=f"{g}風險（n={len(sub)}）")
        v = float(cif.iloc[-1]) * 100
        ax.annotate(f"{v:.0f}%", xy=(120, v), xytext=(4, 0), textcoords="offset points", va="center", fontsize=9,
                    color=ps.TEXT)
        known = sub[sub.event_type_unknown == 0]
        ntr_share = ((known.ntr_event == 1).sum() / max((known.ntr_event.isin([1, 2])).sum(), 1))
        rows.append(f"| {g} | {len(sub)} | {aj(sub, 24):.0%} | {aj(sub, 60):.0%} | {aj(sub, 120):.0%} | {ntr_share:.0%} |")
    ax.set_xlim(0, 128)
    ax.set_ylim(0, 100)
    ax.set_xticks(range(0, 121, 12))
    ax.set_xlabel("切除後月數")
    ax.set_ylabel("任何復發累積發生率 (%)")
    ax.set_title("P1：M1 模型分三組（out-of-fold）的復發累積發生率", loc="left")
    ax.legend(loc="lower right")
    fig.savefig(FIG / "15_p1_cif_by_risk.png")
    plt.close(fig)
    return ["| 風險組 | n | 2 年復發 | 5 年復發 | 10 年復發 | 復發中屬於 NTR 的比例 |", "|---|---|---|---|---|---|"] + rows


def early_late(c):
    X = c[FULL].copy().fillna(c[FULL].median())
    for col in FULL:
        if col not in BINARY:
            X[col] = (X[col] - X[col].mean()) / X[col].std()
    early = X.assign(T=c.t.clip(upper=24), E=((c.ev == 1) & (c.t <= 24)).astype(int))
    alive = (c.t > 24).values
    late = X[alive].assign(T=c.t[alive] - 24, E=(c.ev[alive] == 1).astype(int))
    res = {}
    for nm, df in [("早期（≤ 24 月）", early), ("晚期（> 24 月）", late)]:
        s = CoxPHFitter(penalizer=0.01).fit(df, "T", "E").summary
        res[nm] = s[["exp(coef)", "exp(coef) lower 95%", "exp(coef) upper 95%", "p"]]
    n = (int(early.E.sum()), int(late.E.sum()), int(alive.sum()))
    return pd.concat(res, axis=1), n


def fig_early_late(hr):
    names = list(hr.columns.levels[0])
    order = hr[names[0]]["exp(coef)"].sort_values().index
    fig, ax = plt.subplots(figsize=(7.5, 6))
    y = np.arange(len(order))
    for j, (nm, off, col) in enumerate([(names[0], 0.17, ps.SERIES[0]), (names[1], -0.17, ps.SERIES[1])]):
        h = hr[nm].loc[order]
        sig = h["p"] < 0.05
        ax.hlines(y + off, h["exp(coef) lower 95%"], h["exp(coef) upper 95%"], color=col, linewidth=2)
        ax.scatter(h["exp(coef)"], y + off, s=36, color=np.where(sig, col, "white"), edgecolor=col, linewidth=1.5,
                   zorder=3, label=nm)
    ax.axvline(1, color=ps.TEXT_2, linewidth=1)
    ax.set_yticks(y)
    ax.set_yticklabels([LABELS[i] for i in order])
    ax.set_xscale("log")
    ax.set_xticks([0.5, 0.75, 1, 1.5, 2])
    ax.set_xticklabels(["0.5", "0.75", "1", "1.5", "2"])
    ax.xaxis.set_minor_formatter(plt.NullFormatter())
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Hazard ratio（95% CI；連續變項每 1 SD）")
    ax.set_title("早期與晚期復發的預測因子（實心點：p < 0.05）", loc="left")
    ax.legend(loc="lower right")
    fig.savefig(FIG / "16_p1_early_vs_late.png")
    plt.close(fig)


def main():
    c = load()
    print(f"P1 cohort n={len(c)}, recur={int((c.ev == 1).sum())}")
    cv, oof = cross_validate(c)
    tv, calib_t, te, preds = temporal(c)
    calib = calibration(c, oof)
    groups = fig_risk(c, oof)
    hr, (n_early, n_late, n_alive24) = early_late(c)
    fig_early_late(hr)
    pd.DataFrame({"lr_row": c.lr_row, "rec24": at(oof, 24), "rec60": at(oof, 60)}).to_csv(
        ROOT / "data_clean" / "p1_scores_lr.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame({"lr_row": te.lr_row, **{f"{k.split()[0]}_rec{t}": v[i] for k, v in preds.items()
                                          for i, t in enumerate((24, 60))}}).to_csv(
        ROOT / "data_clean" / "p1_temporal_test_pred.csv", index=False, encoding="utf-8-sig")

    cols = ["harrell_c", "uno_c60", "auc24", "auc60"]
    head = "| 模型 | Harrell C | Uno C (τ=60) | AUC 24 月 | AUC 60 月 |\n|---|---|---|---|---|"
    g = cv.groupby("model", sort=False)[cols]
    mean, sd = g.mean(), g.std()
    md = ["# P1：切除後任何復發\n",
          f"族群：術前符合 Milan 的切除病人 n = {len(c)}（比 P2 多 {int(c.event_type_unknown.sum())} 位「復發型態不明」的病人）。"
          f"復發 {int((c.ev == 1).sum())}、無復發死亡 {int((c.ev == 2).sum())}、設限 {int((c.ev == 0).sum())}。"
          f"5 年累積復發率 {aj(c, 60):.1%}，10 年 {aj(c, 120):.1%}（Aalen–Johansen，死亡為競爭事件）。\n",
          "## 區辨力：重複 5-fold 交叉驗證（3 次）\n", head]
    md += [f"| {m} | " + " | ".join(f"{mean.loc[m, k]:.3f} ± {sd.loc[m, k]:.3f}" for k in cols) + " |" for m in mean.index]
    md.append(f"\n## 時間外驗證（來源 X 2000–2012 訓練 → 來源 Y 2013–2018 測試 n = {len(te)}；括號為 bootstrap 95% CI）\n")
    md.append(head)
    for _, r in tv.iterrows():
        md.append(f"| {r['model']} | " + " | ".join(f"{r[k][0]:.3f} ({r[k][1]:.2f}–{r[k][2]:.2f})" for k in cols) + " |")
    md.append("\n時間外校準（整體）：\n\n| 模型 | 預測 2 年 | 觀察 2 年 | 預測 5 年 | 觀察 5 年 |\n|---|---|---|---|---|")
    md += calib_t
    md.append("\n## 校準（M1，out-of-fold）\n")
    md += calib
    md.append("\n## 風險分組（M1，out-of-fold，三分位）\n")
    md += groups
    md.append("\n「復發中屬於 NTR 的比例」只計算復發型態已知的人。\n")
    md.append("![P1 風險分組](figures/15_p1_cif_by_risk.png)\n")
    md.append(f"## 早期與晚期復發的預測因子（landmark 24 個月）\n\n早期復發 {n_early} 件；"
              f"24 個月時仍存活且未復發 {n_alive24} 人，之後晚期復發 {n_late} 件。\n")
    md.append("| 變項 | 早期 HR (95% CI) | p | 晚期 HR (95% CI) | p |\n|---|---|---|---|---|")
    e, l = hr.columns.levels[0]
    for v in hr.index:
        a, b = hr.loc[v, e], hr.loc[v, l]
        md.append(f"| {LABELS[v]} | {a['exp(coef)']:.2f} ({a['exp(coef) lower 95%']:.2f}–{a['exp(coef) upper 95%']:.2f}) | "
                  f"{a['p']:.3f} | {b['exp(coef)']:.2f} ({b['exp(coef) lower 95%']:.2f}–{b['exp(coef) upper 95%']:.2f}) | {b['p']:.3f} |")
    md.append("\n![早期 vs 晚期](figures/16_p1_early_vs_late.png)\n")
    out = ROOT / "outputs" / "p1_recurrence.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
