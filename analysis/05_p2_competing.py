"""
05_p2_competing.py — P2（切除後不可移植復發，NTR）改成競爭風險的絕對風險模型，做校準與 decision curve，
並產生之後兩階段分析要用的風險分數（切除組 out-of-fold、移植組由全切除組模型預測）。

輸入：data_clean/lr_clean.csv、data_clean/lt_clean.csv
輸出：outputs/p2_competing.md、outputs/figures/06_*.png、07_*.png、
      data_clean/p2_scores_lr.csv、data_clean/p2_scores_lt.csv

方法
  三個 cause-specific Cox（NTR、可移植復發、無復發死亡；ridge α = 100），組合成 NTR 累積發生率（CIF）：
      CIF_NTR(t | x) = Σ_{s ≤ t} S(s− | x) · dH_NTR(s | x)，S = exp(−H_NTR − H_TR − H_death)
  這樣算出的 5 年 NTR 機率已經扣掉「先發生可移植復發或死亡」的人，不會高估。
  特徵：
    MT  可轉移模型：只用移植組也有的術前變項（不含 ICG R15、AST、ALT），之後套到移植組
    M1  全部術前臨床特徵（含 ICG R15、AST、ALT），只能用在切除組
    M0  腫瘤負荷＋AFP
  驗證：重複分層 5-fold（3 次）、時間外驗證（來源 X 2000–2012 訓練 → 來源 Y 2013–2018 測試，bootstrap 95% CI）。
  校準：out-of-fold 預測的 2 年與 5 年 NTR 機率分十組，對照 Aalen–Johansen 觀察值。
  Decision curve：「預測 5 年 NTR ≥ 閾值就建議移植」的淨效益，和「全部移植」「全部切除」比較。
"""
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import AalenJohansenFitter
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
GRID = np.arange(0.5, 120.01, 0.5)

FEATS_T = ["age", "male", "hbv", "hcv", "log_afp", "platelet", "wbc", "nlr", "albi", "inr", "cp_ge6",
           "multi_tumor", "max_size_cm", "log_ttv"]
MODELS = {"M0 腫瘤負荷＋AFP": ["max_size_cm", "multi_tumor", "log_afp"],
          "MT 可轉移臨床模型（移植組也有的變項）": FEATS_T,
          "M1 全部臨床特徵（含 ICG、AST、ALT）": FEATS_T + ["log_ast", "log_alt", "icg_r15"]}
MT = list(MODELS)[1]


def prep(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    d["multi_tumor"] = (d.n_tumor >= 2).astype(float).where(d.n_tumor.notna())
    d["cp_ge6"] = (d.child_pugh >= 6).astype(float).where(d.child_pugh.notna())
    if "ast" in d:
        d["log_ast"] = np.log10(d.ast)
        d["log_alt"] = np.log10(d.alt.clip(lower=1))
    return d


def load_lr() -> pd.DataFrame:
    d = pd.read_csv(ROOT / "data_clean" / "lr_clean.csv")
    d["lr_row"] = d.index
    c = d[(d.milan_in == 1) & (d.event_type_unknown == 0) & (d.time_bad == 0) & d.ntr_event.notna()].copy()
    c["ntr_event"] = c.ntr_event.astype(int)
    c["ntr_time"] = c.ntr_time.clip(lower=0.1)
    return prep(c).reset_index(drop=True)


ALPHA = 100  # ridge 強度：α = 1 時校準斜率只有 0.6（預測過度分散），α = 100 時約 0.9，C-index 不變


def cox():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), CoxPHSurvivalAnalysis(alpha=ALPHA, ties="efron"))


def fit_cr(df: pd.DataFrame, feats: list[str]) -> dict:
    """每個原因一個 cause-specific Cox。"""
    return {k: cox().fit(df[feats], Surv.from_arrays(event=(df.ntr_event == k).values, time=df.ntr_time.values))
            for k in (1, 2, 3)}


def cum_hazard(pipe, X: pd.DataFrame) -> np.ndarray:
    sf = pipe[-1]._baseline_model.cum_baseline_hazard_
    idx = np.searchsorted(sf.x, GRID, side="right") - 1
    h0 = np.where(idx >= 0, sf.y[np.clip(idx, 0, None)], 0.0)
    return np.exp(pipe.predict(X))[:, None] * h0[None, :]


