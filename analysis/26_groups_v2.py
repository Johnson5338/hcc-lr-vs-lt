"""
26_groups_v2.py — 依臨床醫師 2026-12-15 的建議重做分組，並用新的移植資料比較切除與移植。

  A. 風險分組：取消「每組人數相同」，改成每組至少 50 或 100 人、由資料找切點；切點在 2000–2012 年決定，2013–2018 年驗證。
  B. 切除 vs 移植：新移植檔、去重複的切除組；overlap 加權；依風險組、依舊分數比較。
  C. A／B／C 分區：把 C 區的惡性度切點往上移（部分 C 區病人改歸 A 區），看移植效益怎麼變。所有切點全部列出，不挑最好看的。

風險模型：4 變項（最大徑、多顆、AFP、ALBI）競爭風險 Cox，用全部切除病人（去重複）訓練（25_model_v2.py 依事先寫下的規則選出）。
  切除組用 out-of-fold 分數；復發型態不明者沒有參與訓練，直接用模型預測，存活比較時保留（排除他們會讓切除組看起來太好）。
  D. 舊分數 vs 模型：除了 NTR，也比較任何復發與整體存活（舊分數原本的用途未必是預測 NTR）。
移植組：排除移植前切除過的人（補救性移植屬於「先切除」策略）。5 年存活是原本設定的主要比較，10 年是次要比較。
輸入：data_clean/lr_clean_v2.csv、lt_clean_v2.csv、risk_v2_lr.csv
輸出：outputs/groups_v2.md、data_clean/analysis_v2.csv、outputs/figures/20–22
"""
import importlib.util
import sys
import warnings
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from lifelines.statistics import multivariate_logrank_test

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
DC, FIG = ROOT / "data_clean", ROOT / "outputs" / "figures"


def load(name, file):
    s = importlib.util.spec_from_file_location(name, Path(__file__).parent / file)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


V, L = load("v2", "25_model_v2.py"), load("lrlt", "06_lr_vs_lt.py")
P2, F4, SEED = V.P2, V.F4, 42
FM = ["max_size_cm", "multi_tumor", "log_afp"]
ps.apply()
md: list[str] = ["# 依臨床醫師建議重做的分組，以及新移植資料的比較\n"]


def out(*x):
    for t in x:
        print(t)
        md.append(t)


def wkm(t, e, w, times=(60, 120), entry=None):
    """加權 Kaplan–Meier 在指定時間點的存活；entry 為延遲進入（左截斷）時間。"""
    t, e, w = np.asarray(t, float), np.asarray(e, float), np.asarray(w, float)
    u = np.unique(t[e == 1])
    if len(u) == 0:
        return [1.0] * len(times)
    o = np.argsort(t)
    cw = np.concatenate([[0], np.cumsum(w[o])])
    at = cw[-1] - cw[np.searchsorted(t[o], u, side="left")]                # 時間 ≥ u 的權重和
    if entry is not None:
        oe = np.argsort(entry)
        ce = np.concatenate([[0], np.cumsum(w[oe])])
        at = at - (ce[-1] - ce[np.searchsorted(np.asarray(entry, float)[oe], u, side="left")])   # 尚未進入者不算
    dead = np.bincount(np.searchsorted(u, t[e == 1]), weights=w[e == 1], minlength=len(u))
    sv = np.cumprod(1 - np.divide(dead, at, out=np.zeros_like(dead), where=at > 0))
    return [float(np.concatenate([[1], sv])[np.searchsorted(u, x, side="right")]) for x in times]


