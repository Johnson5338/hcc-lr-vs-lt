"""
23_benefit_policy.py — 補上課程簡報提出、但之前沒有用資料檢驗的四件事。

  1. 效益曲線（簡報第 14 頁、影片 14:24 的構想圖）
       切除與移植的存活，隨惡性度（預測「如果切除」的 5 年 NTR 機率）怎麼變；兩線的差就是移植效益。
  2. 兩個軸分開看（簡報第 13 頁的 A／B／C 區）
       NTR 風險同時含腫瘤與肝功能。把「腫瘤惡性度」（只用大小、顆數、AFP 的 M0 分數）和「肝功能」（ALBI）
       分開，各自檢驗移植效益是否隨它變大。
  3. Policy value（簡報第 17 頁）
       如果所有人都照某個策略治療，平均存活是多少、要用掉多少個器官。
  4. 效用函數版的規則（簡報第 16 頁進階版）
       移植的存活增益超過器官成本 c 才建議移植；看 c 對應到哪一個 NTR 門檻 θ。

方法
  族群與加權同 06_lr_vs_lt.py（Milan 內、overlap weights）。
  反事實模型：加權 Cox，兩種治療各有自己的基線風險（以治療分層），共變項是 NTR 風險與「治療 × NTR 風險」。
      這等於兩組各配一個模型（T-learner），不必假設兩組的存活曲線形狀相同。
      由它算每個人在兩種治療下的存活，再相減。
  Policy value 用 g-computation（對 overlap 加權後的族群平均）；θ = 20% 另用分層加權 Kaplan–Meier 核對。
  信賴區間：兩組各自重抽樣的 bootstrap（每次重新估計權重與模型）。
  主要時間點是 5 年（簡報的縱軸）；10 年列為次要結果。
  移植組只有 45 人（敏感度分析 76 人），所有結果只能看方向。

輸入：data_clean/lr_clean.csv、lt_clean.csv、p2_scores_lr.csv、p2_scores_lt.csv
輸出：outputs/benefit_policy.md、outputs/figures/18_benefit_curve.png、19_policy_frontier.png
"""
import importlib.util
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from sklearn.model_selection import RepeatedStratifiedKFold

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
DC = ROOT / "data_clean"
FIG = ROOT / "outputs" / "figures"
ps.apply()
SEED = 42
N_BOOT = 500
X0 = 0.17                                   # 風險的置中點（不影響預測）
GRID = np.linspace(0.08, 0.34, 27)          # 畫曲線用的 NTR 風險範圍
FINE = np.linspace(0.05, 0.40, 141)
THETAS = np.round(np.arange(0.08, 0.3501, 0.01), 2)
COSTS = (0.0, 0.05, 0.10)                   # 器官成本：願意為一個器官要求多少存活增益
HZ = (60, 120)                              # 主要、次要時間點（月）
KM_AT = (12, 36, 60, 96, 120)
M0F = ["max_size_cm", "multi_tumor", "log_afp"]
STRATA = ["低", "中", "高"]


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


P2 = load_module("p2", "05_p2_competing.py")
M06 = load_module("lrlt", "06_lr_vs_lt.py")


def build() -> pd.DataFrame:
    """同 06 的 build()，另加只含腫瘤資訊的 M0 分數（切除組為 out-of-fold）。"""
    lr = P2.load_lr()
    s = pd.read_csv(DC / "p2_scores_lr.csv")
    assert (lr.lr_row.values == s.lr_row.values).all()
    lr["ntr60"], lr["ntr_stratum"], lr["trt"] = s.ntr60.values, s.ntr_stratum.values, 0
    m0 = np.full(len(lr), np.nan)
    rskf = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=42)
    for fold, (tr, te) in enumerate(rskf.split(lr, lr.ntr_event)):
        if fold < 5:
            m0[te] = P2.at(P2.predict_cif(P2.fit_cr(lr.iloc[tr], M0F), lr.iloc[te], M0F), 60)
    lr["m0"] = m0
    lt = P2.prep(pd.read_csv(DC / "lt_clean.csv")).merge(pd.read_csv(DC / "p2_scores_lt.csv"), on="lt_no")
    lt["m0"] = P2.at(P2.predict_cif(P2.fit_cr(lr, M0F), lt, M0F), 60)
    lt = lt[(lt.milan_in == 1) & (lt.salvage_lt == 0)].copy()
    lt["trt"] = 1
    d = pd.concat([lr, lt], ignore_index=True)
    d["os_month"] = d.os_month.clip(lower=0.1)
    keep = M06.PS_COVS + ["trt", "ntr60", "ntr_stratum", "m0", "os_month", "death"]
    return d[keep].dropna(subset=["os_month", "death", "op_year"]).reset_index(drop=True)


