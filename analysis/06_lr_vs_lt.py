"""
06_lr_vs_lt.py — 兩階段分析的第二階段：依切除後 NTR 風險分層，比較切除（LR）與移植（LT）的整體存活（OS）。

輸入：data_clean/lr_clean.csv、lt_clean.csv、p2_scores_lr.csv、p2_scores_lt.csv（05_p2_competing.py 產生）
輸出：outputs/lr_vs_lt.md、outputs/figures/08_os_lr_vs_lt_by_stratum.png、data_clean/analysis_lr_lt.csv

族群
  LR：術前符合 Milan 的切除病人（同 P2 模型）。OS 從切除日起算，屬於「先切除」策略的 ITT，
      之後接受補救性移植的人仍算在 LR。
  LT：Initial CT 符合 Milan、且先前沒切除過的移植病人（補救性移植屬於「先切除」策略，排除）。
  主分析：只取兩組年代重疊的 2005–2018 年手術；敏感度分析：納入全部年份的移植病人。
分層：MT 模型預測的「如果切除，5 年 NTR 機率」，切點為切除組三分位（低 / 中 / 高）。
校正：傾向分數（logistic：年齡、性別、B/C 肝、log AFP、ALBI、血小板、Child-Pugh ≥ 6、多顆、最大徑、手術年份），
      overlap weights（LT 權重 1 − ps，LR 權重 ps）。這種權重讓模型內的共變項平均值在兩組完全相等，
      且不會因極端傾向分數而爆掉（移植組只有切除組的 1/20 到 1/30，所以選它而不是 IPTW）。
結果：加權 Kaplan–Meier 的 5 年 OS、差異的 bootstrap 95% CI、加權 Cox HR（robust SE），
      以及「治療 × 連續 NTR 風險」交互作用。
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter, KaplanMeierFitter
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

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
ERA = (2005, 2019)  # 主分析的手術年份範圍 [2005, 2019)
STRATA = ["低", "中", "高"]
PS_COVS = ["age", "male", "hbv", "hcv", "log_afp", "albi", "platelet", "cp_ge6", "multi_tumor", "max_size_cm", "op_year"]
LABELS = {"age": "年齡", "male": "男性", "hbv": "HBsAg 陽性", "hcv": "Anti-HCV 陽性", "log_afp": "log10 AFP",
          "albi": "ALBI 分數", "platelet": "血小板", "cp_ge6": "Child-Pugh ≥ 6", "multi_tumor": "多顆腫瘤",
          "max_size_cm": "最大腫瘤徑", "op_year": "手術年份", "ntr60": "預測 5 年 NTR"}


def build() -> pd.DataFrame:
    lr = pd.read_csv(DC / "lr_clean.csv")
    s = pd.read_csv(DC / "p2_scores_lr.csv")
    lr = lr.loc[s.lr_row].reset_index(drop=True).assign(ntr60=s.ntr60.values, ntr_stratum=s.ntr_stratum.values)
    lr["trt"] = 0
    lt = pd.read_csv(DC / "lt_clean.csv").merge(pd.read_csv(DC / "p2_scores_lt.csv"), on="lt_no")
    lt = lt[(lt.milan_in == 1) & (lt.salvage_lt == 0)].copy()
    lt["trt"] = 1
    d = pd.concat([lr, lt], ignore_index=True)
    d["multi_tumor"] = (d.n_tumor >= 2).astype(float)
    d["cp_ge6"] = (d.child_pugh >= 6).astype(float).where(d.child_pugh.notna())
    d["os_month"] = d.os_month.clip(lower=0.1)
    keep = ["trt", "age", "male", "hbv", "hcv", "log_afp", "albi", "platelet", "cp_ge6", "multi_tumor", "max_size_cm",
            "op_year", "ntr60", "ntr_stratum", "os_month", "death"]
    return d[keep].dropna(subset=["os_month", "death", "op_year"])


def overlap_weights(d: pd.DataFrame) -> np.ndarray:
    X = d[PS_COVS].fillna(d[PS_COVS].median())
    X = StandardScaler().fit_transform(X)
    p = LogisticRegression(penalty=None, max_iter=5000).fit(X, d.trt).predict_proba(X)[:, 1]
    return np.where(d.trt == 1, 1 - p, p), p


def km_at(d: pd.DataFrame, w: np.ndarray, t: float = 60):
    k = KaplanMeierFitter().fit(d.os_month, d.death, weights=w)
    return float(k.survival_function_at_times(t).iloc[0]), k


def smd(d: pd.DataFrame, w: np.ndarray | None, col: str) -> float:
    x = d[col].fillna(d[col].median()).values
    w = np.ones(len(d)) if w is None else w
    a, b = d.trt.values == 1, d.trt.values == 0
    m1, m0 = np.average(x[a], weights=w[a]), np.average(x[b], weights=w[b])
    v1, v0 = np.average((x[a] - m1) ** 2, weights=w[a]), np.average((x[b] - m0) ** 2, weights=w[b])
    return (m1 - m0) / np.sqrt((v1 + v0) / 2) if v1 + v0 > 0 else 0.0


def cox_hr(d: pd.DataFrame, w: np.ndarray) -> tuple[float, float, float, float]:
    df = pd.DataFrame({"T": d.os_month.values, "E": d.death.values, "lt": d.trt.values, "w": w})
    c = CoxPHFitter().fit(df, "T", "E", weights_col="w", robust=True)
    s = c.summary.loc["lt"]
    return s["exp(coef)"], s["exp(coef) lower 95%"], s["exp(coef) upper 95%"], s["p"]


def analyze(d: pd.DataFrame, label: str) -> tuple[list[str], dict]:
    w, p = overlap_weights(d)
    subsets = {"全部": np.ones(len(d), bool), **{f"{g}風險": (d.ntr_stratum == g).values for g in STRATA}}
    rng = np.random.default_rng(SEED)
    boot = {k: [] for k in subsets}
    for _ in range(N_BOOT):
        idx = np.concatenate([rng.choice(np.where(d.trt == a)[0], (d.trt == a).sum()) for a in (0, 1)])
        b = d.iloc[idx].reset_index(drop=True)
        wb, _ = overlap_weights(b)
        for k, m in subsets.items():
            mb = m[idx]
            try:
                o = [km_at(b[mb & (b.trt == a).values], wb[mb & (b.trt == a).values])[0] for a in (1, 0)]
                boot[k].append(o[0] - o[1])
            except Exception:
                pass
    rows, curves = [], {}
    for k, m in subsets.items():
        sub, ws = d[m], w[m]
        n1, n0 = int((sub.trt == 1).sum()), int((sub.trt == 0).sum())
        e1, e0 = int(sub[sub.trt == 1].death.sum()), int(sub[sub.trt == 0].death.sum())
        raw = [km_at(sub[sub.trt == a], None)[0] for a in (1, 0)]
        s1, k1 = km_at(sub[sub.trt == 1], ws[(sub.trt == 1).values])
        s0, k0 = km_at(sub[sub.trt == 0], ws[(sub.trt == 0).values])
        lo, hi = np.percentile(boot[k], [2.5, 97.5])
        hr = cox_hr(sub, ws)
        curves[k] = (k0, k1, s0, s1, n0, n1)
        rows.append(f"| {k} | {n0} / {e0} | {n1} / {e1} | {raw[1]:.0%} vs {raw[0]:.0%} | {s0:.0%} | {s1:.0%} | "
                    f"{(s1 - s0) * 100:+.0f} ({lo * 100:+.0f} 至 {hi * 100:+.0f}) | {hr[0]:.2f} ({hr[1]:.2f}–{hr[2]:.2f}) |")
    # 交互作用：治療 × 連續 NTR 風險（每 10 個百分點）
    df = pd.DataFrame({"T": d.os_month.values, "E": d.death.values, "lt": d.trt.values,
                       "ntr10": (d.ntr60.values - d.ntr60.mean()) * 10, "w": w})
    df["lt_x_ntr10"] = df["lt"] * df["ntr10"]
    ci = CoxPHFitter().fit(df, "T", "E", weights_col="w", robust=True).summary
    inter = ci.loc["lt_x_ntr10"]
    head = [f"### {label}\n",
            "| 族群 | LR n / 死亡 | LT n / 死亡 | 未校正 5 年 OS（LR vs LT） | 加權 LR 5 年 OS | 加權 LT 5 年 OS | "
            "差異（百分點，95% CI） | 加權 Cox HR（LT vs LR） |", "|---|---|---|---|---|---|---|---|"]
    tail = [f"\n治療 × 預測 NTR 交互作用（每增加 10 個百分點，LT 相對 LR 的 HR 變為原本的）："
            f"{inter['exp(coef)']:.2f}（{inter['exp(coef) lower 95%']:.2f}–{inter['exp(coef) upper 95%']:.2f}），"
            f"p = {inter['p']:.2f}。小於 1 表示 NTR 風險越高，移植的相對好處越大。\n"]
    return head + rows + tail, {"w": w, "p": p, "curves": curves}


def fig_km(curves: dict, title: str) -> None:
    fig, axes = plt.subplots(1, 4, figsize=(14, 4), sharey=True)
    for ax, (k, (k0, k1, s0, s1, n0, n1)) in zip(axes, curves.items()):
        for km, color, name, s5 in [(k0, ps.SERIES[0], "切除 LR", s0), (k1, ps.SERIES[1], "移植 LT", s1)]:
            sf = km.survival_function_
            sf = sf[sf.index <= 120]
            ax.step(sf.index, sf.iloc[:, 0] * 100, where="post", color=color, label=name)
            ax.annotate(f"{s5:.0%}", xy=(60, s5 * 100), xytext=(4, 6 if color == ps.SERIES[1] else -12),
                        textcoords="offset points", fontsize=9, color=color, fontweight="bold",
                        bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.85))
        ax.axvline(60, color=ps.GRID, linewidth=1)
        ax.set_xlim(0, 120)
        ax.set_xticks(range(0, 121, 24))
        ax.set_ylim(0, 102)
        ax.set_title(f"{k}（LR {n0}、LT {n1}）", loc="left", fontsize=11)
        ax.set_xlabel("術後月數")
    axes[0].set_ylabel("加權整體存活 (%)")
    axes[0].legend(loc="lower left")
    fig.suptitle(title, x=0.01, ha="left", fontsize=12, fontweight="bold", color=ps.TEXT)
    fig.tight_layout()
    fig.savefig(FIG / "08_os_lr_vs_lt_by_stratum.png")
    plt.close(fig)


def main() -> None:
    d_all = build()
    d = d_all[(d_all.op_year >= ERA[0]) & (d_all.op_year < ERA[1])].reset_index(drop=True)
    print(f"main: LR {int((d.trt == 0).sum())}, LT {int((d.trt == 1).sum())}")
    main_rows, res = analyze(d, f"主分析：{ERA[0]}–{ERA[1] - 1} 年手術")
    fig_km(res["curves"], f"依「如果切除的 5 年 NTR 風險」分層：切除 vs 移植的整體存活（overlap 加權，{ERA[0]}–{ERA[1] - 1}）")
    sens_rows, _ = analyze(d_all.reset_index(drop=True), "敏感度分析：納入全部年份（移植組 2005–2024，切除組 2000–2018）")
    d.assign(ps=res["p"], weight=res["w"]).to_csv(DC / "analysis_lr_lt.csv", index=False, encoding="utf-8-sig")

    bal = ["| 變項 | LR 平均 | LT 平均 | SMD 未加權 | SMD 加權 |", "|---|---|---|---|---|"]
    for col in PS_COVS + ["ntr60"]:
        m = d.groupby("trt")[col].mean()
        bal.append(f"| {LABELS[col]} | {m[0]:.2f} | {m[1]:.2f} | {smd(d, None, col):+.2f} | {smd(d, res['w'], col):+.2f} |")
    psd = pd.Series(res["p"]).groupby(d.trt.values).describe()[["min", "50%", "max"]]

    md = ["# 兩階段分析：依切除後 NTR 風險分層，比較切除與移植的整體存活\n",
          "第一階段（`05_p2_competing.py`）替每位病人估計「如果切除，5 年內發生不可移植復發的機率」。"
          "第二階段在每個風險層內，用 overlap weights 平衡兩組術前條件後比較 OS。\n",
          "**這是觀察性資料。** 結果可能受未測量的干擾影響，例如：",
          "- 選擇移植的理由",
          "- 等待名單上脫落的病人（本院 93% 為活體移植，等待時間短，這項偏差較小）",
          "- 移植組年代較新\n",
          "## 平衡（主分析）\n",
          f"傾向分數範圍：LR {psd.loc[0, 'min']:.3f}–{psd.loc[0, 'max']:.3f}（中位 {psd.loc[0, '50%']:.3f}），"
          f"LT {psd.loc[1, 'min']:.3f}–{psd.loc[1, 'max']:.3f}（中位 {psd.loc[1, '50%']:.3f}）。|SMD| < 0.1 視為平衡。\n"]
    md += bal
    md.append("\n移植病人的肝功能較差（ALBI 較高、血小板較低）、腫瘤較小，加權後這些差異都消失。\n")
    md.append("## 結果\n")
    md += main_rows
    md.append("![分層存活曲線](figures/08_os_lr_vs_lt_by_stratum.png)\n")
    md += sens_rows
    md.append("## 解讀與限制\n")
    md.append("- 移植組樣本很小，每層只有十幾位移植病人、死亡數個位數。分層結果的信賴區間都很寬，只能當作方向參考，不能下結論。")
    md.append("- 臨床醫師會重寄 210–220 位移植病人的資料。拿到後重跑 `04`→`05`→`06` 即可更新，流程不需要改。")
    md.append("- 移植組沒有 ICG、AST、ALT，所以分層用的是 MT 模型；它和完整模型的區辨力相近（C 0.63 vs 0.64）。")
    md.append("- 新年代的 NTR 比較少，MT 模型對新年代病人的絕對風險會高估（見 `p2_competing.md`）。"
              "但分層只用到排序，受影響較小。")
    out = ROOT / "outputs" / "lr_vs_lt.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