def fast_cox(t, e, X, w, it=25):
    """加權 Cox（Breslow 處理同時事件），只回傳係數；用來加速 bootstrap。"""
    o = np.argsort(-np.asarray(t, float), kind="stable")
    t, e, X, w = np.asarray(t, float)[o], np.asarray(e, float)[o] == 1, np.asarray(X, float)[o], np.asarray(w, float)[o]
    last = np.searchsorted(-t, -t, side="right") - 1                        # 風險集：時間 ≥ t 的所有人
    b, we, xe, le = np.zeros(X.shape[1]), w[e], X[e], last[e]
    for _ in range(it):
        q = w * np.exp(np.clip(X @ b, -30, 30))
        s0 = np.cumsum(q)[le]
        s1 = np.cumsum(q[:, None] * X, axis=0)[le] / s0[:, None]
        s2 = np.cumsum(q[:, None, None] * X[:, :, None] * X[:, None, :], axis=0)[le] / s0[:, None, None]
        g = (we[:, None] * (xe - s1)).sum(0)
        h = (we[:, None, None] * (s2 - s1[:, :, None] * s1[:, None, :])).sum(0)
        step = np.linalg.solve(h, g)
        b = b + step
        if np.abs(step).max() < 1e-7:
            return b
    raise ValueError("不收斂")


def pct(x: float) -> str:
    """百分點差：四捨五入到整數，不寫 +0 或 -0。"""
    return "0" if round(x) == 0 else f"{round(x):+d}"


# ------------------------------------------------------------------ A. 分組
def stat_os(d, t=60):
    return L.km_at(d, None, t)[0]


def best_cuts(r, d, k, nmin):
    """k 組、每組至少 nmin 人；候選切點為風險的百分位（每 2.5%），取 NTR log-rank 統計量最大者。"""
    q = np.unique(np.quantile(r, np.arange(0.025, 0.99, 0.025)))
    best = (-1, None)
    for cs in combinations(q, k - 1):
        g = np.digitize(r, cs)
        if np.bincount(g, minlength=k).min() < nmin:
            continue
        s = multivariate_logrank_test(d.ntr_time, g, d.ntr_event == 1).test_statistic
        if s > best[0]:
            best = (s, cs)
    return best[1]


def describe(d, g, names):
    for i, nm in enumerate(names):
        s = d[g == i]
        if len(s) < 5:
            out(f"| {nm} | {len(s)} | — | — | — |")
            continue
        out(f"| {nm} | {len(s)} | {P2.aj(s, 60):.0%} | {stat_os(s):.0%} | {stat_os(s, 120):.0%} |")


def part_a(c, oof):
    out("## A. 風險分組：不再強制每組人數相同\n")
    c = c.assign(risk=oof)
    for lab, d0 in (("Milan 內", c[c.milan_in == 1]), ("全部切除", c)):
        X, Y = d0[d0.source == "X"], d0[d0.source == "Y"]
        tr_all = c[c.source == "X"]
        ry = V.cif60(tr_all, Y, F4)                                  # Y 的風險只用 X 訓練的模型算
        out(f"### {lab}\n")
        for title, f in (("三等分（原做法）", lambda r, d: np.quantile(r, [1 / 3, 2 / 3])),
                         ("資料找切點，每組至少 50 人", lambda r, d: best_cuts(r, d, 3, 50)),
                         ("資料找切點，每組至少 100 人", lambda r, d: best_cuts(r, d, 3, 100))):
            cd, cx = f(d0.risk.values, d0), f(X.risk.values, X)
            pct = [f"{(d0.risk < x).mean():.0%}" for x in cd]
            out(f"**{title}**（全部資料的切點在第 {'、'.join(pct)} 百分位，風險 {'、'.join(f'{x:.1%}' for x in cd)}）\n",
                "| 組別 | 人數 | 5 年 NTR | 5 年存活 | 10 年存活 |", "|---|---|---|---|---|")
            describe(d0, np.digitize(d0.risk, cd), ["低", "中", "高"])
            out("| *驗證：2000–2012 定切點 → 2013–2018 病人* | | | | |")
            describe(Y, np.digitize(ry, cx), ["低（驗證）", "中（驗證）", "高（驗證）"])
            out("")
        out("**高風險組縮小時，風險有沒有更集中**（依模型風險由高到低取前 X%）\n", "| 高風險組 | 人數 | 5 年 NTR | 5 年存活 | 10 年存活 |", "|---|---|---|---|---|")
        for q in (50, 40, 33, 25, 20, 15, 10, 7.5, 5):
            s = d0[d0.risk >= np.quantile(d0.risk, 1 - q / 100)]
            if len(s) >= 50:
                describe(s, np.zeros(len(s), int), [f"前 {q:g}%"])
        out("")
        out("**舊分數（切點 4）**\n", "| 組別 | 人數 | 5 年 NTR | 5 年存活 | 10 年存活 |", "|---|---|---|---|---|")
        describe(d0, (d0.old_score >= 4).astype(int).values, ["< 4 分", "≥ 4 分"])
        share = (d0.old_score >= 4).mean()
        cut = np.quantile(d0.risk, 1 - share)
        out(f"\n**模型，高風險組取和舊分數 ≥ 4 相同的比例（{share:.0%}）**\n", "| 組別 | 人數 | 5 年 NTR | 5 年存活 | 10 年存活 |", "|---|---|---|---|---|")
        describe(d0, (d0.risk >= cut).astype(int).values, ["其餘", "高風險"])
        out("")