def km_w(t: np.ndarray, e: np.ndarray, w: np.ndarray, at: float = 60.0) -> float:
    """加權 Kaplan–Meier 在 at 個月的存活。"""
    if len(t) == 0:
        return np.nan
    e = e.astype(bool)
    s = 1.0
    for u in np.unique(t[e & (t <= at)]):
        s *= 1 - w[(t == u) & e].sum() / w[t >= u].sum()
    return s


def frame(d: pd.DataFrame, w: np.ndarray) -> pd.DataFrame:
    x, a = (d.ntr60.values - X0) * 10, d.trt.values.astype(float)
    return pd.DataFrame({"T": d.os_month.values, "E": d.death.values, "arm": a, "x": x, "ax": a * x, "w": w})


def s_fit(d: pd.DataFrame, w: np.ndarray, robust: bool = False, ph: bool = False) -> CoxPHFitter:
    """ph=False：兩組各有自己的基線風險（主要做法）。ph=True：治療當共變項，假設兩組風險成固定比例（僅供對照）。"""
    if ph:
        return CoxPHFitter().fit(frame(d, w), "T", "E", weights_col="w", robust=robust)
    return CoxPHFitter().fit(frame(d, w), "T", "E", weights_col="w", strata=["arm"], robust=robust)


def s_surv(cph: CoxPHFitter, x: np.ndarray, a: int, at: float = 60.0) -> np.ndarray:
    xx = (np.asarray(x, float) - X0) * 10
    new = pd.DataFrame({"arm": float(a), "x": xx, "ax": a * xx})
    return cph.predict_survival_function(new, times=[at])[new.index].values.ravel()


def policy(cph: CoxPHFitter, d: pd.DataFrame, w: np.ndarray, at: float = 60.0) -> dict:
    x = d.ntr60.values
    s0, s1, W = s_surv(cph, x, 0, at), s_surv(cph, x, 1, at), w.sum()
    out = {"all_lr": (w * s0).sum() / W, "all_lt": (w * s1).sum() / W}
    for th in THETAS:
        hi = x >= th
        out[f"v_{th:.2f}"] = (w * np.where(hi, s1, s0)).sum() / W
        out[f"share_{th:.2f}"] = (w * hi).sum() / W
    delta_f = s_surv(cph, FINE, 1, at) - s_surv(cph, FINE, 0, at)
    rising = bool(delta_f[-1] > delta_f[0])
    out["rising"] = float(rising)
    for c in COSTS:                               # 效用函數：增益 ≥ c 才移植
        rec = (s1 - s0) >= c
        out[f"u_share_{c:.2f}"] = (w * rec).sum() / W
        out[f"u_v_{c:.2f}"] = (w * np.where(rec, s1, s0)).sum() / W
        ok = np.where(delta_f >= c)[0]
        out[f"u_theta_{c:.2f}"] = FINE[ok.min()] if (rising and len(ok)) else np.nan
    return out


def stratified(d: pd.DataFrame, w: np.ndarray, th: float = 0.20, at: float = 60.0) -> dict:
    """θ 門檻的分層加權 KM 版 policy value（不靠 Cox 模型）。"""
    t, e, a, hi = d.os_month.values, d.death.values, d.trt.values, d.ntr60.values >= th
    pi = (w * hi).sum() / w.sum()
    S = {(g, k): km_w(t[m & (a == k)], e[m & (a == k)], w[m & (a == k)], at) for g, m in (("hi", hi), ("lo", ~hi)) for k in (0, 1)}
    return {"pi": pi, "all_lr": pi * S["hi", 0] + (1 - pi) * S["lo", 0], "all_lt": pi * S["hi", 1] + (1 - pi) * S["lo", 1],
            "rule": pi * S["hi", 1] + (1 - pi) * S["lo", 0]}


def cells(d: pd.DataFrame, w: np.ndarray, masks: dict, at: float = 60.0) -> dict:
    t, e, a = d.os_month.values, d.death.values, d.trt.values
    return {(g, k): km_w(t[m & (a == k)], e[m & (a == k)], w[m & (a == k)], at) for g, m in masks.items() for k in (0, 1)}