def predict_cif(models: dict, X: pd.DataFrame, feats: list[str]) -> np.ndarray:
    """回傳 n × len(GRID) 的 NTR 累積發生率。"""
    H = {k: cum_hazard(m, X[feats]) for k, m in models.items()}
    total = H[1] + H[2] + H[3]
    s_prev = np.exp(-np.hstack([np.zeros((len(X), 1)), total[:, :-1]]))
    d1 = np.diff(np.hstack([np.zeros((len(X), 1)), H[1]]), axis=1)
    return np.cumsum(s_prev * d1, axis=1)


def at(cif: np.ndarray, t: float) -> np.ndarray:
    return cif[:, np.searchsorted(GRID, t)]


def metrics(y_tr, df_te: pd.DataFrame, risk: np.ndarray) -> dict:
    y_te = Surv.from_arrays(event=(df_te.ntr_event == 1).values, time=df_te.ntr_time.values)
    out = {"harrell_c": concordance_index_censored(y_te["event"], y_te["time"], risk)[0]}
    try:
        out["uno_c60"] = concordance_index_ipcw(y_tr, y_te, risk, tau=60)[0]
    except ValueError:
        out["uno_c60"] = np.nan
    auc, _ = cumulative_dynamic_auc(y_tr, y_te, risk, np.array([24, 60]))
    out["auc24"], out["auc60"] = auc
    return out


def aj(df: pd.DataFrame, t: float, k: int = 1) -> float:
    a = AalenJohansenFitter(calculate_variance=False, seed=0).fit(df.ntr_time, df.ntr_event, event_of_interest=k)
    s = a.cumulative_density_.iloc[:, 0]
    s = s[s.index <= t]
    return float(s.iloc[-1]) if len(s) else 0.0


def cross_validate(c: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray]:
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)
    rows, oof = [], np.full((len(c), len(GRID)), np.nan)
    for fold, (tr, te) in enumerate(rskf.split(c, c.ntr_event)):
        dtr, dte = c.iloc[tr], c.iloc[te]
        y_tr = Surv.from_arrays(event=(dtr.ntr_event == 1).values, time=dtr.ntr_time.values)
        for name, feats in MODELS.items():
            cif = predict_cif(fit_cr(dtr, feats), dte, feats)
            rows.append({"model": name, "fold": fold, **metrics(y_tr, dte, at(cif, 60))})
            if fold < 5 and name == MT:
                oof[te] = cif
        print(f"  fold {fold + 1}/15")
    return pd.DataFrame(rows), oof


def temporal(c: pd.DataFrame, n_boot: int = 500) -> tuple[pd.DataFrame, list[str]]:
    tr, te = c[c.source == "X"], c[c.source == "Y"].reset_index(drop=True)
    y_tr = Surv.from_arrays(event=(tr.ntr_event == 1).values, time=tr.ntr_time.values)
    rng = np.random.default_rng(SEED)
    boots = [rng.integers(0, len(te), len(te)) for _ in range(n_boot)]
    rows, calib = [], []
    for name, feats in MODELS.items():
        cif = predict_cif(fit_cr(tr, feats), te, feats)
        r = at(cif, 60)
        point = metrics(y_tr, te, r)
        bs = []
        for b in boots:
            try:
                bs.append(metrics(y_tr, te.iloc[b], r[b]))
            except ValueError:
                pass
        bs = pd.DataFrame(bs)
        rows.append({"model": name, **{k: (v, *bs[k].quantile([0.025, 0.975]).values) for k, v in point.items()}})
        calib.append(f"| {name} | {at(cif, 24).mean():.1%} | {aj(te, 24):.1%} | {r.mean():.1%} | {aj(te, 60):.1%} |")
    return pd.DataFrame(rows), calib