# ------------------------------------------------------------------ B、C 共用
def risks(c, oof):
    """切除組 OOF 分數＋復發型態不明者的模型預測；移植組用全切除模型。腫瘤分數（只含大小、顆數、AFP）同樣處理。"""
    lr = P2.prep(pd.read_csv(DC / "lr_clean_v2.csv"))
    lr = lr[(lr.dup == 0) & lr.os_month.notna() & lr.death.notna() & lr.milan_in.notna()].reset_index(drop=True)
    lt = pd.read_csv(DC / "lt_clean_v2.csv")
    lt["cp_ge6"] = (lt.child_pugh >= 6).astype(float).where(lt.child_pugh.notna())
    lt = lt[(lt.salvage_lt == 0) & lt.os_month.notna() & lt.death.notna() & lt.milan_in.notna()].reset_index(drop=True)
    tum = np.zeros(len(c))
    for tr, te in V.RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED).split(c, c.ntr_event + 10 * (c.milan_in == 1)):
        tum[te] += V.cif60(c.iloc[tr], c.iloc[te], FM) / 3
    for col, feats, o in (("risk", F4, oof), ("tumor", FM, tum)):
        m = P2.fit_cr(c, feats)
        full = P2.at(P2.predict_cif(m, lr, feats), 60)
        lr[col] = lr.lr_row.map(pd.Series(o, index=c.lr_row)).fillna(pd.Series(full))
        lt[col] = P2.at(P2.predict_cif(m, lt, feats), 60)
    lr["trt"], lt["trt"], lr["initial_ct"], lt["lr_row"] = 0, 1, 1, np.nan
    lr["death_oscode"], lr["os_month_oscode"] = lr.death, lr.os_month
    for k in ("prior_local", "in_score"):
        lr[k] = 0 if k == "prior_local" else 1
    lt["in_score"] = lt.old_actual.notna().astype(int)
    lr["ct_to_lt_month"], lr["death_mort"] = 0.0, lr.death
    raw9 = pd.read_excel(ROOT / "臨床HCC手術病患 去識別化.xlsx", sheet_name="Merged_Data").OS_code
    lr["code2"], lt["code2"] = (lr.lr_row.map(raw9) == 2).astype(int), 0
    keep = L.PS_COVS + ["trt", "prior_local", "in_score", "ct_to_lt_month", "death_mort", "code2", "risk", "tumor", "old_score", "old_actual", "child_pugh", "milan_in", "initial_ct", "os_month", "death",
                        "death_oscode", "os_month_oscode"]
    d = pd.concat([lr[keep], lt[keep]], ignore_index=True).dropna(subset=["op_year"])
    d["os_month"] = d.os_month.clip(lower=0.1)
    return d


def pick(d, milan=True, child_a=True, era=(2005, 2019)):
    m = (d.op_year >= era[0]) & (d.op_year < era[1])
    if milan:
        m &= d.milan_in == 1
    if child_a:
        m &= d.child_pugh <= 6
    return d[m].reset_index(drop=True)


