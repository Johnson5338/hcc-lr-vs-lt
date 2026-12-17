"""
28_course_numbers.py — 完整版課程簡報需要的圖與數字，全部改用修訂版資料（去重複的切除組、新移植檔）。

  1. 把去重複後的切除組、新移植組放進 revised/，重跑 02（探索性分析）、03（NTR 因子）、08（任何復發）、09（P3、P4 替代分析）。
     輸出在 revised/outputs/，不覆蓋 outputs/ 裡的第一版報告。
  2. 用最後採用的模型（4 變項競爭風險 Cox，全部切除病人訓練）計算：
     校準與重新校準、decision curve、風險分組圖、兩組術前條件的平衡、人數流程、決策流程的人數、移植策略的平均存活（policy value）。

輸入：24、25、26 的輸出；影像病人臨床資料 去辨識化.xlsx（09 使用）
輸出：revised/、outputs/course_numbers.json、outputs/figures/23–25
"""
import contextlib
import importlib.util
import io
import json
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import AalenJohansenFitter
from scipy.optimize import brentq

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
NEW, DC, FIG = ROOT / "revised", ROOT / "data_clean", ROOT / "outputs" / "figures"
ps.apply()
SEED, N_BOOT = 42, 2000
RAMP = ["#9dbce0", "#4a86d8", "#a31f37"]


def load(name, file):
    s = importlib.util.spec_from_file_location(name, HERE / file)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


A = load("groups", "26_groups_v2.py")
V, L, P2 = A.V, A.L, A.P2
N: dict = {}


# ------------------------------------------------------------------ 1. 重跑
def rerun() -> None:
    (NEW / "data_clean").mkdir(parents=True, exist_ok=True)
    (NEW / "outputs" / "figures").mkdir(parents=True, exist_ok=True)
    lr = pd.read_csv(DC / "lr_clean_v2.csv")
    lr[lr.dup == 0].drop(columns=["dup", "lr_row"]).to_csv(NEW / "data_clean" / "lr_clean.csv", index=False, encoding="utf-8-sig")
    lt = pd.read_csv(DC / "lt_clean_v2.csv")
    s, a = lt.max_size_cm + lt.n_tumor, lt.afp                             # Metroticket 2.0（Mazzaferro 2018），同 04_clean_lt.py
    ok = np.select([a < 200, a < 400, a < 1000], [s <= 7, s <= 5, s <= 4], default=False)
    lt["metroticket_in"] = np.where(s.notna() & a.notna(), ok.astype(float), np.nan)
    raw = pd.read_excel(ROOT / "HCC_transplant_deidentified.xlsx")
    raw.columns = [str(c).strip() for c in raw.columns]
    lobe = raw.set_index("No.")["Lobe"].astype(str).str.strip().str.lower()
    lt["graft"] = lt.lt_no.map(lobe).map({"r": "活體右葉", "l": "活體左葉", "whole": "大愛全肝"})
    lt[lt.os_month.notna() & lt.death.notna()].to_csv(NEW / "data_clean" / "lt_clean.csv", index=False, encoding="utf-8-sig")
    for f in ("02_eda_lr.py", "03_baseline_p2.py", "08_p1_recurrence.py", "09_p3_p4_proxy.py"):
        src = (HERE / f).read_text(encoding="utf-8")
        old = "ROOT = Path(__file__).resolve().parents[1]"
        assert src.count(old) == 1, f
        src = src.replace(old, f"ROOT = Path({str(NEW)!r})")
        src = src.replace('ROOT / "影像病人臨床資料 去辨識化.xlsx"', f'Path({str(ROOT)!r}) / "影像病人臨床資料 去辨識化.xlsx"')
        src = src.replace('sys.stdout.reconfigure(encoding="utf-8")', "")
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(src, str(HERE / f), "exec"), {"__name__": "__main__", "__file__": str(HERE / f)})  # noqa: S102 — 只執行本專案的程式
        print("重跑完成：", f)