def fig_calibration(c: pd.DataFrame, oof: np.ndarray) -> list[str]:
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 4.4))
    rows = []
    for ax, t in zip(axes, (24, 60)):
        p = at(oof, t)
        g = pd.qcut(p, 10, labels=False, duplicates="drop")
        pred, obs, lo, hi = [], [], [], []
        for k in np.unique(g):
            sub = c[g == k]
            a = AalenJohansenFitter(seed=0).fit(sub.ntr_time, sub.ntr_event, event_of_interest=1)
            s, ci = a.cumulative_density_.iloc[:, 0], a.confidence_interval_
            j = s.index[s.index <= t][-1]
            pred.append(p[g == k].mean())
            obs.append(s.loc[j])
            lo.append(ci.loc[j].iloc[0])
            hi.append(ci.loc[j].iloc[1])
        pred, obs = np.array(pred) * 100, np.array(obs) * 100
        lim = max(pred.max(), np.nanmax(np.array(hi) * 100)) * 1.1
        ax.plot([0, lim], [0, lim], color=ps.TEXT_2, linewidth=1, linestyle="--")
        ax.errorbar(pred, obs, yerr=[obs - np.array(lo) * 100, np.array(hi) * 100 - obs], fmt="o",
                    color=ps.SERIES[0], ecolor=ps.SERIES[0], elinewidth=1, capsize=0, markersize=6)
        ax.set_xlim(0, lim)
        ax.set_ylim(0, lim)
        ax.set_aspect("equal")
        ax.set_xlabel(f"預測 {t // 12} 年 NTR 機率 (%)")
        ax.set_ylabel(f"觀察 {t // 12} 年 NTR (%)")
        ax.set_title(f"{t // 12} 年（十分位）", loc="left")
        slope = np.polyfit(pred, obs, 1)[0]
        rows.append(f"| {t // 12} 年 | {p.mean():.1%} | {aj(c, t):.1%} | {slope:.2f} |")
    fig.suptitle("MT 模型校準（out-of-fold，誤差線為 Aalen–Johansen 95% CI）", x=0.01, ha="left",
                 fontsize=12, fontweight="bold", color=ps.TEXT)
    fig.tight_layout()
    fig.savefig(FIG / "06_p2_calibration.png")
    plt.close(fig)
    return ["| 時間點 | 平均預測 | 觀察（Aalen–Johansen） | 校準斜率（十分位） |", "|---|---|---|---|"] + rows


def fig_dca(c: pd.DataFrame, oof: np.ndarray) -> list[str]:
    p = at(oof, 60)
    pts = np.arange(0.05, 0.41, 0.01)
    obs_all = aj(c, 60)
    nb_model, nb_all = [], []
    for pt in pts:
        hi = p >= pt
        w = pt / (1 - pt)
        if hi.sum() == 0:
            nb_model.append(0.0)
        else:
            o = aj(c[hi], 60)
            nb_model.append(hi.mean() * (o - (1 - o) * w))
        nb_all.append(obs_all - (1 - obs_all) * w)
    nb_model, nb_all = np.array(nb_model) * 100, np.array(nb_all) * 100
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.plot(pts * 100, nb_model, color=ps.SERIES[0], label="依 MT 模型：預測 5 年 NTR ≥ 閾值才建議移植")
    ax.plot(pts * 100, nb_all, color=ps.SERIES[1], label="全部建議移植")
    ax.axhline(0, color=ps.TEXT_2, linewidth=1.5, label="全部切除")
    ax.set_ylim(-2, max(nb_model.max(), nb_all.max()) * 1.25)
    ax.set_xlabel("閾值 θ：5 年 NTR 機率 (%)")
    ax.set_ylabel("淨效益（每 100 人）")
    ax.set_title("Decision curve：以 5 年 NTR 預測決定是否優先移植", loc="left")
    ax.legend(loc="upper right")
    fig.savefig(FIG / "07_p2_decision_curve.png")
    plt.close(fig)
    rows = []
    for pt in (0.10, 0.15, 0.20, 0.25, 0.30):
        i = int(np.argmin(np.abs(pts - pt)))
        rows.append(f"| {pt:.0%} | {(p >= pt).mean():.0%} | {nb_model[i]:.2f} | {nb_all[i]:.2f} |")
    return ["| 閾值 θ | 建議移植比例 | 模型淨效益 | 全部移植淨效益 |", "|---|---|---|---|"] + rows