def compare(d, groups: dict, n_boot=3000, local=False, entry=None):
    """groups：名稱 → 布林遮罩。回傳每組加權 5、10 年 OS 差與 bootstrap CI。
    傾向分數在整個族群估計；local=True 時改在每個分組內各自估計。entry：延遲進入時間（左截斷）。"""
    en = np.zeros(len(d)) if entry is None else np.asarray(entry, float)

    def one(x, ee, masks):
        w = None if local else L.overlap_weights(x)[0]
        o = {}
        for k, m in masks.items():
            try:
                ww = L.overlap_weights(x[m].reset_index(drop=True))[0] if local else w[m]
            except ValueError:                                             # 重抽樣後某一組沒有病人
                continue
            tr, T, E, X = x.trt.values[m], x.os_month.values[m], x.death.values[m], ee[m]
            if tr.sum() < 2:
                continue
            v = [wkm(T[tr == a], E[tr == a], ww[tr == a], entry=None if entry is None else X[tr == a]) for a in (0, 1)]
            o[k] = (v[0][0], v[1][0], v[0][1], v[1][1])
        return o

    rng = np.random.default_rng(SEED)
    a1, a0 = np.where(d.trt == 1)[0], np.where(d.trt == 0)[0]
    bs = {k: [] for k in groups}
    for _ in range(n_boot):
        i = np.concatenate([rng.choice(a1, len(a1)), rng.choice(a0, len(a0))])
        for k, v in one(d.iloc[i].reset_index(drop=True), en[i], {k: m[i] for k, m in groups.items()}).items():
            bs[k].append((v[1] - v[0], v[3] - v[2]))
    pt, res = one(d, en, groups), {}
    for k, m in groups.items():
        s, v = d[m], pt[k]
        ci = np.percentile(np.array(bs[k]), [2.5, 97.5], axis=0) * 100
        risk = lambda a, t: int(((s.trt == a) & (s.os_month >= t)).sum())  # noqa: E731
        res[k] = dict(n0=int((s.trt == 0).sum()), n1=int((s.trt == 1).sum()), e0=int(s[s.trt == 0].death.sum()), e1=int(s[s.trt == 1].death.sum()),
                      lr5=v[0], lt5=v[1], d5=(v[1] - v[0]) * 100, c5=ci[:, 0], lr10=v[2], lt10=v[3], d10=(v[3] - v[2]) * 100, c10=ci[:, 1],
                      r5=risk(1, 60), r10=risk(1, 120), q10=risk(0, 120))
    return res


HEAD = ["| 族群 | 切除 n / 死亡 | 移植 n / 死亡 | 切除 5 年 | 移植 5 年 | 5 年差（95% CI） | 切除 10 年 | 移植 10 年 | 10 年差（95% CI） |", "|---|---|---|---|---|---|---|---|---|"]
row = lambda k, r: (f"| {k} | {r['n0']} / {r['e0']} | {r['n1']} / {r['e1']} | {r['lr5']:.0%} | {r['lt5']:.0%} | {pct(r['d5'])}（{pct(r['c5'][0])} 至 {pct(r['c5'][1])}） | "  # noqa: E731
                    f"{r['lr10']:.0%} | {r['lt10']:.0%} | {pct(r['d10'])}（{pct(r['c10'][0])} 至 {pct(r['c10'][1])}） |")


def interaction(d, x, label, per=1.0, n_boot=3000):
    """治療 × 數值的交互作用；CI 與 p 值來自 bootstrap（每次重估權重），另列穩健標準誤的 p 值。"""
    x = pd.Series(np.asarray(x, float))
    x = x.fillna(x.median()).values

    def fit(dd, xx, full=False):
        w, _ = L.overlap_weights(dd)
        z = (xx - xx.mean()) / per
        f = pd.DataFrame({"T": dd.os_month.values, "E": dd.death.values, "lt": dd.trt.values, "z": z, "lz": dd.trt.values * z, "w": w})
        if not full:
            return fast_cox(f["T"], f["E"], f[["lt", "z", "lz"]], w)[2]
        return CoxPHFitter().fit(f, "T", "E", weights_col="w", robust=True).summary.loc["lz"]
    s = fit(d, x, True)
    rng = np.random.default_rng(SEED)
    a1, a0, b = np.where(d.trt == 1)[0], np.where(d.trt == 0)[0], []
    for _ in range(n_boot):
        i = np.concatenate([rng.choice(a1, len(a1)), rng.choice(a0, len(a0))])
        try:
            b.append(fit(d.iloc[i].reset_index(drop=True), x[i]))
        except Exception:  # noqa: BLE001 — 個別重抽樣不收斂
            pass
    b = np.array(b)
    lo, hi = np.exp(np.percentile(b, [2.5, 97.5]))
    p = min(1.0, 2 * min((b >= 0).mean(), (b <= 0).mean()))
    out(f"- {label}：交互作用 HR {s['exp(coef)']:.2f}，bootstrap 95% CI {lo:.2f}–{hi:.2f}，bootstrap p = {p:.3f}（穩健標準誤 p = {s['p']:.3f}）。小於 1 表示數值越高，移植相對越有利")


