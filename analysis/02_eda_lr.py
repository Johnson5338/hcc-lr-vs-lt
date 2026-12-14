"""
02_eda_lr.py — 切除組探索性分析。

輸入：data_clean/lr_clean.csv（由 01_clean_lr.py 產生）
輸出：outputs/eda_summary.md、outputs/figures/*.png

分析族群（主分析）：術前符合 Milan、事件類型已知、存活時間有效。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import AalenJohansenFitter, KaplanMeierFitter
from lifelines.statistics import multivariate_logrank_test

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "outputs" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
ps.apply()

EVENT_NAMES = {1: "不可移植復發（NTR）", 2: "可移植復發（Milan 內）", 3: "無復發死亡"}

FEATURES = {
    "age": "年齡", "male": "男性", "hbv": "HBsAg 陽性", "hcv": "Anti-HCV 陽性",
    "afp": "AFP (ng/mL)", "platelet": "血小板 (10^9/L)", "wbc": "白血球 (10^9/L)", "nlr": "NLR",
    "bilirubin": "總膽紅素 (mg/dL)", "albumin": "白蛋白 (g/dL)", "albi": "ALBI 分數", "inr": "INR",
    "ast": "AST", "alt": "ALT", "icg_r15": "ICG R15 (%)", "cp_ge6": "Child-Pugh ≥ 6",
    "multi_tumor": "多顆腫瘤（2–3 顆）", "size1_cm": "最大腫瘤徑 (cm)", "ttv_cm3": "總腫瘤體積 (cm³)",
}
BINARY = {"male", "hbv", "hcv", "multi_tumor", "cp_ge6"}


def load_cohort() -> tuple[pd.DataFrame, pd.DataFrame]:
    d = pd.read_csv(ROOT / "data_clean" / "lr_clean.csv")
    cohort = d[(d.milan_in == 1) & (d.event_type_unknown == 0) & (d.time_bad == 0) & d.ntr_event.notna()].copy()
    cohort["ntr_event"] = cohort["ntr_event"].astype(int)
    cohort["multi_tumor"] = (cohort.n_tumor >= 2).astype(float)
    cohort["cp_ge6"] = (cohort.child_pugh >= 6).astype(float).where(cohort.child_pugh.notna())
    return d, cohort


def summarize(s: pd.Series, binary: bool) -> str:
    if binary:
        return f"{s.mean() * 100:.1f}%"
    q = s.quantile([0.25, 0.5, 0.75])
    return f"{q[0.5]:.2f} ({q[0.25]:.2f}–{q[0.75]:.2f})"


def table1(cohort: pd.DataFrame) -> str:
    groups = {"全部": cohort}
    for k, name in EVENT_NAMES.items():
        groups[name] = cohort[cohort.ntr_event == k]
    groups["未復發存活／設限"] = cohort[cohort.ntr_event == 0]
    header = "| 變項 | " + " | ".join(f"{g}<br>n={len(v)}" for g, v in groups.items()) + " | 缺值 % |"
    lines = [header, "|" + "---|" * (len(groups) + 2)]
    for col, label in FEATURES.items():
        cells = [summarize(v[col].dropna(), col in BINARY) for v in groups.values()]
        miss = cohort[col].isna().mean() * 100
        lines.append(f"| {label} | " + " | ".join(cells) + f" | {miss:.1f} |")
    lines.append("\n連續變項：中位數（四分位距）；二元變項：百分比。")
    return "\n".join(lines)


def fig_cif(cohort: pd.DataFrame) -> list[str]:
    """Aalen–Johansen 累積發生率：三種競爭事件。"""
    fig, ax = plt.subplots(figsize=(7, 4.2))
    rows = []
    for i, (k, name) in enumerate(EVENT_NAMES.items()):
        ajf = AalenJohansenFitter(calculate_variance=False, seed=0)
        ajf.fit(cohort.ntr_time, cohort.ntr_event, event_of_interest=k)
        cif = ajf.cumulative_density_.iloc[:, 0]
        cif = cif[cif.index <= 120]
        ax.step(cif.index, cif.values * 100, where="post", color=ps.SERIES[i], label=name)
        at = lambda t: float(cif[cif.index <= t].iloc[-1]) * 100
        rows.append(f"| {name} | {at(24):.1f}% | {at(60):.1f}% | {at(120):.1f}% |")
        ax.annotate(f"{at(120):.0f}%", xy=(120, at(120)), xytext=(4, 0), textcoords="offset points",
                    va="center", fontsize=9, color=ps.TEXT)
    ax.set_xlim(0, 128)
    ax.set_xticks(range(0, 121, 12))
    ax.set_xlabel("切除後月數")
    ax.set_ylabel("累積發生率 (%)")
    ax.set_title(f"符合 Milan 的切除病人：首次事件的累積發生率（n={len(cohort)}）", loc="left")
    ax.legend(loc="upper left")
    fig.savefig(FIG / "01_cif_competing_events.png")
    plt.close(fig)
    return ["| 事件 | 2 年 | 5 年 | 10 年 |", "|---|---|---|---|"] + rows


def fig_post_recurrence_os(cohort: pd.DataFrame) -> str:
    """復發後存活：NTR vs 可移植復發（從復發日起算）。"""
    r = cohort[cohort.ntr_event.isin([1, 2])].copy()
    r["t"] = (r.os_month - r.ntr_time).clip(lower=0)
    fig, ax = plt.subplots(figsize=(7, 4.2))
    out = []
    for i, k in enumerate([1, 2]):
        g = r[r.ntr_event == k]
        km = KaplanMeierFitter().fit(g.t, g.death, label=EVENT_NAMES[k])
        sf = km.survival_function_.iloc[:, 0]
        ax.step(sf.index, sf.values * 100, where="post", color=ps.SERIES[i], label=f"{EVENT_NAMES[k]}（n={len(g)}）")
        s5 = float(km.predict(60)) * 100
        out.append(f"{EVENT_NAMES[k]} 復發後 5 年存活 {s5:.1f}%，中位存活 {km.median_survival_time_:.1f} 月")
    lr = multivariate_logrank_test(r.t, r.ntr_event, r.death)
    ax.set_xlim(0, 120)
    ax.set_xticks(range(0, 121, 12))
    ax.set_ylim(0, 102)
    ax.set_xlabel("復發後月數")
    ax.set_ylabel("整體存活 (%)")
    ax.set_title("復發後存活：超出 Milan 的復發明顯較差", loc="left")
    ax.legend(loc="upper right")
    ax.text(0.99, 0.62, f"log-rank p = {lr.p_value:.1e}", transform=ax.transAxes, ha="right", fontsize=9, color=ps.TEXT_2)
    fig.savefig(FIG / "02_os_after_recurrence.png")
    plt.close(fig)
    return "；".join(out) + f"（log-rank p = {lr.p_value:.1e}）"


def fig_recurrence_timing(cohort: pd.DataFrame) -> str:
    """復發時間分布：NTR 是否偏向早期復發。"""
    bins = np.arange(0, 121, 6)
    fig, ax = plt.subplots(figsize=(7, 3.8))
    out = []
    for i, k in enumerate([1, 2]):
        t = cohort.loc[cohort.ntr_event == k, "ntr_time"]
        ax.hist(t.clip(upper=119.9), bins=bins, histtype="step", linewidth=2, color=ps.SERIES[i],
                label=EVENT_NAMES[k], density=True)
        out.append(f"{EVENT_NAMES[k]}：中位 {t.median():.1f} 月，2 年內占 {(t <= 24).mean() * 100:.0f}%")
    ax.axvline(24, color=ps.TEXT_2, linewidth=1, linestyle="--")
    ax.text(24.5, ax.get_ylim()[1] * 0.92, "2 年", fontsize=9, color=ps.TEXT_2)
    ax.set_xticks(range(0, 121, 12))
    ax.set_xlabel("切除後到復發的月數")
    ax.set_ylabel("密度")
    ax.set_title("不可移植復發較集中在術後早期", loc="left")
    ax.legend(loc="upper right")
    fig.savefig(FIG / "03_recurrence_timing.png")
    plt.close(fig)
    return "；".join(out)


def main() -> None:
    d, cohort = load_cohort()
    md = ["# 切除組探索性分析\n"]
    md.append("## 族群篩選\n")
    md.append(f"- 切除組全部：{len(d)} 列")
    md.append(f"- 術前符合 Milan（大小＋顆數）：{int((d.milan_in == 1).sum())}")
    md.append(f"- 再排除「復發但不知是否超出 Milan」：{int(((d.milan_in == 1) & (d.event_type_unknown == 1)).sum())} 列")
    md.append(f"- 再排除存活時間無效：{int(((d.milan_in == 1) & (d.event_type_unknown == 0) & (d.time_bad == 1)).sum())} 列")
    md.append(f"- 再排除復發狀態缺值：{int(((d.milan_in == 1) & (d.event_type_unknown == 0) & (d.time_bad == 0) & d.ntr_event.isna()).sum())} 列")
    md.append(f"- **主分析族群：{len(cohort)} 人**；追蹤時間中位數 {cohort.os_month.median():.1f} 月\n")
    vc = cohort.ntr_event.value_counts().sort_index()
    md.append("首次事件：" + "、".join(f"{EVENT_NAMES.get(k, '設限')} {v}" for k, v in vc.items()) + "\n")

    md.append("## 累積發生率（Aalen–Johansen，考慮競爭風險）\n")
    md += fig_cif(cohort)
    md.append("\n![累積發生率](figures/01_cif_competing_events.png)\n")

    md.append("## 為什麼 P2 重要：復發後存活\n")
    md.append(fig_post_recurrence_os(cohort) + "\n")
    md.append("![復發後存活](figures/02_os_after_recurrence.png)\n")
    md.append("註：可移植復發組的存活包含部分病人接受補救性移植或其他根治治療的效果；資料中沒有復發後治療欄位。\n")

    md.append("## 復發時間\n")
    md.append(fig_recurrence_timing(cohort) + "\n")
    md.append("![復發時間](figures/03_recurrence_timing.png)\n")

    md.append("## 基本特徵（依首次事件分組）\n")
    md.append(table1(cohort))
    md.append("\n## 兩個資料來源（年代）比較\n")
    by = cohort.groupby("source").agg(n=("pid", "size"), ntr=("ntr_event", lambda s: (s == 1).mean()),
                                      tr=("ntr_event", lambda s: (s == 2).mean()), fu=("os_month", "median"))
    md.append("| 來源 | n | NTR 比例 | 可移植復發比例 | 追蹤中位數（月） |\n|---|---|---|---|---|")
    for s, r in by.iterrows():
        md.append(f"| {s} | {int(r.n)} | {r.ntr * 100:.1f}% | {r.tr * 100:.1f}% | {r.fu:.1f} |")

    out = ROOT / "outputs" / "eda_summary.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
