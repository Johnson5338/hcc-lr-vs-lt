"""
09_p3_p4_proxy.py — P3、P4 沒有直接標籤，先檢查目前用的替代條件是否合理。

P3（移植後復發）：移植組沒有復發欄位 → 改看移植後整體存活。
    問題：決策規則用「Metroticket 2.0 不符合」當 P3 > τ，這個條件在本院移植病人中是否真的預後較差？
    族群：全部 162 位移植病人（含超出 Milan 與先前切除者，以增加人數）。
P4（切除後肝衰竭）：沒有 ISGLS 肝衰竭欄位 → 改看術後 90 天內死亡（全部切除病人）。
    問題：決策規則用的肝功能條件（Child-Pugh、ALBI、ICG R15）是否和術後早期死亡有關？
    另外影像組有「術後併發症分級」與「院內死亡」可對照。

輸入：data_clean/lt_clean.csv、lr_clean.csv、影像病人臨床資料 去辨識化.xlsx
輸出：outputs/p3_p4_proxy.md、outputs/figures/17_lt_os_by_criteria.png
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import CoxPHFitter, KaplanMeierFitter
from lifelines.statistics import multivariate_logrank_test
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
DC = ROOT / "data_clean"
FIG = ROOT / "outputs" / "figures"
ps.apply()


def km5(t, e):
    k = KaplanMeierFitter().fit(t, e)
    return float(k.survival_function_at_times(60).iloc[0]), k


def p3_section() -> list[str]:
    lt = pd.read_csv(DC / "lt_clean.csv")
    lt["milan_grp"] = lt.milan_in.map({1.0: "Milan 內", 0.0: "超出 Milan"}).fillna("腫瘤資料不明")
    lt["mt_grp"] = lt.metroticket_in.map({1.0: "符合 Metroticket 2.0", 0.0: "不符合"}).fillna("腫瘤資料不明")
    md = [f"## P3 替代：移植後整體存活（全部 {len(lt)} 位移植病人，死亡 {int(lt.death.sum())}）\n",
          "移植組沒有復發日期，只能看死亡。死亡包含 HCC 復發以外的原因，所以這只是 P3 的粗略替代。\n",
          "| 分組 | n | 死亡 | 5 年 OS | log-rank p |", "|---|---|---|---|---|"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, col, order in [(axes[0], "milan_grp", ["Milan 內", "超出 Milan", "腫瘤資料不明"]),
                           (axes[1], "mt_grp", ["符合 Metroticket 2.0", "不符合", "腫瘤資料不明"])]:
        known = lt[lt[col] != "腫瘤資料不明"]
        p = multivariate_logrank_test(known.os_month, known[col], known.death).p_value
        for i, g in enumerate(order):
            sub = lt[lt[col] == g]
            s5, k = km5(sub.os_month, sub.death)
            md.append(f"| {g} | {len(sub)} | {int(sub.death.sum())} | {s5:.0%} | {p:.3f}（前兩組） |" if i == 0 else
                      f"| {g} | {len(sub)} | {int(sub.death.sum())} | {s5:.0%} | |")
            sf = k.survival_function_
            sf = sf[sf.index <= 120]
            color = [ps.SERIES[0], ps.SERIES[1], ps.TEXT_2][i]
            ax.step(sf.index, sf.iloc[:, 0] * 100, where="post", color=color, label=f"{g}（n={len(sub)}）",
                    linestyle="--" if i == 2 else "-", linewidth=1.5 if i == 2 else 2)
        ax.set_xlim(0, 120)
        ax.set_xticks(range(0, 121, 24))
        ax.set_ylim(0, 102)
        ax.set_xlabel("移植後月數")
        ax.legend(loc="lower left")
    axes[0].set_ylabel("整體存活 (%)")
    axes[0].set_title("依 Milan 標準", loc="left")
    axes[1].set_title("依 Metroticket 2.0（決策規則中 P3 > τ 的替代）", loc="left")
    fig.suptitle("移植後整體存活（全部移植病人）", x=0.01, ha="left", fontsize=12, fontweight="bold", color=ps.TEXT)
    fig.tight_layout()
    fig.savefig(FIG / "17_lt_os_by_criteria.png")
    plt.close(fig)

    md.append("\n單變項 Cox（移植後死亡）：\n\n| 變項 | HR (95% CI) | p | n |\n|---|---|---|---|")
    lt["deceased_donor"] = (lt.graft == "大愛全肝").astype(float)
    lt["mt_out"] = 1 - lt.metroticket_in
    lt["milan_out"] = 1 - lt.milan_in
    for col, name in [("mt_out", "不符合 Metroticket 2.0"), ("milan_out", "超出 Milan"), ("log_afp", "log10 AFP（每 1）"),
                      ("max_size_cm", "最大腫瘤徑（每 1 cm）"), ("n_tumor", "腫瘤顆數（每 1 顆）"), ("meld", "MELD（每 1 分）"),
                      ("age", "年齡（每 1 歲）"), ("salvage_lt", "先前切除過（補救性移植）"), ("deceased_donor", "大愛捐贈全肝")]:
        df = lt[["os_month", "death", col]].dropna()
        s = CoxPHFitter().fit(df, "os_month", "death").summary.loc[col]
        md.append(f"| {name} | {s['exp(coef)']:.2f} ({s['exp(coef) lower 95%']:.2f}–{s['exp(coef) upper 95%']:.2f}) | "
                  f"{s['p']:.3f} | {len(df)} |")
    md.append("\n![移植後存活](figures/17_lt_os_by_criteria.png)\n")
    return md


def p4_section() -> list[str]:
    lr = pd.read_csv(DC / "lr_clean.csv")
    d = lr[(lr.time_bad == 0) & lr.os_month.notna()].copy()
    d["d90"] = ((d.death == 1) & (d.os_month <= 3)).astype(int)
    d["albi_grade"] = pd.cut(d.albi, [-np.inf, -2.60, -1.39, np.inf], labels=["1", "2", "3"])
    d["cp_grp"] = pd.cut(d.child_pugh, [0, 5, 6, np.inf], labels=["5", "6", "≥ 7"])
    d["icg_grp"] = pd.cut(d.icg_r15, [-np.inf, 10, 20, np.inf], labels=["< 10%", "10–20%", "> 20%"])
    md = [f"## P4 替代：切除後 90 天內死亡（全部切除病人 n = {len(d)}，90 天內死亡 {int(d.d90.sum())}，"
          f"{d.d90.mean():.1%}）\n",
          "沒有 ISGLS 肝衰竭欄位。90 天內死亡多半來自肝衰竭或手術併發症，可以當作 P4 最嚴重端的粗略替代。\n",
          "| 肝功能指標 | 分組 | n | 90 天死亡 | 比例 |", "|---|---|---|---|---|"]
    for col, name in [("albi_grade", "ALBI grade"), ("cp_grp", "Child-Pugh 分數"), ("icg_grp", "ICG R15")]:
        for g, sub in d.groupby(col, observed=True):
            md.append(f"| {name} | {g} | {len(sub)} | {int(sub.d90.sum())} | {sub.d90.mean():.1%} |")
    md.append("\n單一指標區辨 90 天死亡的 AUC：\n\n| 指標 | AUC | n |\n|---|---|---|")
    for col, name in [("albi", "ALBI 分數"), ("icg_r15", "ICG R15"), ("child_pugh", "Child-Pugh 分數"),
                      ("bilirubin", "總膽紅素"), ("platelet", "血小板（反向）")]:
        s = d[[col, "d90"]].dropna()
        x = -s[col] if col == "platelet" else s[col]
        md.append(f"| {name} | {roc_auc_score(s.d90, x):.2f} | {len(s)} |")
    poor = (d.child_pugh >= 7) | (d.albi > -1.39) | (d.icg_r15 > 20)
    md.append(f"\n決策規則目前的肝功能條件（Child-Pugh ≥ 7、ALBI grade 3 或 ICG R15 > 20%）："
              f"符合者 {int(poor.sum())} 人，90 天死亡 {d.d90[poor].mean():.1%}；"
              f"不符合者 {int((~poor).sum())} 人，{d.d90[~poor].mean():.1%}。\n")

    img = pd.read_excel(ROOT / "影像病人臨床資料 去辨識化.xlsx")
    g = img["gr. Post-op complication"]
    major = g >= 3
    albi = np.log10(img["Bil-T"] * 17.1) * 0.66 + (img["Alb"] * 10) * -0.085
    md.append(f"影像組（2013–2014 年，n = {len(img)}）有術後併發症分級：分級 ≥ 3 的有 {int(major.sum())} 人，"
              f"其中院內死亡 {int(img['H-mortality'][major].sum())} 人。"
              f"他們的 ALBI 中位數 {albi[major].median():.2f}、ICG R15 中位數 {img.ICG_R15_percent[major].median():.1f}%；"
              f"其他人 {albi[~major].median():.2f}、{img.ICG_R15_percent[~major].median():.1f}%。"
              "事件太少，無法建模。\n")
    return md


def main() -> None:
    md = ["# P3、P4 的替代分析\n",
          "目前沒有移植後復發（P3）和切除後肝衰竭（P4）的標籤，決策規則用了替代條件。這裡檢查這些替代條件和現有結局的關係。\n"]
    md += p3_section()
    md += p4_section()
    md += ["## 結論\n",
           "- 這兩項都只是替代分析，正式的 P3、P4 模型需要：",
           "  - 移植後復發日期",
           "  - 切除後肝衰竭（ISGLS grade B/C）",
           "  - 或至少 90 天死亡的原因"]
    out = ROOT / "outputs" / "p3_p4_proxy.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