def both_interactions(d, n_boot=3000):
    """同一個模型同時放「治療 × 腫瘤分數」與「治療 × ALBI」，看移植的好處跟著哪一個變。"""
    z = pd.DataFrame({"tumor": d.tumor, "albi": d.albi})
    z = z.fillna(z.median())
    z = (z - z.mean()) / z.std()

    def fit(dd, zz):
        w, _ = L.overlap_weights(dd)
        f = pd.DataFrame({"T": dd.os_month.values, "E": dd.death.values, "lt": dd.trt.values, "a": zz.tumor.values, "b": zz.albi.values, "w": w})
        f["la"], f["lb"] = f["lt"] * f["a"], f["lt"] * f["b"]
        return fast_cox(f["T"], f["E"], f[["lt", "a", "b", "la", "lb"]], w)[3:]
    pt, rng = fit(d, z), np.random.default_rng(SEED)
    a1, a0, b = np.where(d.trt == 1)[0], np.where(d.trt == 0)[0], []
    for _ in range(n_boot):
        i = np.concatenate([rng.choice(a1, len(a1)), rng.choice(a0, len(a0))])
        try:
            b.append(fit(d.iloc[i].reset_index(drop=True), z.iloc[i].reset_index(drop=True)))
        except Exception:  # noqa: BLE001 — 個別重抽樣不收斂
            pass
    ci = np.exp(np.percentile(np.array(b), [2.5, 97.5], axis=0))
    out("- 同時放入兩個交互作用（每 1 個標準差）："
        f"腫瘤分數 HR {np.exp(pt[0]):.2f}（{ci[0, 0]:.2f}–{ci[1, 0]:.2f}）、ALBI HR {np.exp(pt[1]):.2f}（{ci[0, 1]:.2f}–{ci[1, 1]:.2f}）")