def km_table(d: pd.DataFrame, w: np.ndarray) -> dict:
    t, e, a = d.os_month.values, d.death.values, d.trt.values
    return {(k, h): km_w(t[a == k], e[a == k], w[a == k], h) for k in (0, 1) for h in KM_AT}


def zone_masks(d: pd.DataFrame, cut: float) -> dict:
    good = (d.albi <= -2.60).values
    poor = (d.albi > -2.60).values
    hi = (d.m0 >= cut).values
    return {"A：腫瘤惡性度低、肝功能好": good & ~hi, "C：腫瘤惡性度高、肝功能好": good & hi, "B：肝功能較差（ALBI 2 級以上）": poor}


def snapshot(cph: CoxPHFitter, d: pd.DataFrame, w: np.ndarray, cut: float) -> dict:
    return {"curve": {(a, h): s_surv(cph, GRID, a, h) for a in (0, 1) for h in HZ},
            "policy": {h: policy(cph, d, w, h) for h in HZ}, "strat": {h: stratified(d, w, 0.20, h) for h in HZ},
            "strata": cells(d, w, {g: (d.ntr_stratum == g).values for g in STRATA}),
            "zones": cells(d, w, zone_masks(d, cut)), "km": km_table(d, w)}


def analyze(d: pd.DataFrame, label: str) -> dict:
    w, _ = M06.overlap_weights(d)
    cph = s_fit(d, w, robust=True)
    cut = float(d.loc[d.trt == 0, "m0"].median())
    point = snapshot(cph, d, w, cut)
    rng = np.random.default_rng(SEED)
    boot = []
    arms = [np.where(d.trt == a)[0] for a in (0, 1)]
    for _ in range(N_BOOT):
        b = d.iloc[np.concatenate([rng.choice(ix, len(ix)) for ix in arms])].reset_index(drop=True)
        wb, _ = M06.overlap_weights(b)
        try:
            boot.append(snapshot(s_fit(b, wb), b, wb, cut))
        except Exception:
            continue
    # 兩個軸分開的交互作用（同樣以治療分層）
    z = lambda v: (v - np.nanmean(v)) / np.nanstd(v)  # noqa: E731
    df = pd.DataFrame({"T": d.os_month.values, "E": d.death.values, "arm": d.trt.values.astype(float),
                       "tumor": z(d.m0.values), "liver": z(d.albi.fillna(d.albi.median()).values), "w": w})
    df["arm_x_tumor"], df["arm_x_liver"] = df["arm"] * df["tumor"], df["arm"] * df["liver"]
    two = CoxPHFitter().fit(df, "T", "E", weights_col="w", strata=["arm"], robust=True).summary
    ph = s_fit(d, w, ph=True)                      # 對照：假設等比例風險
    ph_gain = [float(s_surv(ph, [v], 1)[0] - s_surv(ph, [v], 0)[0]) for v in (0.10, 0.20, 0.30)]
    return {"label": label, "d": d, "w": w, "cph": cph, "point": point, "boot": boot, "two": two, "cut": cut, "ph_gain": ph_gain,
            "ph_hr": float(np.exp(ph.params_["arm"])),
            "n": (int((d.trt == 0).sum()), int((d.trt == 1).sum())), "deaths": (int(d[d.trt == 0].death.sum()), int(d[d.trt == 1].death.sum()))}


def ci(v, lo=2.5, hi=97.5) -> tuple[float, float]:
    v = np.asarray(v, float)
    v = v[~np.isnan(v)]
    return tuple(np.percentile(v, [lo, hi])) if len(v) else (np.nan, np.nan)


def gain_ci(r: dict, x: float, h: int = 60) -> tuple[float, float, float]:
    i = int(np.argmin(np.abs(GRID - x)))
    pt = (r["point"]["curve"][1, h][i] - r["point"]["curve"][0, h][i]) * 100
    lo, hi = ci([(b["curve"][1, h][i] - b["curve"][0, h][i]) * 100 for b in r["boot"]])
    return pt, lo, hi


def fmt(pt: float, lo: float, hi: float, nd: int = 0) -> str:
    return f"{pt:+.{nd}f}（{lo:+.{nd}f} 至 {hi:+.{nd}f}）"