# ------------------------------------------------------------------ 2. 最後模型
def fast_cif(t, ev, at: float = 60.0) -> float:
    """NTR 的累積發生率（Aalen–Johansen），用在 bootstrap；點估計仍用 lifelines。"""
    t, ev = np.asarray(t, float), np.asarray(ev)
    u, inv = np.unique(t, return_inverse=True)
    d1, d = np.bincount(inv, ev == 1, len(u)), np.bincount(inv, ev > 0, len(u))
    n = len(t) - np.concatenate([[0], np.cumsum(np.bincount(inv, minlength=len(u)))[:-1]])
    s = np.concatenate([[1.0], np.cumprod(1 - d / n)[:-1]])
    return float((s * d1 / n)[u <= at].sum())



def flow(c: pd.DataFrame, m: pd.DataFrame) -> None:
    lr, lt = pd.read_csv(DC / "lr_clean_v2.csv"), pd.read_csv(DC / "lt_clean_v2.csv")
    u = lr[lr.dup == 0]
    mil = u[u.milan_in == 1]
    p1 = mil[(mil.time_bad == 0) & mil.recur.notna()]
    cm = c[c.milan_in == 1]
    N["lr_flow"] = dict(raw=len(lr), dup=int(lr.dup.sum()), unique=len(u), beyond=int((u.milan_in == 0).sum()), unk=int(u.milan_in.isna().sum()), milan=len(mil),
                        p1=len(p1), p1_bad=len(mil) - len(p1), p2=len(cm), p2_unknown=len(p1) - len(cm), compare=int((m.trt == 0).sum()),
                        fu_median=round(float(cm.os_month.median()), 1))
    N["events"] = {k: int((cm.ntr_event == i).sum()) for k, i in (("ntr", 1), ("tr", 2), ("death", 3), ("cens", 0))}
    N["model_n"] = dict(all=len(c), ntr_all=int((c.ntr_event == 1).sum()), milan=len(cm),
                        train_x=int((c.source == "X").sum()), test_y_milan=int(((cm.source == "Y")).sum()))
    known = lt[lt.milan_in.notna()]
    steps = [("raw", lt), ("known", known), ("milan", known[known.milan_in == 1])]
    t = steps[-1][1]
    steps.append(("no_resection", t[t.salvage_lt == 0]))
    t = steps[-1][1]
    steps.append(("child_a", t[(t.child_pugh <= 6) & t.os_month.notna() & t.death.notna()]))
    t = steps[-1][1]
    steps.append(("era", t[(t.op_year >= 2005) & (t.op_year < 2019)]))
    N["lt_flow"] = {k: len(x) for k, x in steps}
    N["lt_years"] = [int(lt.op_year.min()), int(lt.op_year.max())]
    assert N["lt_flow"]["era"] == int((m.trt == 1).sum())


def balance(m: pd.DataFrame) -> None:
    w, _ = L.overlap_weights(m)
    rows = {}
    for k in L.PS_COVS:
        a, b = m[m.trt == 0][k], m[m.trt == 1][k]
        rows[k] = dict(lr=float(a.mean()), lt=float(b.mean()), smd=float(L.smd(m, None, k)), smd_w=float(L.smd(m, w, k)))
    N["balance"] = rows


def groups_of(x: pd.DataFrame, cuts) -> np.ndarray:
    return np.digitize(x.risk, cuts)