def part_b(d, cuts):
    everyone = lambda x: np.ones(len(x), bool)  # noqa: E731
    hi = lambda x: np.digitize(x.risk, cuts) == 2  # noqa: E731
    out("## B. 切除 vs 移植（overlap 加權的整體存活）\n",
        f"風險切點沿用 A 部分 Milan 內「每組至少 100 人」的切點：{cuts[0]:.1%}、{cuts[1]:.1%}。排除移植前切除過的人。5 年是主要比較，10 年是次要比較；沒有做多重比較校正。"
        "95% CI 來自 bootstrap（主要表格與趨勢檢定 3,000 次，敏感度分析與分區 1,000 次）。\n")
    keep = None
    for lab, x in (("主分析：Milan 內、Child-Pugh A、2005–2018 年手術", pick(d)), ("不限 Milan（其餘條件相同）", pick(d, milan=False))):
        g, good, poor = np.digitize(x.risk, cuts), (x.albi <= -2.60).values, (x.albi > -2.60).values   # 缺 ALBI 者兩組都不算
        gr = {"全部": everyone(x), "低風險": g == 0, "中風險": g == 1, "高風險": g == 2, "低＋中風險": g <= 1,
              "高風險且肝功能好（ALBI 1 級）": (g == 2) & good, "高風險且肝功能較差（ALBI 2–3 級）": (g == 2) & poor,
              "低＋中風險且肝功能較差（ALBI 2–3 級）": (g <= 1) & poor,
              "舊分數 < 4": (x.old_score < 4).values, "舊分數 ≥ 4": (x.old_score >= 4).values}
        res = compare(x, gr)
        out(f"### {lab}\n", *HEAD, *[row(k, r) for k, r in res.items()], "")
        out("移植組追蹤滿 5／10 年仍在觀察中的人數：" + "、".join(f"{k} {r['r5']}／{r['r10']}" for k, r in res.items()) + "。\n")
        interaction(x, x.risk, "預測 NTR 風險每增加 10 個百分點", 0.1)
        interaction(x, (x.old_score >= 4).astype(float), "舊分數 ≥ 4 對 < 4")
        interaction(x, x.albi, "ALBI 每增加 1 個標準差（肝功能較差）", x.albi.std())
        interaction(x, x.tumor, "腫瘤分數每增加 1 個標準差", x.tumor.std())
        both_interactions(x)
        w, _ = L.overlap_weights(x)
        sm = lambda m: max((abs(L.smd(x[m].reset_index(drop=True), w[m], k)), L.LABELS[k]) for k in L.PS_COVS)  # noqa: E731
        out(f"- 加權後最大的標準化差異：全部 {sm(everyone(x))[0]:.3f}；高風險組內 {sm(g == 2)[0]:.2f}（{sm(g == 2)[1]}）")
        h = x[g == 2]
        out(f"- 高風險組中肝功能較差（ALBI 2–3 級）的比例：切除 {(h[h.trt == 0].albi > -2.60).mean():.0%}、移植 {(h[h.trt == 1].albi > -2.60).mean():.0%}", "")
        if keep is None:
            keep = res
    out("### 敏感度分析（主分析族群）\n", *HEAD)
    m = pick(d)
    alt = lambda dc, oc: pick(d).assign(death=lambda z: z[dc], os_month=lambda z: z[oc].clip(lower=0.1)).dropna(subset=["death", "os_month"]).reset_index(drop=True)  # noqa: E731
    lt = m.trt == 1
    cases = [("死亡只看 OS_code", alt("death_oscode", "os_month_oscode"), {}), ("死亡只看 mortality 欄", alt("death_mort", "os_month"), {}),
             ("切除組 OS_code 2 改當設限", m.assign(death=np.where(m.code2 == 1, 0, m.death)), {}),
             ("移植組只用治療前 CT", m[~lt | (m.initial_ct == 1)], {}),
             ("移植組 CT 到移植 ≤ 12 個月（含只有移植前 CT 者）", m[~lt | ~(m.ct_to_lt_month > 12)], {}),
             ("移植組從第一次 CT 起算（左截斷）", m.assign(os_month=m.os_month + m.ct_to_lt_month.fillna(0)), {"entry": "ct"}),
             ("移植組只留分數表有列、確認沒切除過的人", m[~lt | (m.in_score == 1)], {}),
             ("移植組排除曾做 RFA／TACE 者", m[~lt | (m.prior_local == 0)], {}),
             ("納入 Child-Pugh B／C", pick(d, child_a=False), {}), ("移植組不限年代（2004–2024）", pick(d, era=(2000, 2030)), {}),
             ("高風險組內重新估計權重", m, {"local": True})]
    for lab, x, kw in cases:
        x = x.reset_index(drop=True)
        if kw.get("entry"):
            kw = {"entry": x.ct_to_lt_month.fillna(0).values}
        gr = {"高風險": hi(x)} if kw.get("local") else {"全部": everyone(x), "高風險": hi(x)}
        for k, v in compare(x, gr, 1000, **kw).items():
            out(row(f"{lab}：{k}", v))
    out("")
    return m, keep