def fig_benefit(r: dict) -> None:
    b0 = np.array([b["curve"][0, 60] for b in r["boot"]])
    b1 = np.array([b["curve"][1, 60] for b in r["boot"]])
    p0, p1 = r["point"]["curve"][0, 60], r["point"]["curve"][1, 60]
    d, w = r["d"], r["w"]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.7))
    ax = axes[0]
    for arr, pt, col, name in [(b0, p0, ps.SERIES[0], "切除 LR"), (b1, p1, ps.SERIES[1], "移植 LT")]:
        lo, hi = np.percentile(arr, [2.5, 97.5], axis=0)
        ax.fill_between(GRID * 100, lo * 100, hi * 100, color=col, alpha=0.13, linewidth=0)
        ax.plot(GRID * 100, pt * 100, color=col, label=name)
    for g in STRATA:                                         # 分層加權 KM 的點（不靠模型）
        m = (d.ntr_stratum == g).values
        xm = np.average(d.ntr60.values[m], weights=w[m]) * 100
        for k, col in ((0, ps.SERIES[0]), (1, ps.SERIES[1])):
            ax.scatter([xm], [r["point"]["strata"][g, k] * 100], s=42, color=col, edgecolor="white", linewidth=1, zorder=3)
    xt = d.ntr60.values[d.trt.values == 1] * 100
    ax.plot(xt, np.full(len(xt), 41.5), "|", color=ps.SERIES[1], markersize=9, alpha=0.8)
    ax.set_ylim(40, 101)
    ax.set_xlabel("惡性度：預測「如果切除」的 5 年 NTR 機率 (%)　底部短線：每位移植病人")
    ax.set_ylabel("加權 5 年整體存活 (%)")
    ax.set_title("兩種治療的 5 年存活（線：模型；點：三個風險層的實際值）", loc="left", fontsize=11)
    ax.legend(loc="upper right")
    ax = axes[1]
    delta = (b1 - b0) * 100
    lo, hi = np.percentile(delta, [2.5, 97.5], axis=0)
    ax.fill_between(GRID * 100, lo, hi, color=ps.SERIES[2], alpha=0.15, linewidth=0)
    ax.plot(GRID * 100, (p1 - p0) * 100, color=ps.SERIES[2])
    ax.axhline(0, color=ps.TEXT_2, linewidth=1)
    for g in STRATA:
        m = (d.ntr_stratum == g).values
        xm = np.average(d.ntr60.values[m], weights=w[m]) * 100
        l2, h2 = ci([(b["strata"][g, 1] - b["strata"][g, 0]) * 100 for b in r["boot"]])
        pt = (r["point"]["strata"][g, 1] - r["point"]["strata"][g, 0]) * 100
        ax.errorbar([xm], [pt], yerr=[[pt - l2], [h2 - pt]], fmt="o", color=ps.TEXT, ecolor=ps.TEXT_2, elinewidth=1, markersize=5)
    ax.set_ylim(-50, 50)
    ax.set_xlabel("惡性度：預測「如果切除」的 5 年 NTR 機率 (%)")
    ax.set_ylabel("移植效益：5 年存活差（百分點）")
    ax.set_title("移植減切除（色帶與誤差線為 95% CI）", loc="left", fontsize=11)
    fig.suptitle(f"效益曲線：課程簡報第 14 頁構想圖的資料版（{r['label']}；LR {r['n'][0]}、LT {r['n'][1]}）", x=0.01, ha="left",
                 fontsize=12, fontweight="bold", color=ps.TEXT)
    fig.tight_layout()
    fig.savefig(FIG / "18_benefit_curve.png")
    plt.close(fig)