def calibration(c: pd.DataFrame) -> None:
    """左：交叉驗證（五等分）。右：2000–2012 訓練、2013–2015 重新校準、2016–2018 驗證。"""
    mil = c[c.milan_in == 1].reset_index(drop=True)
    q = np.asarray(pd.qcut(mil.risk, 5, labels=False))
    pts = []
    rng = np.random.default_rng(SEED)
    for k in range(5):
        s = mil[q == k].reset_index(drop=True)
        T, E = s.ntr_time.values, s.ntr_event.values
        assert abs(fast_cif(T, E) - P2.aj(s, 60)) < 0.003
        b = [fast_cif(T[i], E[i]) for i in (rng.integers(0, len(s), len(s)) for _ in range(N_BOOT))]
        pts.append((float(s.risk.mean()), P2.aj(s, 60), *np.percentile(b, [2.5, 97.5])))
    N["cal_cv"] = dict(pred=float(mil.risk.mean()), obs=P2.aj(mil, 60), n=len(mil), points=[[float(v) for v in p] for p in pts])

    tr, y = c[c.source == "X"], c[(c.source == "Y") & (c.milan_in == 1)].reset_index(drop=True)
    py = V.cif60(tr, y, V.F4)
    N["cal_tv"] = dict(n=len(y), ntr=int((y.ntr_event == 1).sum()), pred=float(py.mean()), obs=P2.aj(y, 60))
    e, late = (y.op_year < 2016).values, (y.op_year >= 2016).values
    target = P2.aj(y[e], 60)
    delta = brentq(lambda d: np.mean(1 - (1 - py[e]) ** np.exp(d)) - target, -5, 5)
    before, after, yl = py[late], 1 - (1 - py[late]) ** np.exp(delta), y[late].reset_index(drop=True)
    obs = P2.aj(yl, 60)
    rb = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(yl), len(yl))
        o = fast_cif(yl.ntr_time.values[i], yl.ntr_event.values[i])
        rb.append((before[i].mean() / o, after[i].mean() / o))
    ci = np.percentile(np.array(rb), [2.5, 97.5], axis=0)
    g = np.asarray(pd.qcut(before, 3, labels=False))
    N["recal"] = dict(n_early=int(e.sum()), n_late=int(late.sum()), ntr_late=int((yl.ntr_event == 1).sum()), obs=obs, before=float(before.mean()), after=float(after.mean()),
                      ratio_before=float(before.mean() / obs), ratio_after=float(after.mean() / obs), ci_before=ci[:, 0].tolist(), ci_after=ci[:, 1].tolist(),
                      tert=[dict(obs=P2.aj(yl[g == k], 60), before=float(before[g == k].mean()), after=float(after[g == k].mean()), n=int((g == k).sum())) for k in range(3)])

    fig, ax = plt.subplots(1, 2, figsize=(11.5, 4.4))
    p = np.array(pts) * 100
    ax[0].plot([5, 40], [5, 40], color=ps.TEXT_2, lw=1, ls="--")
    ax[0].errorbar(p[:, 0], p[:, 1], yerr=[p[:, 1] - p[:, 2], p[:, 3] - p[:, 1]], fmt="o", ms=8, color=ps.SERIES[0], lw=2, capsize=0)
    ax[0].set(xlim=(8, 36), ylim=(0, 40), xlabel="預測的 5 年 NTR 機率 (%)", ylabel="實際的 5 年 NTR (%)")
    ax[0].set_title(f"交叉驗證：依預測風險分五組（{len(mil):,} 人）", loc="left")
    ax[0].text(34.5, 30.5, "虛線：完全準確", fontsize=10, color=ps.TEXT_2, ha="right", va="top")
    x = np.arange(3)
    r = N["recal"]["tert"]
    for k, (key, col, lab) in enumerate((("obs", "#191919", "實際"), ("before", "#bdb7b8", "校準前的預測"), ("after", "#a31f37", "校準後的預測"))):
        v = [t[key] * 100 for t in r]
        b = ax[1].bar(x + (k - 1) * 0.27, v, 0.25, color=col, label=lab)
        ax[1].bar_label(b, [f"{i:.0f}%" for i in v], fontsize=10, padding=2)
    ax[1].set_xticks(x, ["低風險", "中風險", "高風險"])
    ax[1].set(ylabel="5 年 NTR (%)", ylim=(0, max(t["before"] for t in r) * 125))
    ax[1].set_title(f"新年代：2016–2018 年的 {len(yl)} 人", loc="left")
    ax[1].grid(axis="x", visible=False)
    ax[1].set_axisbelow(True)
    ax[1].legend(loc="upper left")
    fig.tight_layout(w_pad=3)
    fig.savefig(FIG / "23_calibration_v2.png")
    plt.close(fig)