def part_c(d):
    out("## C. A／B／C 分區：把 C 區集中到惡性度最高的人\n",
        "B 區 = 肝功能較差（ALBI 2–3 級）；肝功能好（ALBI 1 級）的人依腫瘤分數（大小、顆數、AFP）分成 A（較低）與 C（較高）。切點越往上，C 區越小、越集中。\n")
    store = {}
    for lab, x in (("Milan 內", pick(d)), ("不限 Milan", pick(d, milan=False))):
        good = (x.albi <= -2.60).values
        base = x[(x.trt == 0)].tumor
        gr = {"B（肝功能較差）": ~good & x.albi.notna().values}
        for q in (0.5, 0.6, 0.7, 0.8, 0.9):
            t = base.quantile(q)
            gr[f"A（腫瘤分數低於第 {q:.0%} 百分位）"] = good & (x.tumor < t).values
            gr[f"C（腫瘤分數最高 {1 - q:.0%}）"] = good & (x.tumor >= t).values
        gr["C（舊分數 ≥ 4）"] = good & (x.old_score >= 4).values
        gr = {k: m for k, m in gr.items() if (x.trt.values[m] == 1).sum() >= 5}
        res = compare(x, gr, 1000)
        out(f"### {lab}\n", *HEAD, *[row(k, r) for k, r in res.items()], "", "移植病人少於 5 人的分區不列出。\n")
        store[lab] = res
    return store


# ------------------------------------------------------------------ 圖
def part_d(c, oof):
    out("## D. 舊分數 vs 模型（4 變項，交叉驗證的 out-of-fold 分數），三種結局\n",
        "模型只用 NTR 訓練；任何復發與存活是額外檢查。差的 95% CI 為同一批病人配對 bootstrap 1,000 次。\n",
        "| 族群 | 舊分數來源 | 結局 | 人數 / 事件 | 舊分數 C | 模型 C | 差（95% CI） |", "|---|---|---|---|---|---|---|")
    c = c.assign(risk=oof)
    ci = V.concordance_index_censored
    for lab, d0 in (("Milan 內", c[c.milan_in == 1]), ("全部切除", c)):
        for src, col in (("反推規則", "old_score"), ("醫師實際分數", "old_actual")):
            for nm, t, e in (("NTR", "ntr_time", "ntr_event"), ("任何復發", "dfs_month", "recur"), ("整體存活（死亡）", "os_month", "death")):
                x = d0[d0[col].notna() & d0[t].notna() & (d0[t] > 0) & d0[e].notna()]
                T, E, a, b = x[t].values, (x[e] == 1).values, x[col].values.astype(float), x.risk.values
                rng, v = np.random.default_rng(SEED), []
                for _ in range(1000):
                    i = rng.integers(0, len(x), len(x))
                    v.append(ci(E[i], T[i], b[i])[0] - ci(E[i], T[i], a[i])[0])
                lo, hi = np.percentile(v, [2.5, 97.5])
                o, m = ci(E, T, a)[0], ci(E, T, b)[0]
                out(f"| {lab} | {src} | {nm} | {len(x):,} / {int(E.sum())} | {o:.3f} | {m:.3f} | {m - o:+.3f}（{lo:+.3f} 至 {hi:+.3f}） |")
    out("")


def fig_km(d, cuts):
    """低＋中風險、高風險兩組的加權存活曲線，附在觀察人數。"""
    w, _ = L.overlap_weights(d)
    g = np.digitize(d.risk, cuts) == 2
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.9), sharey=True)
    tt = np.arange(0, 120.01, 0.5)
    for ax, m, t in ((axes[0], ~g, "低＋中 NTR 風險"), (axes[1], g, "高 NTR 風險")):
        curve = {a: np.array(wkm(d.os_month[m & (d.trt == a).values], d.death[m & (d.trt == a).values], w[m & (d.trt == a).values], tt)) * 100 for a in (0, 1)}
        for a, col, nm in ((0, ps.SERIES[0], "切除"), (1, ps.SERIES[1], "移植")):
            q, sv = m & (d.trt == a).values, curve[a]
            ax.step(tt, sv, where="post", color=col, lw=2.4, label=f"{nm}（{int(q.sum())} 人）")
            for x in (60, 120):                                            # 較高的標在線上方、較低的標在下方；10 年的標在圖外右側
                i = int(x * 2)
                up = sv[i] >= curve[1 - a][i]
                ax.annotate(f"{sv[i]:.0f}%", (x, sv[i]), xytext=(5, 2 if up else -2) if x == 120 else (0, 7 if up else -7), textcoords="offset points",
                            ha="left" if x == 120 else "center", va=("bottom" if up else "top"), color=col, fontsize=11.5, fontweight="bold",
                            annotation_clip=False, bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))
            for x in range(0, 121, 24):
                ax.annotate(str(int((d.os_month[q] >= x).sum())), (x, 0), xytext=(0, -44 - 14 * a), textcoords="offset points", ha="center", color=col, fontsize=9, annotation_clip=False)
        ax.set(title=t, xlabel="手術後月數（下方：仍在觀察中的人數）", xlim=(0, 121), ylim=(0, 101), xticks=range(0, 121, 24))
        ax.xaxis.labelpad = 2
        ax.legend(loc="lower left")
    axes[0].set_ylabel("加權整體存活 (%)")
    fig.tight_layout(w_pad=3.5)
    fig.savefig(FIG / "22_km_v2.png")
    plt.close(fig)