def main() -> None:
    c = load_lr()
    print(f"LR cohort n={len(c)}; NTR {int((c.ntr_event == 1).sum())}")
    cv, oof = cross_validate(c)
    tv, calib_t = temporal(c)
    calib = fig_calibration(c, oof)
    dca = fig_dca(c, oof)

    # ---- 風險分數輸出：切除組用 out-of-fold；移植組用全切除組模型 ----
    full = fit_cr(c, FEATS_T)
    lt = prep(pd.read_csv(ROOT / "data_clean" / "lt_clean.csv"))
    cif_lt = predict_cif(full, lt, FEATS_T)
    cuts = list(np.quantile(at(oof, 60), [1 / 3, 2 / 3]))
    lab = ["低", "中", "高"]
    lr_out = pd.DataFrame({"lr_row": c.lr_row, "ntr24": at(oof, 24), "ntr60": at(oof, 60)})
    lt_out = pd.DataFrame({"lt_no": lt.lt_no, "ntr24": at(cif_lt, 24), "ntr60": at(cif_lt, 60)})
    for o in (lr_out, lt_out):
        o["ntr_stratum"] = pd.cut(o.ntr60, [-np.inf, *cuts, np.inf], labels=lab)
    lr_out.to_csv(ROOT / "data_clean" / "p2_scores_lr.csv", index=False, encoding="utf-8-sig")
    lt_out.to_csv(ROOT / "data_clean" / "p2_scores_lt.csv", index=False, encoding="utf-8-sig")
    (ROOT / "data_clean" / "p2_cutoffs.json").write_text(json.dumps({"ntr60_tertiles": cuts}), encoding="utf-8")
    coefs = pd.Series(full[1][-1].coef_, index=FEATS_T)

    # ---- 報告 ----
    cols = ["harrell_c", "uno_c60", "auc24", "auc60"]
    head = "| 模型 | Harrell C | Uno C (τ=60) | AUC 24 月 | AUC 60 月 |\n|---|---|---|---|---|"
    g = cv.groupby("model", sort=False)[cols]
    mean, sd = g.mean(), g.std()
    md = ["# P2 競爭風險模型：切除後 5 年不可移植復發（NTR）的絕對風險\n",
          f"族群：術前符合 Milan 的切除病人 n = {len(c)}（NTR {int((c.ntr_event == 1).sum())}、"
          f"可移植復發 {int((c.ntr_event == 2).sum())}、無復發死亡 {int((c.ntr_event == 3).sum())}）。"
          "三個 cause-specific Cox（ridge α = 100）組合成 NTR 累積發生率，輸出的是「5 年內發生 NTR 的機率」。"
          "α 是在同一份資料上以校準斜率挑的（α = 1 時斜率 0.6），所以校準結果略偏樂觀。\n",
          "## 區辨力：重複 5-fold 交叉驗證（3 次，平均 ± 標準差）\n", head]
    md += [f"| {m} | " + " | ".join(f"{mean.loc[m, k]:.3f} ± {sd.loc[m, k]:.3f}" for k in cols) + " |" for m in mean.index]
    md.append("\nMT 拿掉 ICG R15、AST、ALT 後區辨力幾乎沒有下降，所以可以用同一個模型替移植組病人估計「如果當初切除」的 NTR 風險。\n")
    md.append(f"## 時間外驗證（來源 X 2000–2012 訓練 n = {int((c.source == 'X').sum())} → "
              f"來源 Y 2013–2018 測試 n = {int((c.source == 'Y').sum())}；括號為 bootstrap 95% CI）\n")
    md.append(head)
    for _, r in tv.iterrows():
        md.append(f"| {r['model']} | " + " | ".join(f"{r[k][0]:.3f} ({r[k][1]:.2f}–{r[k][2]:.2f})" for k in cols) + " |")
    md.append("\n**和醫師基準比較的設定：** 臨床醫師的方法也應該在同一個測試集（來源 Y）、同一個結局（NTR）、"
              "同一個時間點（24 或 60 個月）算 AUC，並附 bootstrap CI。只有在這個條件下，82% 和 80% 才能直接比較。\n")
    md.append("時間外校準（整體）：\n\n| 模型 | 預測 2 年 | 觀察 2 年 | 預測 5 年 | 觀察 5 年 |\n|---|---|---|---|---|")
    md += calib_t
    md.append("\n## 校準（MT，out-of-fold）\n")
    md += calib
    md.append("\n![校準](figures/06_p2_calibration.png)\n")
    md.append("## Decision curve（MT，out-of-fold，5 年）\n")
    md.append("「治療」= 優先移植以避免 NTR；閾值 θ 代表願意為避免一次 NTR 付出多少器官成本"
              "（θ = 20% 等於願意用 4 個不必要的移植換 1 次避免的 NTR）。\n")
    md += dca
    md.append("\n![Decision curve](figures/07_p2_decision_curve.png)\n")
    md.append(f"## 風險分層（給兩階段分析用）\n\n以 out-of-fold 5 年 NTR 機率的三分位切點："
              f"低 < {cuts[0]:.1%} ≤ 中 < {cuts[1]:.1%} ≤ 高。移植組用同一組切點分層。\n")
    md.append("MT 的 NTR cause-specific Cox 係數（標準化後，每 1 SD）：" +
              "、".join(f"{k} {np.exp(v):.2f}" for k, v in coefs.sort_values(ascending=False).items()) + "\n")
    out = ROOT / "outputs" / "p2_competing.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