def decision_curve(c: pd.DataFrame) -> None:
    m = c[c.milan_in == 1].reset_index(drop=True)
    th, o = np.arange(0.05, 0.36, 0.01), P2.aj(m, 60)

    def nb(mask, t):
        if mask.sum() == 0:
            return 0.0
        v = P2.aj(m[mask], 60)
        return mask.mean() * (v - (1 - v) * t / (1 - t)) * 100
    mod = np.array([nb((m.risk >= t).values, t) for t in th])
    old = np.array([nb((m.old_score >= 4).values, t) for t in th])
    al = np.array([(o - (1 - o) * t / (1 - t)) * 100 for t in th])
    best = th[mod > np.maximum(np.maximum(al, old), 0) + 0.2]              # 比其他三種做法每 100 人至少多 0.2 的門檻範圍
    N["dca"] = dict(lo=float(best.min()) if len(best) else None, hi=float(best.max()) if len(best) else None,
                    at20=dict(model=float(mod[np.argmin(abs(th - .20))]), old=float(old[np.argmin(abs(th - .20))]), all=float(al[np.argmin(abs(th - .20))]),
                              share=float((m.risk >= .20).mean()), share_old=float((m.old_score >= 4).mean())))
    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    ax.plot(th * 100, mod, color="#a31f37", label="依 4 變項模型")
    ax.plot(th * 100, old, color=ps.TEXT_2, label="依舊分數（≥ 4 分）")
    ax.plot(th * 100, al, color=ps.SERIES[1], label="全部移植")
    ax.axhline(0, color=ps.SERIES[0], label="全部切除")
    ax.set(ylim=(-3, max(mod.max(), al.max()) * 1.1), xlabel="門檻：5 年 NTR 機率 (%)", ylabel="淨效益（每 100 人）")
    ax.set_title("Decision curve：淨效益越高越好", loc="left")
    ax.legend(loc="upper right")
    fig.savefig(FIG / "24_decision_curve_v2.png")
    plt.close(fig)


def fig_groups(c: pd.DataFrame, cuts) -> None:
    m = c[c.milan_in == 1]
    g = groups_of(m, cuts)
    fig, ax = plt.subplots(figsize=(7, 4.6))
    out = []
    for i, n in enumerate(("低", "中", "高")):
        s = m[g == i]
        a = AalenJohansenFitter(calculate_variance=False, seed=0).fit(s.ntr_time, s.ntr_event, event_of_interest=1).cumulative_density_.iloc[:, 0]
        a = a[a.index <= 120] * 100
        v = P2.aj(s, 60)
        ax.step(a.index, a, where="post", color=RAMP[i], lw=2.6)
        ax.annotate(f"{n}風險 {v:.0%}", (60, v * 100), xytext=(0, 9), textcoords="offset points", ha="center", color=RAMP[i] if i else "#5f86b5", fontsize=12, fontweight="bold")
        out.append(dict(n=len(s), ntr5=v, os5=A.stat_os(s), os10=A.stat_os(s, 120)))
    ax.set(xlim=(0, 121), ylim=(0, 35), xticks=range(0, 121, 24), xlabel="切除後月數", ylabel="不可移植復發累積發生率 (%)")
    ax.set_title("4 變項模型分三組（交叉驗證預測），標示 5 年數值", loc="left")
    fig.savefig(FIG / "25_risk_groups_final.png")
    plt.close(fig)
    N["groups"] = out
    N["cuts"] = [float(x) for x in cuts]