def fig_groups(c, oof, cuts):
    d = c.assign(risk=oof)
    d = d[d.milan_in == 1]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.5), sharey=True)
    cols = ["#9dbce0", "#4a86d8", "#a31f37"]
    for ax, cs, t in ((axes[0], np.quantile(d.risk, [1 / 3, 2 / 3]), "原做法：三組人數相同"), (axes[1], cuts, "新做法：由資料找切點，每組至少 100 人")):
        g = np.digitize(d.risk, cs)
        for i, n in enumerate(["低", "中", "高"]):
            s = d[g == i]
            a = P2.AalenJohansenFitter(calculate_variance=False, seed=0).fit(s.ntr_time, s.ntr_event, event_of_interest=1).cumulative_density_.iloc[:, 0]
            a = a[a.index <= 120] * 100
            v = P2.aj(s, 60)
            ax.step(a.index, a, where="post", color=cols[i], lw=2.4, label=f"{n}風險（{len(s)} 人）5 年 {v:.0%}")
        ax.set(title=t, xlabel="切除後月數", xlim=(0, 120), ylim=(0, 40), xticks=range(0, 121, 24))
        ax.legend(loc="upper left")
    axes[0].set_ylabel("不可移植復發累積發生率 (%)")
    fig.tight_layout()
    fig.savefig(FIG / "20_risk_groups_v2.png")
    plt.close(fig)


def fig_forest(res):
    keys = ["全部", "低風險", "中風險", "高風險", "舊分數 < 4", "舊分數 ≥ 4"]
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4), sharey=True)
    for ax, (d, ci, t) in zip(axes, (("d5", "c5", "5 年存活"), ("d10", "c10", "10 年存活"))):
        for y, k in enumerate(keys[::-1]):
            r = res[k]
            ax.plot(r[ci], [y, y], color="#756e70", lw=2)
            ax.plot(r[d], y, "o", ms=9, color=ps.SERIES[1] if r[d] > 0 else ps.SERIES[0])
            ax.annotate(f"{r[d]:+.0f}", (r[d], y), xytext=(0, 8), textcoords="offset points", ha="center", fontsize=10, fontweight="bold")
        ax.axvline(0, color="#191919", lw=1)
        ax.set(title=f"{t}：移植 − 切除（百分點）", xlabel="← 切除較好　　移植較好 →", ylim=(-0.6, len(keys) - 0.3))
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(keys)), [f"{k}（{res[k]['n0']}／{res[k]['n1']}）" for k in keys[::-1]])
    fig.tight_layout()
    fig.savefig(FIG / "21_lr_vs_lt_v2.png")
    plt.close(fig)


def main():
    c = V.cohort()
    oof = pd.read_csv(DC / "risk_v2_lr.csv").set_index("lr_row")["oof|4 變項 Cox｜全部"].reindex(c.lr_row).values
    part_a(c, oof)
    m = c.assign(risk=oof)[c.milan_in == 1]
    cuts = best_cuts(m.risk.values, m, 3, 100)
    fig_groups(c, oof, cuts)
    d = risks(c, oof)
    d.to_csv(DC / "analysis_v2.csv", index=False, encoding="utf-8-sig")
    m, res = part_b(d, cuts)
    fig_forest(res)
    fig_km(m, cuts)
    part_c(d)
    part_d(c, oof)
    (ROOT / "outputs" / "groups_v2.md").write_text("\n".join(md) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
