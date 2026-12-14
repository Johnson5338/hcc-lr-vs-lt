"""
22_p2_more.py — P2（不可移植復發，NTR）還能不能更好：第二輪測試。

21_model_headroom.py 已經確認「換演算法」只多約 0.01。這裡不換演算法，改測資料處理上的做法：
  1. 跨來源校正   檢驗值在各資料來源內各自標準化，或轉成常態分數（概念同 ComBat），看時間外驗證有沒有改善。
  2. 擴大訓練資料 把超出 Milan 的切除病人也放進訓練（評估仍只看 Milan 內的病人）。
  3. 文獻變項     TBS、AFP > 400、ALBI 分級（Lima 2023 的三個術前變項）在同一批病人上的表現。
  4. 其他         缺值指標、離群值截尾、加入手術年份。
  5. 復發型態不明 來源 X 有 119 位復發病人不知道是否超出 Milan（來源 Y 是 0 位），主分析把他們排除。
                  這裡測兩種假設：全部當成可移植復發；依已知型態的病人做多重插補。
  6. 族群效應     同一組變項若在「全部切除病人」上訓練與評估，C 是多少（文獻多半不限 Milan 內）。

評估方式與 05_p2_competing.py 相同：三個 cause-specific Cox 組成 5 年 NTR 機率；
同一組重複分層 5-fold × 3、時間外驗證（來源 X 訓練 → 來源 Y 測試）。

輸入：data_clean/lr_clean.csv
輸出：outputs/p2_more.md
"""
import importlib.util
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter
from scipy.optimize import brentq
from scipy.stats import norm
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.model_selection import RepeatedStratifiedKFold
from sksurv.metrics import concordance_index_censored
from sksurv.util import Surv

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
SEED = 42
N_BOOT = 500


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


P2 = load_module("p2", "05_p2_competing.py")
MT, M1 = P2.FEATS_T, P2.FEATS_T + ["log_ast", "log_alt", "icg_r15"]
M0 = ["max_size_cm", "multi_tumor", "log_afp"]
LABS_T = ["log_afp", "platelet", "wbc", "nlr", "albi", "inr"]
LABS_1 = LABS_T + ["log_ast", "log_alt", "icg_r15"]


def add_features(c: pd.DataFrame) -> pd.DataFrame:
    c = c.copy()
    c["tbs"] = np.sqrt(c.max_size_cm ** 2 + c.n_tumor ** 2)          # tumor burden score
    c["afp_gt400"] = (c.afp > 400).astype(float).where(c.afp.notna())
    c["albi_g2"] = (c.albi > -2.60).astype(float).where(c.albi.notna())
    c["size_gt3"] = (c.max_size_cm > 3).astype(float)
    c["cp_missing"] = c.child_pugh.isna().astype(float)
    c["nlr_missing"] = c.nlr.isna().astype(float)
    c["milan_out"] = 0.0
    return c


def cohorts() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    c = add_features(P2.load_lr())
    full = pd.read_csv(ROOT / "data_clean" / "lr_clean.csv")
    full["lr_row"] = full.index
    ok = full.time_bad == 0
    out = full[(full.milan_in == 0) & ok & (full.event_type_unknown == 0) & full.ntr_event.notna()].copy()
    out["ntr_event"] = out.ntr_event.astype(int)
    out["ntr_time"] = out.ntr_time.clip(lower=0.1)
    out = add_features(P2.prep(out)).assign(milan_out=1.0).reset_index(drop=True)
    unk = full[(full.milan_in == 1) & ok & (full.event_type_unknown == 1)].copy()
    unk["ntr_time"] = unk.dfs_month.clip(lower=0.1)
    unk = add_features(P2.prep(unk)).reset_index(drop=True)
    return c, out, unk


def by_source(c: pd.DataFrame, cols: list[str], how: str) -> pd.DataFrame:
    """連續變項在各來源內各自轉換（不使用結局，所以不會洩漏）。"""
    c = c.copy()
    for _, g in c.groupby("source"):
        for k in cols:
            x = g[k]
            if how == "z":
                c.loc[g.index, k] = (x - x.mean()) / x.std()
            else:
                c.loc[g.index, k] = norm.ppf((x.rank() - 0.5) / x.notna().sum())
    return c