def policy(m: pd.DataFrame, cuts) -> None:
    """所有人都照同一個策略治療時的平均存活（overlap 加權的族群）；每個策略把人分成移植、切除兩群。"""
    hi = groups_of(m, cuts) == 2
    poor = (m.albi > -2.60).values
    rules = {"全部切除": np.zeros(len(m), bool), "NTR 高風險且 ALBI 2–3 級才移植": hi & poor, "NTR 高風險才移植": hi, "舊分數 ≥ 4 才移植": (m.old_score >= 4).values,
             "全部移植": np.ones(len(m), bool)}

    def val(x, masks):
        w, _ = L.overlap_weights(x)
        T, E, tr = x.os_month.values, x.death.values, x.trt.values
        o = []
        for q in masks:
            v = np.zeros(2)
            for grp, arm in ((q, 1), (~q, 0)):
                if grp.any():
                    k = grp & (tr == arm)
                    v += w[grp].sum() / w.sum() * np.array(A.wkm(T[k], E[k], w[k]))
            o.append([w[q].sum() / w.sum(), *v])
        return np.array(o)
    ms = list(rules.values())
    pt = val(m, ms)
    rng, bs = np.random.default_rng(SEED), []
    a1, a0 = np.where(m.trt == 1)[0], np.where(m.trt == 0)[0]
    for _ in range(N_BOOT):
        i = np.concatenate([rng.choice(a1, len(a1)), rng.choice(a0, len(a0))])
        bs.append(val(m.iloc[i].reset_index(drop=True), [q[i] for q in ms]))
    bs = np.array(bs)
    d = bs[:, :, 1:] - bs[:, [0], 1:]
    ci = np.percentile(d, [2.5, 97.5], axis=0)
    N["policy"] = {k: dict(share=float(pt[j, 0]), os5=float(pt[j, 1]), os10=float(pt[j, 2]), d5=float(pt[j, 1] - pt[0, 1]), d10=float(pt[j, 2] - pt[0, 2]),
                           ci5=ci[:, j, 0].tolist(), ci10=ci[:, j, 1].tolist()) for j, k in enumerate(rules)}


def two_by_two(m: pd.DataFrame, cuts) -> None:
    """NTR 風險 × 肝功能四格的切除與移植比較（同 26 的 compare，重抽樣 3,000 次）。"""
    hi, poor, good = groups_of(m, cuts) == 2, (m.albi > -2.60).values, (m.albi <= -2.60).values
    res = A.compare(m, {"hi_poor": hi & poor, "hi_good": hi & good, "lo_poor": ~hi & poor, "lo_good": ~hi & good})
    N["cells"] = {k: {a: (b.tolist() if hasattr(b, "tolist") else b) for a, b in v.items()} for k, v in res.items()}


def decision(m: pd.DataFrame, c: pd.DataFrame, cuts) -> None:
    """切除組（和移植比較的 987 人）照決策流程分成幾類，以及他們切除後的實際結局。"""
    x = m[m.trt == 0].copy()
    hi, poor, good = groups_of(x, cuts) == 2, (x.albi > -2.60).values, (x.albi <= -2.60).values
    ev = c.set_index("lr_row")[["ntr_time", "ntr_event"]]
    lr = P2.prep(pd.read_csv(DC / "lr_clean_v2.csv"))
    lr = lr[(lr.dup == 0) & (lr.milan_in == 1) & (lr.child_pugh <= 6) & lr.os_month.notna() & lr.death.notna() & (lr.op_year >= 2005) & (lr.op_year < 2019)]
    assert len(lr) == len(x)
    x["lr_row"] = lr.lr_row.values if "lr_row" in lr else lr.index
    assert np.allclose(x.max_size_cm.values, lr.max_size_cm.values)
    x = x.merge(ev, left_on="lr_row", right_index=True, how="left")
    out = {}
    for k, q in (("high_poor", hi & poor), ("high_good", hi & good), ("rest", ~hi), ("high", hi)):
        s = x[q]
        e = s.dropna(subset=["ntr_event"])
        out[k] = dict(n=len(s), share=len(s) / len(x), ntr5=P2.aj(e, 60), os5=A.stat_os(s), os10=A.stat_os(s, 120))
    N["decision"] = out


def main() -> None:
    rerun()
    c = V.cohort()
    c["risk"] = pd.read_csv(DC / "risk_v2_lr.csv").set_index("lr_row")["oof|4 變項 Cox｜全部"].reindex(c.lr_row).values
    mil = c[c.milan_in == 1]
    cuts = A.best_cuts(mil.risk.values, mil, 3, 100)
    m = A.pick(pd.read_csv(DC / "analysis_v2.csv"))
    flow(c, m)
    balance(m)
    calibration(c)
    decision_curve(c)
    fig_groups(c, cuts)
    decision(m, c, cuts)
    policy(m, cuts)
    two_by_two(m, cuts)
    (ROOT / "outputs" / "course_numbers.json").write_text(json.dumps(N, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(N, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