def fig_frontier(r: dict) -> None:
    p = r["point"]["policy"][60]
    share = np.array([p[f"share_{t:.2f}"] for t in THETAS]) * 100
    val = np.array([p[f"v_{t:.2f}"] for t in THETAS]) * 100
    gain = np.array([[b["policy"][60][f"v_{t:.2f}"] - b["policy"][60]["all_lr"] for t in THETAS] for b in r["boot"]]) * 100
    lo, hi = np.percentile(gain, [2.5, 97.5], axis=0)
    base = p["all_lr"] * 100
    fig, ax = plt.subplots(figsize=(7.4, 4.6))
    ax.fill_between(share, base + lo, base + hi, color=ps.SERIES[1], alpha=0.13, linewidth=0)
    ax.plot(share, val, color=ps.SERIES[1], label="依 NTR 風險由高到低移植（門檻 θ）")
    ax.plot([0, 100], [base, p["all_lt"] * 100], color=ps.TEXT_2, linestyle="--", linewidth=1.2, label="隨機挑人移植")
    ax.scatter([0, 100], [base, p["all_lt"] * 100], color=ps.TEXT, s=28, zorder=3)
    ax.annotate("全部切除", (0, base), xytext=(6, -14), textcoords="offset points", fontsize=9)
    ax.annotate("全部移植", (100, p["all_lt"] * 100), xytext=(-6, -14), textcoords="offset points", fontsize=9, ha="right")
    for t in (0.15, 0.20, 0.25):
        i = int(np.argmin(np.abs(THETAS - t)))
        ax.scatter([share[i]], [val[i]], color=ps.SERIES[1], s=36, zorder=3, edgecolor="white")
        ax.annotate(f"θ = {t:.0%}", (share[i], val[i]), xytext=(4, 8), textcoords="offset points", fontsize=9, color=ps.SERIES[1])
    ax.set_xlim(-2, 102)
    ax.set_xlabel("接受移植的比例 (%)：用掉的器官")
    ax.set_ylabel("所有人的平均 5 年整體存活 (%)")
    ax.set_title("Policy value：同樣數量的器官，給誰比較划算（色帶：與全部切除相比的 95% CI）", loc="left", fontsize=11)
    ax.legend(loc="lower left")
    fig.savefig(FIG / "19_policy_frontier.png")
    plt.close(fig)


