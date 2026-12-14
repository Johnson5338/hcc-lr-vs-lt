"""
03_baseline_p2.py — P2（切除後不可移植復發，NTR）的基準存活模型。

輸入：data_clean/lr_clean.csv
輸出：outputs/baseline_p2.md、outputs/figures/04_*.png、05_*.png

設定
  族群：術前符合 Milan 的切除病人（同 02_eda_lr.py）。
  事件：NTR（首次復發即超出 Milan）。可移植復發與無復發死亡視為競爭事件，
        這一版用 cause-specific 做法（競爭事件當作設限）——這是基準，之後改 Fine–Gray 或競爭風險森林。
  特徵：只用術前可得的臨床、血液與腫瘤負荷變項（不含病理 MVI、不含影像）。
  模型：
    M0 腫瘤負荷＋AFP 的 Cox（類 Metroticket 的簡單參考）
    M1 全部術前臨床特徵的 Cox（ridge）
    M2 Random Survival Forest
  驗證：
    (a) 重複分層 5-fold 交叉驗證（3 次）
    (b) 時間外驗證：用來源 X（較早年代）訓練、來源 Y（較新年代）測試
  指標：Harrell C、Uno C（τ = 60 月）、時間相依 AUC（24、60 月）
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
from sksurv.ensemble import RandomSurvivalForest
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

LABELS = {
    "age": "年齡", "male": "男性", "hbv": "HBsAg 陽性", "hcv": "Anti-HCV 陽性", "log_afp": "log10 AFP",
    "platelet": "血小板", "wbc": "白血球", "nlr": "NLR", "albi": "ALBI 分數", "inr": "INR",
    "log_ast": "log10 AST", "log_alt": "log10 ALT", "icg_r15": "ICG R15", "cp_ge6": "Child-Pugh ≥ 6",
    "multi_tumor": "多顆腫瘤", "size1_cm": "最大腫瘤徑", "log_ttv": "log10 總腫瘤體積",
}
FULL = list(LABELS)
M0_FEATS = ["size1_cm", "multi_tumor", "log_afp"]
BINARY = {"male", "hbv", "hcv", "cp_ge6", "multi_tumor"}


def load() -> pd.DataFrame:
    d = pd.read_csv(ROOT / "data_clean" / "lr_clean.csv")
    c = d[(d.milan_in == 1) & (d.event_type_unknown == 0) & (d.time_bad == 0) & d.ntr_event.notna()].copy()
    c["ntr_event"] = c.ntr_event.astype(int)
    c["ntr_time"] = c.ntr_time.clip(lower=0.1)
    c["multi_tumor"] = (c.n_tumor >= 2).astype(float)
    c["cp_ge6"] = (c.child_pugh >= 6).astype(float).where(c.child_pugh.notna())
    c["log_ast"] = np.log10(c.ast)
    c["log_alt"] = np.log10(c.alt.clip(lower=1))
    return c.reset_index(drop=True)


def surv(df: pd.DataFrame, k: int = 1):
    return Surv.from_arrays(event=(df.ntr_event == k).values, time=df.ntr_time.values)


def make_model(name: str):
    imp = SimpleImputer(strategy="median", add_indicator=False)
    if name == "RSF":
        return make_pipeline(imp, RandomSurvivalForest(n_estimators=400, min_samples_leaf=20, max_features="sqrt",
                                                       n_jobs=-1, random_state=SEED))
    return make_pipeline(imp, StandardScaler(), CoxPHSurvivalAnalysis(alpha=1.0, ties="efron"))


MODELS = {"M0 腫瘤負荷＋AFP（Cox）": ("cox", M0_FEATS),
          "M1 全部臨床特徵（Cox）": ("cox", FULL),
          "M2 全部臨床特徵（RSF）": ("RSF", FULL)}


def evaluate(y_tr, y_te, risk) -> dict:
    out = {"harrell_c": concordance_index_censored(y_te["event"], y_te["time"], risk)[0]}
    try:
        out["uno_c60"] = concordance_index_ipcw(y_tr, y_te, risk, tau=60)[0]
    except ValueError:
        out["uno_c60"] = np.nan
    times = np.array([24, 60])
    times = times[(times < y_te["time"].max()) & (times < y_tr["time"].max())]
    auc, _ = cumulative_dynamic_auc(y_tr, y_te, risk, times)
    for t, a in zip(times, auc):
        out[f"auc{t}"] = a
    return out


def cross_validate(c: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)
    rows, oof = [], pd.Series(np.nan, index=c.index)
    for fold, (tr, te) in enumerate(rskf.split(c, c.ntr_event)):
        y_tr, y_te = surv(c.iloc[tr]), surv(c.iloc[te])
        for name, (kind, feats) in MODELS.items():
            m = make_model(kind).fit(c.iloc[tr][feats], y_tr)
            risk = m.predict(c.iloc[te][feats])
            rows.append({"model": name, "fold": fold, **evaluate(y_tr, y_te, risk)})
            if fold < 5 and name.startswith("M1"):
                oof.iloc[te] = risk  # 第一輪 5 折的 out-of-fold 風險分數
        print(f"  fold {fold + 1}/15 done")
    return pd.DataFrame(rows), oof


def temporal(c: pd.DataFrame) -> pd.DataFrame:
    tr, te = c[c.source == "X"], c[c.source == "Y"]
    y_tr, y_te = surv(tr), surv(te)
    rows = []
    for name, (kind, feats) in MODELS.items():
        m = make_model(kind).fit(tr[feats], y_tr)
        rows.append({"model": name, **evaluate(y_tr, y_te, m.predict(te[feats]))})
    return pd.DataFrame(rows)


def hr_table(c: pd.DataFrame) -> pd.DataFrame:
    """全族群多變項 cause-specific Cox：NTR 與可移植復發的 HR 並列（連續變項以每 1 SD 計）。"""
    X = c[FULL].copy()
    X = X.fillna(X.median())
    for col in FULL:
        if col not in BINARY:
            X[col] = (X[col] - X[col].mean()) / X[col].std()
    res = {}
    for k, nm in [(1, "NTR"), (2, "TR")]:
        df = X.assign(T=c.ntr_time, E=(c.ntr_event == k).astype(int))
        cph = CoxPHFitter(penalizer=0.01).fit(df, "T", "E")
        s = cph.summary
        res[nm] = s[["exp(coef)", "exp(coef) lower 95%", "exp(coef) upper 95%", "p"]]
    return pd.concat(res, axis=1)


def fig_forest(hr: pd.DataFrame) -> None:
    h = hr["NTR"].sort_values("exp(coef)")
    fig, ax = plt.subplots(figsize=(7, 5.6))
    y = np.arange(len(h))
    sig = h["p"] < 0.05
    ax.hlines(y, h["exp(coef) lower 95%"], h["exp(coef) upper 95%"], color=ps.SERIES[0], linewidth=2)
    ax.scatter(h["exp(coef)"], y, s=40, color=np.where(sig, ps.SERIES[0], "white"), edgecolor=ps.SERIES[0],
               linewidth=1.5, zorder=3)
    ax.axvline(1, color=ps.TEXT_2, linewidth=1)
    ax.set_yticks(y)
    ax.set_yticklabels([LABELS[i] for i in h.index])
    ax.set_xscale("log")
    ax.set_xticks([0.5, 0.75, 1, 1.5, 2])
    ax.set_xticklabels(["0.5", "0.75", "1", "1.5", "2"])
    ax.xaxis.set_minor_formatter(plt.NullFormatter())
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Hazard ratio（95% CI；連續變項每 1 SD）")
    ax.set_title("不可移植復發的多變項 Cox（實心點：p < 0.05）", loc="left")
    fig.savefig(FIG / "04_forest_ntr_cox.png")
    plt.close(fig)


def fig_risk_groups(c: pd.DataFrame, oof: pd.Series) -> list[str]:
    """以交叉驗證 out-of-fold 風險分數分三組，畫 NTR 累積發生率。"""
    grp = pd.qcut(oof, 3, labels=["低風險", "中風險", "高風險"])
    fig, ax = plt.subplots(figsize=(7, 4.2))
    rows = []
    ramp = ["#8fbbec", "#3d8ae4", "#1c4f9c"]  # 有序分組：同一色相由淺到深
    for i, g in enumerate(["低風險", "中風險", "高風險"]):
        sub = c[grp == g]
        ajf = AalenJohansenFitter(calculate_variance=False, seed=0).fit(sub.ntr_time, sub.ntr_event, event_of_interest=1)
        cif = ajf.cumulative_density_.iloc[:, 0]
        cif = cif[cif.index <= 120]
        ax.step(cif.index, cif.values * 100, where="post", color=ramp[i], label=f"{g}（n={len(sub)}）")
        at = lambda t: float(cif[cif.index <= t].iloc[-1]) * 100
        ax.annotate(f"{at(120):.0f}%", xy=(120, at(120)), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=9, color=ps.TEXT)
        tr = AalenJohansenFitter(calculate_variance=False, seed=0).fit(sub.ntr_time, sub.ntr_event, event_of_interest=2)
        tcif = tr.cumulative_density_.iloc[:, 0]
        t5 = float(tcif[tcif.index <= 60].iloc[-1]) * 100
        rows.append(f"| {g} | {len(sub)} | {at(24):.1f}% | {at(60):.1f}% | {t5:.1f}% |")
    ax.set_xlim(0, 128)
    ax.set_xticks(range(0, 121, 12))
    ax.set_xlabel("切除後月數")
    ax.set_ylabel("不可移植復發累積發生率 (%)")
    ax.set_title("M1 模型分三組（out-of-fold 預測）的 NTR 累積發生率", loc="left")
    ax.legend(loc="lower right")
    fig.savefig(FIG / "05_ntr_cif_by_risk_group.png")
    plt.close(fig)
    return ["| 風險組 | n | NTR 2 年 | NTR 5 年 | 可移植復發 5 年 |", "|---|---|---|---|---|"] + rows


def fmt(df: pd.DataFrame, by: str | None) -> str:
    cols = ["harrell_c", "uno_c60", "auc24", "auc60"]
    names = ["Harrell C", "Uno C (τ=60)", "AUC 24 月", "AUC 60 月"]
    lines = ["| 模型 | " + " | ".join(names) + " |", "|---|" + "---|" * len(cols)]
    if by:
        g = df.groupby("model", sort=False)[cols]
        mean, sd = g.mean(), g.std()
        for m in mean.index:
            lines.append(f"| {m} | " + " | ".join(f"{mean.loc[m, k]:.3f} ± {sd.loc[m, k]:.3f}" for k in cols) + " |")
    else:
        for _, r in df.iterrows():
            lines.append(f"| {r['model']} | " + " | ".join(f"{r[k]:.3f}" for k in cols) + " |")
    return "\n".join(lines)


def p1_reference(c: pd.DataFrame) -> str:
    """參考：同樣特徵預測「任何復發」（P1）的 CV Harrell C。"""
    c = c.copy()
    c["any"] = c.ntr_event.isin([1, 2])
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)
    cs = []
    for tr, te in rskf.split(c, c.ntr_event):
        y_tr = Surv.from_arrays(c.iloc[tr]["any"].values, c.iloc[tr].ntr_time.values)
        m = make_model("cox").fit(c.iloc[tr][FULL], y_tr)
        cs.append(concordance_index_censored(c.iloc[te]["any"].values, c.iloc[te].ntr_time.values,
                                             m.predict(c.iloc[te][FULL]))[0])
    return f"{np.mean(cs):.3f} ± {np.std(cs, ddof=1):.3f}"


def main() -> None:
    c = load()
    print(f"cohort n={len(c)}, NTR events={int((c.ntr_event == 1).sum())}")
    print("cross-validating…")
    cv, oof = cross_validate(c)
    tv = temporal(c)
    hr = hr_table(c)
    fig_forest(hr)
    groups = fig_risk_groups(c, oof)
    p1 = p1_reference(c)

    md = ["# P2 基準模型：切除後不可移植復發（NTR）\n"]
    md.append(f"族群：術前符合 Milan 的切除病人 n = {len(c)}；NTR 事件 {int((c.ntr_event == 1).sum())}；"
              f"競爭事件（可移植復發 {int((c.ntr_event == 2).sum())}、無復發死亡 {int((c.ntr_event == 3).sum())}）"
              "在這一版視為設限（cause-specific）。\n")
    md.append("特徵：" + "、".join(LABELS.values()) + "。缺值以訓練集中位數補值。\n")
    md.append("## 重複 5-fold 交叉驗證（3 次，平均 ± 標準差）\n")
    md.append(fmt(cv, "model"))
    md.append(f"\n參考：同樣的 Cox 特徵預測「任何復發」（P1）的 Harrell C = {p1}。\n")
    md.append("## 時間外驗證（來源 X 訓練 → 來源 Y 測試）\n")
    md.append(f"訓練 n = {int((c.source == 'X').sum())}，測試 n = {int((c.source == 'Y').sum())}\n")
    md.append(fmt(tv, None))
    md.append("\n## 風險分組（M1，out-of-fold）\n")
    md += groups
    md.append("\n![風險分組](figures/05_ntr_cif_by_risk_group.png)\n")
    md.append("## 多變項 cause-specific Cox：哪些因子預測 NTR，哪些預測可移植復發\n")
    md.append("| 變項 | NTR HR (95% CI) | p | 可移植復發 HR (95% CI) | p |\n|---|---|---|---|---|")
    for v in hr.index:
        a, b = hr.loc[v, "NTR"], hr.loc[v, "TR"]
        md.append(f"| {LABELS[v]} | {a['exp(coef)']:.2f} ({a['exp(coef) lower 95%']:.2f}–{a['exp(coef) upper 95%']:.2f}) | "
                  f"{a['p']:.3f} | {b['exp(coef)']:.2f} ({b['exp(coef) lower 95%']:.2f}–{b['exp(coef) upper 95%']:.2f}) | {b['p']:.3f} |")
    md.append("\n![森林圖](figures/04_forest_ntr_cox.png)\n")
    out = ROOT / "outputs" / "baseline_p2.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