def winsorize(c: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    c = c.copy()
    for k in cols:
        lo, hi = c[k].quantile([0.01, 0.99])
        c[k] = c[k].clip(lo, hi)
    return c


def impute_type(train_known: pd.DataFrame, unk: pd.DataFrame, rng) -> pd.DataFrame:
    """多重插補的一次抽樣：用已知型態的復發病人估計 P(NTR | 復發時間、AFP、腫瘤、ALBI)，替型態不明者抽一次。"""
    cols = ["ntr_time", "log_afp", "max_size_cm", "multi_tumor", "albi"]
    rec = train_known[train_known.ntr_event.isin([1, 2])]
    med = rec[cols].median()
    X = rec[cols].fillna(med).assign(ntr_time=lambda d: np.log(d.ntr_time))
    m = LogisticRegression(max_iter=2000).fit(X, (rec.ntr_event == 1).astype(int))
    Xu = unk[cols].fillna(med).assign(ntr_time=lambda d: np.log(d.ntr_time))
    p = m.predict_proba(Xu)[:, 1]
    return unk.assign(ntr_event=np.where(rng.random(len(unk)) < p, 1, 2))


def fit_predict(train: pd.DataFrame, test: pd.DataFrame, feats: list[str]) -> np.ndarray:
    return P2.predict_cif(P2.fit_cr(train, feats), test, feats)


def evaluate(c: pd.DataFrame, feats: list[str], splits, extra=None, unk=None, mode: str | None = None) -> dict:
    """extra：每折訓練時額外加入的病人。unk＋mode：型態不明者的處理（"tr" 全當可移植復發、"mi" 多重插補）。"""
    rng = np.random.default_rng(SEED)

    def train_set(dtr: pd.DataFrame, src: str | None = None) -> list[pd.DataFrame]:
        parts = [dtr]
        if extra is not None:
            parts.append(extra if src is None else extra[extra.source == src])
        if unk is None:
            return [pd.concat(parts, ignore_index=True)]
        if mode == "tr":
            return [pd.concat(parts + [unk.assign(ntr_event=2)], ignore_index=True)]
        return [pd.concat(parts + [impute_type(dtr, unk, rng)], ignore_index=True) for _ in range(5)]

    rows = []
    for tr, te in splits:
        dtr, dte = c.iloc[tr], c.iloc[te]
        cif = np.mean([fit_predict(t, dte, feats) for t in train_set(dtr)], axis=0)
        y_tr = Surv.from_arrays(event=(dtr.ntr_event == 1).values, time=dtr.ntr_time.values)
        rows.append(P2.metrics(y_tr, dte, P2.at(cif, 60)))
    cv = pd.DataFrame(rows)
    tr, te = c[c.source == "X"], c[c.source == "Y"].reset_index(drop=True)
    cif = np.mean([fit_predict(t, te, feats) for t in train_set(tr, "X")], axis=0)
    y_tr = Surv.from_arrays(event=(tr.ntr_event == 1).values, time=tr.ntr_time.values)
    risk = P2.at(cif, 60)
    return {"cv": cv, "t": P2.metrics(y_tr, te, risk), "t_risk": risk, "t_pred": float(risk.mean())}


def prep_xy(train: pd.DataFrame, test: pd.DataFrame, feats: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """中位數補值＋標準化，參數只由訓練集決定。"""
    Xtr, Xte = train[feats].values.astype(float), test[feats].values.astype(float)
    med = np.nanmedian(Xtr, 0)
    Xtr, Xte = np.where(np.isnan(Xtr), med, Xtr), np.where(np.isnan(Xte), med, Xte)
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-9
    return (Xtr - mu) / sd, (Xte - mu) / sd


def deepsurv(train: pd.DataFrame, test: pd.DataFrame, feats: list[str], seeds: int = 5, hidden: int = 16,
             max_epochs: int = 300, patience: int = 20) -> np.ndarray:
    """DeepSurv：Cox 損失的小型神經網路（NTR 為事件，其餘視為設限）。
    每個 seed 從訓練集留 20% 決定何時停止（不看測試集），5 個 seed 的分數標準化後取平均。回傳的是風險分數，不是機率。"""
    import torch
    Xtr, Xte = prep_xy(train, test, feats)
    t, e = train.ntr_time.values, (train.ntr_event == 1).values.astype(np.float32)
    Xt = torch.tensor(Xte, dtype=torch.float32)

    def pack(ix):
        o = ix[np.argsort(-t[ix])]
        return torch.tensor(Xtr[o], dtype=torch.float32), torch.tensor(e[o])

    def nll(net, X, E):
        sc = net(X).squeeze(1)
        return -((sc - torch.logcumsumexp(sc, 0)) * E).sum() / E.sum()
    out = []
    for seed in range(seeds):
        perm = np.random.default_rng(seed).permutation(len(t))
        k = len(t) // 5
        (Xv, Ev), (Xf, Ef) = pack(perm[:k]), pack(perm[k:])
        torch.manual_seed(seed)
        net = torch.nn.Sequential(torch.nn.Linear(Xf.shape[1], hidden), torch.nn.ReLU(), torch.nn.Dropout(0.3), torch.nn.Linear(hidden, 1))
        opt = torch.optim.AdamW(net.parameters(), lr=3e-3, weight_decay=1e-2)
        best, state, wait = np.inf, None, 0
        for _ in range(max_epochs):
            net.train()
            opt.zero_grad()
            nll(net, Xf, Ef).backward()
            opt.step()
            net.eval()
            with torch.no_grad():
                v = float(nll(net, Xv, Ev))
            if v < best - 1e-4:
                best, state, wait = v, {n: w.clone() for n, w in net.state_dict().items()}, 0
            else:
                wait += 1
                if wait >= patience:
                    break
        net.load_state_dict(state)
        net.eval()
        with torch.no_grad():
            sc = net(Xt).squeeze(1).numpy()
        out.append((sc - sc.mean()) / (sc.std() + 1e-9))
    return np.mean(out, 0)


def aj_cif(t: np.ndarray, ev: np.ndarray, at: float = 60.0) -> float:
    """Aalen–Johansen 的 NTR 累積發生率（numpy 版，算 pseudo-value 用）。"""
    o = np.argsort(t, kind="stable")
    t, ev = t[o], ev[o]
    at_risk = len(t) - np.arange(len(t))
    surv_before = np.concatenate([[1.0], np.cumprod(1 - (ev > 0) / at_risk)[:-1]])
    return float((surv_before * (ev == 1) / at_risk)[t <= at].sum())


def pseudo_cif(train: pd.DataFrame, test: pd.DataFrame, feats: list[str], alpha: float = 10.0) -> np.ndarray:
    """直接對 5 年累積發生率建模（和 Fine–Gray 一樣以 CIF 為目標）：
    每位病人的 pseudo-observation = n·CIF − (n − 1)·去掉該病人後的 CIF，再用 ridge 迴歸。回傳 5 年 NTR 機率。"""
    Xtr, Xte = prep_xy(train, test, feats)
    t, ev = train.ntr_time.values, train.ntr_event.values
    n, full, idx = len(t), aj_cif(t, ev), np.arange(len(t))
    pv = np.array([n * full - (n - 1) * aj_cif(t[idx != i], ev[idx != i]) for i in range(n)])
    return np.clip(Ridge(alpha=alpha).fit(Xtr, pv).predict(Xte), 0, 1)


def evaluate_custom(c: pd.DataFrame, splits, predict, is_prob: bool) -> dict:
    """給 Cox 以外的模型用：predict(train, test) 回傳每位測試病人的風險（分數或機率）。"""
    rows = []
    for tr, te in splits:
        dtr, dte = c.iloc[tr], c.iloc[te]
        y_tr = Surv.from_arrays(event=(dtr.ntr_event == 1).values, time=dtr.ntr_time.values)
        rows.append(P2.metrics(y_tr, dte, predict(dtr, dte)))
    tr, te = c[c.source == "X"], c[c.source == "Y"].reset_index(drop=True)
    y_tr = Surv.from_arrays(event=(tr.ntr_event == 1).values, time=tr.ntr_time.values)
    risk = predict(tr, te)
    return {"cv": pd.DataFrame(rows), "t": P2.metrics(y_tr, te, risk), "t_risk": risk,
            "t_pred": float(risk.mean()) if is_prob else float("nan")}


def boot_diff_c(te: pd.DataFrame, r1: np.ndarray, r0: np.ndarray) -> tuple[float, float]:
    rng = np.random.default_rng(SEED)
    e, t = (te.ntr_event == 1).values, te.ntr_time.values
    d = []
    for _ in range(N_BOOT):
        i = rng.integers(0, len(te), len(te))
        d.append(concordance_index_censored(e[i], t[i], r1[i])[0] - concordance_index_censored(e[i], t[i], r0[i])[0])
    return tuple(np.percentile(d, [2.5, 97.5]))


def calibration_update(c: pd.DataFrame) -> list[str]:
    """絕對風險能不能修正：用新年代較早的病人（2013–2015）更新，在更晚的病人（2016–2018）上驗證。"""
    trx = c[c.source == "X"]
    y = c[c.source == "Y"]
    early, late = y[y.op_year < 2016].reset_index(drop=True), y[y.op_year >= 2016].reset_index(drop=True)
    ev, tm = (late.ntr_event == 1).values, late.ntr_time.values
    rng = np.random.default_rng(SEED)
    boots = [rng.integers(0, len(late), len(late)) for _ in range(N_BOOT)]
    obs = P2.aj(late, 60)
    obs_b = np.array([P2.aj(late.iloc[b].reset_index(drop=True), 60) for b in boots])
    lo_o, hi_o = np.percentile(obs_b, [2.5, 97.5])
    md = ["## 絕對風險（校準）能不能修正\n",
          "區辨力（C-index）提不上去，但「預測風險偏高」是另一回事，可以用新年代的病人修正。"
          f"做法：模型仍用 2000–2012 年訓練；拿 2013–2015 年的 {len(early)} 位病人（NTR {int((early.ntr_event == 1).sum())}）更新，"
          f"在 2016–2018 年的 {len(late)} 位病人（NTR {int(ev.sum())}）上驗證。\n",
          f"2016–2018 年實際的 5 年 NTR：{obs:.1%}（95% CI {lo_o:.1%}–{hi_o:.1%}）。\n",
          "| 模型 | 更新方式 | C-index | 平均預測 | 預測 ÷ 實際（95% CI） | 預測 ≥ 20% 的比例 |", "|---|---|---|---|---|---|"]
    tert, slopes, refit_note = {}, {}, []
    for nm, feats in (("MT（14 個變項）", MT), ("M0＋ALBI（4 個變項）", M0 + ["albi"])):
        m = P2.fit_cr(trx, feats)
        pe, pl = P2.at(P2.predict_cif(m, early, feats), 60), P2.at(P2.predict_cif(m, late, feats), 60)
        target = P2.aj(early, 60)
        delta = brentq(lambda d: np.mean(1 - (1 - pe) ** np.exp(d)) - target, -5, 5)   # 只調一個參數：整體高低
        # 調兩個參數：整體高低＋高低風險之間的差距（斜率）。斜率由 2013–2015 年的病人估計。
        ze, zl = np.log(-np.log(1 - pe)), np.log(-np.log(1 - pl))
        cs = CoxPHFitter().fit(pd.DataFrame({"T": early.ntr_time.values, "E": (early.ntr_event == 1).astype(int).values, "z": ze}), "T", "E")
        b = float(cs.params_["z"])
        slopes[nm] = (b, *cs.confidence_intervals_.loc["z"].values)
        a = brentq(lambda v: np.mean(1 - np.exp(-np.exp(v + b * ze))) - target, -12, 12)
        variants = {"不更新（目前的做法）": pl, "重新校準（只調整體高低）": 1 - (1 - pl) ** np.exp(delta),
                    "重新校準（整體高低＋斜率）": 1 - np.exp(-np.exp(a + b * zl)),
                    "加入 2013–2015 年重新訓練": P2.at(P2.predict_cif(P2.fit_cr(pd.concat([trx, early], ignore_index=True), feats), late, feats), 60)}
        for how, r in variants.items():
            cidx = concordance_index_censored(ev, tm, r)[0]
            ratio_b = np.array([r[b].mean() for b in boots]) / obs_b
            lo, hi = np.percentile(ratio_b, [2.5, 97.5])
            md.append(f"| {nm} | {how} | {cidx:.3f} | {r.mean():.1%} | {r.mean() / obs:.2f}（{lo:.2f}–{hi:.2f}） | {(r >= 0.20).mean():.0%} |")
            tert[nm, how] = r
        lo, hi = boot_diff_c(late, variants["加入 2013–2015 年重新訓練"], pl)
        refit_note.append(f"{nm} {concordance_index_censored(ev, tm, variants['加入 2013–2015 年重新訓練'])[0] - concordance_index_censored(ev, tm, pl)[0]:+.3f}（{lo:+.3f} 至 {hi:+.3f}）")
    md += ["\n預測 ÷ 實際 = 1 表示絕對風險準確；大於 1 表示高估。重新校準不改變病人的排序，所以 C-index 不變。\n",
           "加入 2013–2015 年重新訓練後，C-index 的變化（配對 bootstrap 95% CI）：" + "；".join(refit_note) + "。\n",
           "MT 模型依預測風險分三等分（2016–2018 年）：\n",
           "| 風險層 | 實際 5 年 NTR | 不更新 | 只調整體高低 | 整體高低＋斜率 |", "|---|---|---|---|---|"]
    r0, r1, r2 = (tert["MT（14 個變項）", k] for k in ("不更新（目前的做法）", "重新校準（只調整體高低）", "重新校準（整體高低＋斜率）"))
    q = np.asarray(pd.qcut(r0, 3, labels=["低", "中", "高"]))
    for g in ("低", "中", "高"):
        mk = q == g
        md.append(f"| {g} | {P2.aj(late[mk], 60):.1%} | {r0[mk].mean():.1%} | {r1[mk].mean():.1%} | {r2[mk].mean():.1%} |")
    md.append("\n由 2013–2015 年估計的斜率（1 表示高低風險的差距剛好；大於 1 表示原模型把差距估得太小）："
              + "；".join(f"{k} {v[0]:.2f}（{v[1]:.2f}–{v[2]:.2f}）" for k, v in slopes.items()) + "。\n")
    hi20 = r0 >= 0.20
    md.append(f"原模型預測 ≥ 20% 的病人（佔 {hi20.mean():.0%}），在 2016–2018 年實際的 5 年 NTR 是 {P2.aj(late[hi20], 60):.1%}；"
              f"其餘病人是 {P2.aj(late[~hi20], 60):.1%}。\n")
    md += ["- 只調整體高低，就能把平均風險修正到接近實際；這個修正是在沒參與校準的病人上驗證的。",
           "- 斜率只靠 2013–2015 年的幾十個事件估計，區間太寬，兩個參數的版本沒有比較好。",
           "- 校準後超過 20% 的病人很少，所以 θ 不適合再用固定的 20%；用相對位置（例如風險最高的四分之一）定義高風險比較穩。",
           "- 加入較新的病人重新訓練，C-index 略升、高估減輕；C-index 的差異還在誤差範圍內（見上方的信賴區間）。\n"]
    return md


def main() -> None:
    c, out, unk = cohorts()
    splits = list(RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED).split(c, c.ntr_event))
    te = c[c.source == "Y"].reset_index(drop=True)
    obs5 = P2.aj(te, 60)
    lit = ["tbs", "afp_gt400", "albi_g2"]
    variants = [
        ("MT（目前，14 個變項）", lambda: evaluate(c, MT, splits)),
        ("M1（目前，17 個變項）", lambda: evaluate(c, M1, splits)),
        ("M0（目前，大小、顆數、AFP）", lambda: evaluate(c, M0, splits)),
        ("M0＋ALBI（4 個變項）", lambda: evaluate(c, M0 + ["albi"], splits)),
        ("MT＋檢驗值各來源內標準化", lambda: evaluate(by_source(c, LABS_T, "z"), MT, splits)),
        ("MT＋檢驗值各來源內轉常態分數", lambda: evaluate(by_source(c, LABS_T, "rank"), MT, splits)),
        ("M1＋檢驗值各來源內轉常態分數", lambda: evaluate(by_source(c, LABS_1, "rank"), M1, splits)),
        ("MT＋檢驗值截尾（1–99 百分位）", lambda: evaluate(winsorize(c, LABS_T), MT, splits)),
        ("MT＋缺值指標", lambda: evaluate(c, MT + ["cp_missing", "nlr_missing"], splits)),
        ("MT＋手術年份", lambda: evaluate(c, MT + ["op_year"], splits)),
        ("MT＋文獻變項（TBS、AFP > 400、ALBI 分級、> 3 cm）", lambda: evaluate(c, MT + lit + ["size_gt3"], splits)),
        ("只用文獻三變項（TBS、AFP > 400、ALBI 分級）", lambda: evaluate(c, lit, splits)),
        ("MT＋訓練時加入超出 Milan 的病人", lambda: evaluate(c, MT + ["milan_out"], splits, extra=out)),
        ("MT＋型態不明者全當可移植復發", lambda: evaluate(c, MT, splits, unk=unk, mode="tr")),
        ("MT＋型態不明者多重插補", lambda: evaluate(c, MT, splits, unk=unk, mode="mi")),
        ("DeepSurv（MT 的 14 個變項）", lambda: evaluate_custom(c, splits, lambda a, b: deepsurv(a, b, MT), False)),
        ("直接對 5 年 CIF 建模（Fine–Gray 類，MT 變項）", lambda: evaluate_custom(c, splits, lambda a, b: pseudo_cif(a, b, MT), True)),
    ]
    res = {}
    for name, fn in variants:
        res[name] = fn()
        print(f"  {name}: CV C {res[name]['cv'].harrell_c.mean():.3f}, 時間外 C {res[name]['t']['harrell_c']:.3f}", flush=True)
    ref = res[variants[0][0]]

    md = ["# P2（不可移植復發）還能不能更好：第二輪測試\n",
          f"族群同主分析：術前符合 Milan 的切除病人 n = {len(c)}（NTR {int((c.ntr_event == 1).sum())}）。"
          "評估方式同 `05_p2_competing.py`。「贏的折數」是 15 折中 C 高於 MT 的折數；"
          "時間外的差異附配對 bootstrap 95% CI。\n",
          f"時間外測試集（來源 Y，n = {len(te)}）實際 5 年 NTR：{obs5:.1%}。\n",
          "| 做法 | CV C（平均 ± SD） | 與 MT 的差 | 贏的折數 | 時間外 C | 與 MT 的差（95% CI） | 時間外 5 年 AUC | 時間外平均預測 |",
          "|---|---|---|---|---|---|---|---|"]
    for name, _ in variants:
        r = res[name]
        d = r["cv"].harrell_c - ref["cv"].harrell_c
        if r is ref:
            dc, dt, wins = "—", "—", "—"
        else:
            lo, hi = boot_diff_c(te, r["t_risk"], ref["t_risk"])
            dc, wins = f"{d.mean():+.3f}", f"{int((d > 0).sum())}/15"
            dt = f"{r['t']['harrell_c'] - ref['t']['harrell_c']:+.3f}（{lo:+.3f} 至 {hi:+.3f}）"
        md.append(f"| {name} | {r['cv'].harrell_c.mean():.3f} ± {r['cv'].harrell_c.std():.3f} | {dc} | {wins} | "
                  f"{r['t']['harrell_c']:.3f} | {dt} | {r['t']['auc60']:.3f} | {'—' if np.isnan(r['t_pred']) else format(r['t_pred'], '.1%')} |")

    # ---- 復發型態不明：兩個來源的差異 ----
    full = pd.read_csv(ROOT / "data_clean" / "lr_clean.csv")
    m = full[(full.milan_in == 1) & (full.time_bad == 0) & full.recur.notna()]
    md += ["\n## 兩個資料來源的復發型態紀錄不同\n",
           "| 來源 | Milan 內人數 | 復發 | 型態不明（被主分析排除） | 已知型態中 NTR 的比例 |", "|---|---|---|---|---|"]
    for s, g in m.groupby("source"):
        rec = g[g.recur == 1]
        known = rec[rec.event_type_unknown == 0]
        md.append(f"| {s}（{'2000–2012' if s == 'X' else '2013–2018'}） | {len(g)} | {len(rec)} | "
                  f"{int(rec.event_type_unknown.sum())}（{rec.event_type_unknown.mean():.0%}） | {(known.ntr_event == 1).mean():.0%} |")
    md.append("\n來源 X 排除了型態不明的復發病人，留下來的人當中 NTR 的比例就偏高，"
              "這是模型高估新年代風險的可能原因之一。上表最後兩列是兩種假設下的結果。\n")

    # ---- 族群效應：全部切除病人 ----
    allc = pd.concat([c, out], ignore_index=True)
    sp = list(RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED).split(allc, allc.ntr_event))
    rows = []
    for tr, te_ in sp:
        dtr, dte = allc.iloc[tr], allc.iloc[te_]
        risk = P2.at(fit_predict(dtr, dte, MT), 60)
        e, t = (dte.ntr_event == 1).values, dte.ntr_time.values
        inn = (dte.milan_out == 0).values
        rows.append({"all": concordance_index_censored(e, t, risk)[0],
                     "in": concordance_index_censored(e[inn], t[inn], risk[inn])[0],
                     "out": concordance_index_censored(e[~inn], t[~inn], risk[~inn])[0]})
    a = pd.DataFrame(rows)
    md += ["## 族群效應：同一組變項，換成全部切除病人\n",
           f"把超出 Milan 的 {len(out)} 位切除病人（NTR {int((out.ntr_event == 1).sum())}）也納入，"
           f"共 {len(allc)} 人，MT 的 14 個變項、同樣的交叉驗證：\n",
           "| 評估的病人 | C-index（平均 ± SD） |", "|---|---|",
           f"| 全部切除病人 | {a['all'].mean():.3f} ± {a['all'].std():.3f} |",
           f"| 其中 Milan 內 | {a['in'].mean():.3f} ± {a['in'].std():.3f} |",
           f"| 其中超出 Milan | {a['out'].mean():.3f} ± {a['out'].std():.3f} |",
           "\n腫瘤大小的範圍越寬，越容易區分。Lima 2023（C 0.68）與 Altaf 2024（AUC 0.72）的摘要都沒有限定 Milan 內，"
           "所以和我們只收 Milan 內的 C 不能直接比；只收 Milan 內的 Zhang 2022 是 0.69（內部驗證，含肝硬化這個變項）。\n"]
    # ---- 各來源內的交叉驗證：新年代的紀錄比較完整，區辨力是否較高 ----
    md += ["## 各資料來源內的交叉驗證\n",
           "| 模型 | 來源 X（2000–2012）內 | 來源 Y（2013–2018）內 |", "|---|---|---|"]
    lit3 = ["tbs", "afp_gt400", "albi_g2"]
    for nm, feats in (("M0（3 個變項）", M0), ("文獻三變項", lit3), ("M0＋ALBI", M0 + ["albi"]), ("MT（14 個變項）", MT)):
        cells = []
        for src in ("X", "Y"):
            cs = c[c.source == src].reset_index(drop=True)
            sps = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED).split(cs, cs.ntr_event)
            v = []
            for tr, te_ in sps:
                dte = cs.iloc[te_]
                risk = P2.at(fit_predict(cs.iloc[tr], dte, feats), 60)
                v.append(concordance_index_censored((dte.ntr_event == 1).values, dte.ntr_time.values, risk)[0])
            cells.append(f"{np.mean(v):.3f} ± {np.std(v, ddof=1):.3f}")
        md.append(f"| {nm} | {cells[0]} | {cells[1]} |")
    nx, ny = c[c.source == "X"], c[c.source == "Y"]
    md.append(f"\n來源 X：{len(nx)} 人、NTR {int((nx.ntr_event == 1).sum())}；來源 Y：{len(ny)} 人、NTR {int((ny.ntr_event == 1).sum())}。\n")
    md += calibration_update(c)
    out_path = ROOT / "outputs" / "p2_more.md"
    out_path.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