def report(r: dict, s: dict) -> list[str]:
    yr = {12: "1 年", 36: "3 年", 60: "5 年", 96: "8 年", 120: "10 年"}
    md = ["# 效益曲線、policy value 與效用函數規則\n",
          "課程簡報提出了三個要用資料檢驗的構想：移植效益隨惡性度變化（第 14 頁）、policy value（第 17 頁）、"
          "以「存活增益 − 器官成本」取代硬門檻（第 16 頁）。這裡用和 `06_lr_vs_lt.py` 相同的族群與加權來做。\n",
          f"- 主分析：{r['label']}，LR {r['n'][0]} 人（死亡 {r['deaths'][0]}）、LT {r['n'][1]} 人（死亡 {r['deaths'][1]}）。",
          f"- 敏感度分析：{s['label']}，LR {s['n'][0]} 人、LT {s['n'][1]} 人（死亡 {s['deaths'][1]}）。",
          "- **移植組很小，以下只能看方向。** 信賴區間來自 bootstrap。\n",
          "## 0. 先看兩組整體的存活曲線\n",
          "| 術後 | 加權存活：LR | LT | 差異（百分點，95% CI） |", "|---|---|---|---|"]
    for h in KM_AT:
        lo, hi = ci([(b["km"][1, h] - b["km"][0, h]) * 100 for b in r["boot"]])
        md.append(f"| {yr[h]} | {r['point']['km'][0, h]:.0%} | {r['point']['km'][1, h]:.0%} | "
                  f"{fmt((r['point']['km'][1, h] - r['point']['km'][0, h]) * 100, lo, hi)} |")
    md += ["\n兩組到 5 年為止幾乎重疊，差距在 5 年之後才出現。所以下面的模型讓兩組各有自己的基線風險，不假設兩條曲線的形狀相同。\n",
           "## 1. 效益曲線：存活隨惡性度的變化\n",
           "由加權 Cox（以治療分層；NTR 風險、治療 × NTR 風險）算出同一位病人在兩種治療下的存活。\n",
           "| 預測 5 年 NTR | 5 年存活：切除 | 移植 | 移植效益（百分點，95% CI） | 敏感度分析的 5 年效益 | 10 年效益（主分析） |", "|---|---|---|---|---|---|"]
    all_in = True
    for x in (0.10, 0.15, 0.20, 0.25, 0.30):
        i = int(np.argmin(np.abs(GRID - x)))
        g5, g5s, g10 = gain_ci(r, x), gain_ci(s, x), gain_ci(r, x, 120)
        all_in &= g5[1] <= 0 <= g5[2]
        md.append(f"| {x:.0%} | {r['point']['curve'][0, 60][i]:.0%} | {r['point']['curve'][1, 60][i]:.0%} | {fmt(*g5)} | {fmt(*g5s)} | {fmt(*g10)} |")
    a, b = r["cph"].summary.loc["ax"], s["cph"].summary.loc["ax"]
    g_lo, g_hi = gain_ci(r, 0.10)[0], gain_ci(r, 0.30)[0]
    sdiff = [(r["point"]["strata"][g, 1] - r["point"]["strata"][g, 0]) * 100 for g in STRATA]
    md += [f"\n斜率的差（NTR 風險每增加 10 個百分點，移植組的風險上升幅度是切除組的幾倍）："
           f"主分析 {a['exp(coef)']:.2f}（{a['exp(coef) lower 95%']:.2f}–{a['exp(coef) upper 95%']:.2f}，p = {a['p']:.2f}）；"
           f"敏感度分析 {b['exp(coef)']:.2f}（{b['exp(coef) lower 95%']:.2f}–{b['exp(coef) upper 95%']:.2f}，p = {b['p']:.2f}）。"
           "小於 1 表示惡性度越高，移植的相對好處越大。\n",
           "![效益曲線](figures/18_benefit_curve.png)\n",
           f"- NTR 風險 10% 時移植效益 {g_lo:+.0f} 個百分點，30% 時 {g_hi:+.0f} 個百分點。"
           + ("低風險時移植沒有比較好、高風險時較好，和構想圖的前半段方向一致。" if g_hi > max(g_lo, 0) else "方向和構想圖不一致。")
           + ("所有信賴區間都包含 0，還不能下結論。" if all_in else ""),
           "- 三個風險層的實際差異（圖上的點，不靠模型）依序是 " + "、".join(f"{v:+.0f}" for v in sdiff)
           + " 個百分點" + ("，不是平滑上升；模型的直線假設只是近似。" if not (sdiff[0] <= sdiff[1] <= sdiff[2]) else "。"),
           f"- 10 年的移植效益比 5 年大（NTR 20% 時 {gain_ci(r, 0.20, 120)[0]:+.0f} 個百分點），因為兩組的差距在 5 年之後才拉開。",
           "- 構想圖的後半段（惡性度極高時效益消失）無法檢驗：Milan 內的病人預測風險很少超過 35%。",
           f"- 如果改用一般的 Cox（治療當共變項，假設兩組風險成固定比例，HR {r['ph_hr']:.2f}），NTR 10%／20%／30% 的 5 年效益會變成 "
           + "、".join(f"{v * 100:+.0f}" for v in r["ph_gain"]) + " 個百分點。那是把 5 年之後才出現的差距攤到前 5 年，會高估，所以不採用。\n",
           "## 2. 兩個軸分開看：腫瘤惡性度與肝功能\n",
           "NTR 風險模型裡最強的因子是 ALBI，所以「高 NTR 風險」同時代表腫瘤較惡性和肝功能較差。"
           "把兩者拆開：腫瘤軸用只含大小、顆數、AFP 的 M0 分數，肝功能軸用 ALBI。\n",
           "| 交互作用（每 1 SD） | 主分析 HR（95% CI） | p | 敏感度分析 HR（95% CI） | p |", "|---|---|---|---|---|"]
    for k, nm in (("arm_x_tumor", "移植 × 腫瘤惡性度"), ("arm_x_liver", "移植 × 肝功能較差（ALBI 較高）")):
        a, b = r["two"].loc[k], s["two"].loc[k]
        md.append(f"| {nm} | {a['exp(coef)']:.2f}（{a['exp(coef) lower 95%']:.2f}–{a['exp(coef) upper 95%']:.2f}） | {a['p']:.2f} | "
                  f"{b['exp(coef)']:.2f}（{b['exp(coef) lower 95%']:.2f}–{b['exp(coef) upper 95%']:.2f}） | {b['p']:.2f} |")
    md += ["\nHR 小於 1 表示該軸越高，移植的相對好處越大。\n",
           f"簡報第 13 頁的區域（腫瘤惡性度以切除組 M0 分數的中位數 {r['cut']:.1%} 分高低；肝功能以 ALBI 1 級為好）：\n",
           "| 區域 | LR / LT 人數 | 加權 5 年 OS：LR | LT | 差異（95% CI） | 敏感度分析的差異 |", "|---|---|---|---|---|---|"]
    zm = zone_masks(r["d"], r["cut"])
    for g, m in zm.items():
        n0, n1 = int((m & (r["d"].trt.values == 0)).sum()), int((m & (r["d"].trt.values == 1)).sum())
        out = []
        for q in (r, s):
            lo, hi = ci([(c["zones"][g, 1] - c["zones"][g, 0]) * 100 for c in q["boot"]])
            out.append(fmt((q["point"]["zones"][g, 1] - q["point"]["zones"][g, 0]) * 100, lo, hi))
        md.append(f"| {g} | {n0} / {n1} | {r['point']['zones'][g, 0]:.0%} | {r['point']['zones'][g, 1]:.0%} | {out[0]} | {out[1]} |")
    zd = {g[0]: (r["point"]["zones"][g, 1] - r["point"]["zones"][g, 0]) * 100 for g in zm}
    md.append("")
    if zd["B"] > 0 and zd["A"] <= 0 and zd["C"] <= 0:
        md += ["- 移植組只在肝功能較差的人（B 區）5 年存活較高，方向和 Vitale 2015「肝功能好時移植反而較差」一致。三區的信賴區間都包含 0。",
               "- 肝功能好的人，不論腫瘤惡性度高低（A、C 區），目前都看不到移植的好處。C 區是構想中最該移植的一群，資料還沒有支持這一點。"]
    else:
        md.append("- 三區的差異方向見上表；信賴區間都很寬。")
    md.append("- Milan 內只靠大小、顆數、AFP，腫瘤惡性度的範圍很窄；要檢驗 C 區，需要更好的惡性度指標（例如 MVI）。每區只有十幾位移植病人。\n")
    # policy value
    p = r["point"]["policy"][60]

    def bcol(key, h=60):
        return np.array([b["policy"][h][key] for b in r["boot"]])
    md += ["## 3. Policy value：照某個策略治療，平均 5 年存活是多少\n",
           "對象是 overlap 加權後的族群（兩種治療都有人做的那類病人）。臺灣目前的做法接近「全部切除」。\n",
           "| 策略 | 接受移植的比例 | 平均 5 年 OS | 比全部切除多（百分點，95% CI） |", "|---|---|---|---|"]

    def row(name, share, key):
        lo, hi = ci((bcol(key) - bcol("all_lr")) * 100)
        return f"| {name} | {share:.0%} | {p[key]:.1%} | {fmt((p[key] - p['all_lr']) * 100, lo, hi, 1)} |"
    md.append(f"| 全部切除 | 0% | {p['all_lr']:.1%} | — |")
    for t in (0.25, 0.20, 0.15):
        md.append(row(f"NTR 風險 ≥ {t:.0%} 才移植", p[f"share_{t:.2f}"], f"v_{t:.2f}"))
    md.append(row("全部移植", 1.0, "all_lt"))
    st = r["point"]["strat"][60]
    bs = lambda k, h=60: np.array([b["strat"][h][k] for b in r["boot"]])  # noqa: E731
    lo, hi = ci((bs("rule") - bs("all_lr")) * 100)
    lo2, hi2 = ci((bs("rule") - bs("all_lt")) * 100)
    p10, st10 = r["point"]["policy"][120], r["point"]["strat"][120]
    lo3, hi3 = ci((bcol("v_0.20", 120) - bcol("all_lr", 120)) * 100)
    lo4, hi4 = ci((bcol("all_lt", 120) - bcol("all_lr", 120)) * 100)
    md += [f"\n不靠 Cox 模型的核對（θ = 20%，分層加權 Kaplan–Meier）：全部切除 {st['all_lr']:.1%}、全部移植 {st['all_lt']:.1%}、"
           f"依規則 {st['rule']:.1%}（移植 {st['pi']:.0%} 的人）。依規則比全部切除多 {fmt((st['rule'] - st['all_lr']) * 100, lo, hi, 1)}個百分點，"
           f"比全部移植多 {fmt((st['rule'] - st['all_lt']) * 100, lo2, hi2, 1)}。"
           + ("兩種算法都是規則略高於全部切除，幅度不同，信賴區間都包含 0。" if (st["rule"] > st["all_lr"] and p["v_0.20"] > p["all_lr"] and lo < 0) else "") + "\n",
           f"10 年（次要）：全部切除 {p10['all_lr']:.1%}；全部移植 {p10['all_lt']:.1%}，多 {fmt((p10['all_lt'] - p10['all_lr']) * 100, lo4, hi4, 1)}；"
           f"θ = 20% 的規則 {p10['v_0.20']:.1%}，多 {fmt((p10['v_0.20'] - p10['all_lr']) * 100, lo3, hi3, 1)}。"
           f"分層 KM 核對依序是 {st10['all_lr']:.1%}、{st10['all_lt']:.1%}、{st10['rule']:.1%}。"
           + (f"看 10 年時移植越多平均存活越高，但用掉的器官也越多；θ = 20% 的規則用 {p10['share_0.20']:.0%} 的器官，"
              f"拿到全部移植 {(p10['v_0.20'] - p10['all_lr']) / (p10['all_lt'] - p10['all_lr']):.0%} 的增益。"
              if p10["all_lt"] > p10["v_0.20"] > p10["all_lr"] else "") + "\n",
           "![Policy value](figures/19_policy_frontier.png)\n",
           "圖中的曲線若高於虛線，代表同樣數量的器官，優先給 NTR 風險高的人，換到的存活比隨機分配多。\n",
           "## 4. 效用函數版的規則：增益要超過器官成本才移植\n",
           "規則：預期 5 年存活增益（移植 − 切除）≥ c 才建議移植。c 是願意為一個器官要求的最低增益，屬於價值判斷。\n",
           "| 器官成本 c | 對應的 NTR 門檻 θ（95% CI） | 建議移植的比例 | 平均 5 年 OS |", "|---|---|---|---|"]
    rising = bcol("rising") == 1
    for c in COSTS:
        th = p[f"u_theta_{c:.2f}"]
        bt = bcol(f"u_theta_{c:.2f}")
        ok = rising & ~np.isnan(bt)
        lo, hi = ci(bt[ok])
        tht = "沒有人達到" if np.isnan(th) else f"{th:.0%}（{lo:.0%} 至 {hi:.0%}）"
        md.append(f"| {c * 100:.0f} 個百分點 | {tht} | {p[f'u_share_{c:.2f}']:.0%} | {p[f'u_v_{c:.2f}']:.1%} |")
    th0 = p["u_theta_0.00"]
    if not np.isnan(th0):
        md.append(f"\nc = 0（只要移植不比切除差就移植）對應的門檻是 {th0:.0%}"
                  + ("，和先前憑臨床判斷設定的 θ = 20% 接近。" if abs(th0 - 0.20) <= 0.03 else "。"))
    md += [f"\n{rising.mean():.0%} 的重抽樣中，效益隨 NTR 風險上升（其餘是下降，這時無法定義門檻）；"
           "上表的區間只算有門檻的那些重抽樣，實際的不確定性比區間顯示的更大。"
           "目前的資料還不足以把器官成本換算成確定的 θ。流程已經寫好，移植組資料增加後重跑即可。\n",
           "## 限制\n",
           "- 觀察性資料；overlap 加權只能平衡有測量到的術前變項。",
           f"- 移植組 {r['n'][1]} 人、死亡 {r['deaths'][1]} 人；效益曲線假設惡性度的影響是線性的，沒有能力檢驗「先升後降」的形狀。",
           "- Policy value 的對象是 overlap 族群，不是全部切除病人。",
           "- NTR 風險分數當作已知，它本身的不確定性沒有計入信賴區間。",
           "- NTR 風險模型對新年代病人的絕對風險偏高（見 `p2_more.md` 的校準測試），θ 的絕對數值需要重新校準後才能用於臨床。"]
    return md


def main() -> None:
    d_all = build()
    main_d = d_all[(d_all.op_year >= M06.ERA[0]) & (d_all.op_year < M06.ERA[1])].reset_index(drop=True)
    print(f"main LR {int((main_d.trt == 0).sum())} LT {int((main_d.trt == 1).sum())}; all LR {int((d_all.trt == 0).sum())} LT {int((d_all.trt == 1).sum())}")
    r = analyze(main_d, f"{M06.ERA[0]}–{M06.ERA[1] - 1} 年手術")
    s = analyze(d_all, "全部年份")
    fig_benefit(r)
    fig_frontier(r)
    md = report(r, s)
    (ROOT / "outputs" / "benefit_policy.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"bootstrap kept: main {len(r['boot'])}, sensitivity {len(s['boot'])} of {N_BOOT}")


if __name__ == "__main__":
    main()
