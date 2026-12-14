"""
07_decision_rule.py — 把簡報第 16 頁的決策規則寫成程式，套到切除組與移植組，看建議結果與實際結局。

規則（簡報）：
    if P3 > τ:              # 移植後復發機率不可接受
        return LR if P4 < λ else 其他治療
    elif P2 > θ or P4 ≥ λ:  # 切除後可能失去移植機會，或肝功能不足
        return LT
    else:
        return LR           # 復發時再評估補救移植

目前資料能做到的版本：
  P2  MT 競爭風險模型的「5 年 NTR 機率」（05_p2_competing.py；切除組用 out-of-fold 預測）
  P3  移植組沒有復發資料 → 用 Metroticket 2.0 標準代替：不符合 = P3 > τ
      （簡報建議 τ 參考 Metroticket 2.0 的 5 年 HCC 相關存活約 70%）
  P4  沒有切除後肝衰竭的標籤 → 暫用肝功能條件代替：Child-Pugh ≥ 7、ALBI grade 3，或 ICG R15 > 20%
      （移植組沒有 ICG）。這是佔位設定，需要 ISGLS grade B/C 肝衰竭資料才能校準 λ。
  θ   依 decision curve，模型在 θ ≈ 10–23% 時優於「全部移植」與「全部切除」；主設定 θ = 20%，另列 15%、25%。

輸出：outputs/decision_rule.md、outputs/figures/09_decision_map.png
"""
import importlib.util
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from lifelines import AalenJohansenFitter, KaplanMeierFitter

sys.path.insert(0, str(Path(__file__).parent))
import plot_style as ps  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
DC = ROOT / "data_clean"
FIG = ROOT / "outputs" / "figures"
ps.apply()
THETAS = (0.15, 0.20, 0.25)
THETA = 0.20
ALBI_G3 = -1.39


def metroticket_in(afp: pd.Series, max_size: pd.Series, n: pd.Series) -> pd.Series:
    s = max_size + n
    ok = np.select([afp < 200, afp < 400, afp < 1000], [s <= 7, s <= 5, s <= 4], default=False)
    return pd.Series(np.where(afp.notna() & s.notna(), ok, True), index=afp.index)  # 缺值時不排除


def liver_poor(d: pd.DataFrame) -> pd.Series:
    icg = d["icg_r15"] if "icg_r15" in d else pd.Series(np.nan, index=d.index)
    return (d.child_pugh >= 7) | (d.albi > ALBI_G3) | (icg > 20)


def recommend(p2: pd.Series, mt_in: pd.Series, poor: pd.Series, theta: float) -> pd.Series:
    rec = np.where(~mt_in, np.where(poor, "其他治療", "LR"), np.where((p2 >= theta) | poor, "LT", "LR"))
    return pd.Series(rec, index=p2.index)


def aj_at(t, e, k, at=60):
    a = AalenJohansenFitter(calculate_variance=False, seed=0).fit(t, e, event_of_interest=k)
    s = a.cumulative_density_.iloc[:, 0]
    return float(s[s.index <= at].iloc[-1])


def km_at(t, e, w=None, at=60):
    return float(KaplanMeierFitter().fit(t, e, weights=w).survival_function_at_times(at).iloc[0])


def load_06():
    spec = importlib.util.spec_from_file_location("lrlt", Path(__file__).parent / "06_lr_vs_lt.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main() -> None:
    lr = pd.read_csv(DC / "lr_clean.csv")
    s = pd.read_csv(DC / "p2_scores_lr.csv")
    lr = lr.loc[s.lr_row].reset_index(drop=True).assign(ntr60=s.ntr60.values)
    lt = pd.read_csv(DC / "lt_clean.csv").merge(pd.read_csv(DC / "p2_scores_lt.csv"), on="lt_no")
    lt = lt[(lt.milan_in == 1) & (lt.salvage_lt == 0)].reset_index(drop=True)
    for d in (lr, lt):
        d["mt_in"] = metroticket_in(d.afp, d.max_size_cm, d.n_tumor)
        d["poor"] = liver_poor(d)
        for th in THETAS:
            d[f"rec_{int(th * 100)}"] = recommend(d.ntr60, d.mt_in, d.poor, th)
    rec = f"rec_{int(THETA * 100)}"

    md = ["# 決策規則：把 P2、P3、P4 組合成治療建議\n",
          "規則來自簡報第 16 頁。目前資料只能直接建模 P2，P3 和 P4 先用替代條件（見腳本開頭說明）。\n",
          "## 各條件的人數（Milan 內）\n",
          "| 條件 | 切除組 | 移植組 |", "|---|---|---|",
          f"| 不符合 Metroticket 2.0（P3 > τ） | {int((~lr.mt_in).sum())}（{(~lr.mt_in).mean():.0%}） | "
          f"{int((~lt.mt_in).sum())}（{(~lt.mt_in).mean():.0%}） |",
          f"| 肝功能條件（P4 ≥ λ 的佔位設定） | {int(lr.poor.sum())}（{lr.poor.mean():.0%}） | "
          f"{int(lt.poor.sum())}（{lt.poor.mean():.0%}） |",
          f"| 預測 5 年 NTR ≥ 20%（P2 > θ） | {int((lr.ntr60 >= THETA).sum())}（{(lr.ntr60 >= THETA).mean():.0%}） | "
          f"{int((lt.ntr60 >= THETA).sum())}（{(lt.ntr60 >= THETA).mean():.0%}） |",
          "\n## 不同 θ 下的建議分布\n",
          "| θ | 切除組：建議 LR / LT / 其他 | 移植組：建議 LR / LT / 其他 |", "|---|---|---|"]
    for th in THETAS:
        c = f"rec_{int(th * 100)}"
        f = lambda d: " / ".join(f"{(d[c] == k).mean():.0%}" for k in ("LR", "LT", "其他治療"))
        md.append(f"| {th:.0%} | {f(lr)} | {f(lt)} |")

    # ---- 切除組：依建議分組的實際結局（out-of-fold，可當作外部檢查） ----
    md += ["\n## 切除組實際結局，依規則建議分組（θ = 20%）\n",
           "這些人實際上都接受了切除。如果規則有用，「建議 LT」那組切除後應該有比較多的不可移植復發。\n",
           "| 建議 | n | 5 年 NTR | 5 年可移植復發 | 5 年無復發死亡 | 5 年 OS |", "|---|---|---|---|---|---|"]
    for k in ("LR", "LT", "其他治療"):
        g = lr[lr[rec] == k]
        if len(g) < 5:
            continue
        md.append(f"| {k} | {len(g)} | {aj_at(g.ntr_time, g.ntr_event, 1):.0%} | {aj_at(g.ntr_time, g.ntr_event, 2):.0%} | "
                  f"{aj_at(g.ntr_time, g.ntr_event, 3):.0%} | {km_at(g.os_month, g.death):.0%} |")
    hi = lr[lr[rec] == "LT"]
    ntr_hi = aj_at(hi.ntr_time, hi.ntr_event, 1)
    md.append(f"\n**器官成本：** 若「建議 LT」的人都改做移植，每 100 個移植可以避免約 {ntr_hi * 100:.0f} 次不可移植復發"
              f"（約每 {1 / ntr_hi:.1f} 個移植避免 1 次）。代價是這組中有 "
              f"{(1 - ntr_hi) * 100:.0f}% 的人原本切除後就不會發生 NTR。\n")

    # ---- 合併兩組：建議 LT 的人，實際做 LT 和做 LR 的存活（overlap 加權，2005–2018） ----
    m06 = load_06()
    d_all = m06.build()
    d = d_all[(d_all.op_year >= m06.ERA[0]) & (d_all.op_year < m06.ERA[1])].reset_index(drop=True)
    w, _ = m06.overlap_weights(d)
    # build() 不保留 Metroticket 與肝功能欄位，所以只依 P2 判斷（兩組 P4 條件都很少）
    hi_mask = (d.ntr60 >= THETA).values
    md += ["## 規則選出的「建議 LT」族群，實際做 LT 與 LR 的存活（overlap 加權，2005–2018 年）\n",
           "| 族群 | LR n | LT n | 加權 LR 5 年 OS | 加權 LT 5 年 OS | 差異 |", "|---|---|---|---|---|---|"]
    for name, mk in [("預測 5 年 NTR ≥ 20%（建議 LT）", hi_mask), ("預測 5 年 NTR < 20%（建議 LR）", ~hi_mask)]:
        sub, ws = d[mk], w[mk]
        a, b = (sub.trt == 0).values, (sub.trt == 1).values
        s0, s1 = km_at(sub.os_month[a], sub.death[a], ws[a]), km_at(sub.os_month[b], sub.death[b], ws[b])
        md.append(f"| {name} | {a.sum()} | {b.sum()} | {s0:.0%} | {s1:.0%} | {(s1 - s0) * 100:+.0f} 百分點 |")
    md.append("\n移植組人數很少，這個比較只能看方向。拿到 210–220 位移植病人的資料後，重跑即可更新。\n")
    md.append("![決策地圖](figures/09_decision_map.png)\n")
    md += ["## 需要臨床團隊決定或補資料的地方\n",
           "- **θ：** 願意用幾個移植去換一次避免的 NTR。θ = 20% 約等於「每 4–5 個移植避免 1 次 NTR」。這需要考慮器官分配的倫理，不是純統計問題。",
           "- **τ：** 目前用 Metroticket 2.0 的標準代替。若能取得移植後復發資料，就能直接建 P3 模型。",
           "- **λ：** 需要切除後肝衰竭（ISGLS grade B/C）的標籤。目前的肝功能條件只是佔位設定。",
           "- **進階版：** 簡報提到可以用「預期存活增益 − 器官成本」的效用函數取代硬閾值。"
           "做這件事需要可靠的 LT 對 LR 個人化效果估計，也就需要更多移植病人。"]
    fig_map(lr, lt)
    out = ROOT / "outputs" / "decision_rule.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


def fig_map(lr: pd.DataFrame, lt: pd.DataFrame) -> None:
    """簡報第 13 頁的兩軸示意圖，換成真實病人：橫軸 = 惡性度（預測 5 年 NTR），縱軸 = 肝功能（ALBI）。"""
    fig, ax = plt.subplots(figsize=(8, 5.4))
    for d, color, name, size, alpha in [(lr, ps.SERIES[0], "切除病人", 10, 0.35), (lt, ps.SERIES[1], "移植病人", 26, 0.9)]:
        ok = d.mt_in
        ax.scatter(d.ntr60[ok] * 100, d.albi[ok], s=size, color=color, alpha=alpha, linewidth=0, label=name)
        ax.scatter(d.ntr60[~ok] * 100, d.albi[~ok], s=size + 8, facecolor="none", edgecolor=color, alpha=0.9,
                   linewidth=1)
    ax.axvline(THETA * 100, color=ps.TEXT, linewidth=1.2, linestyle="--")
    ax.axhline(-2.60, color=ps.TEXT_2, linewidth=1, linestyle=":")
    box = dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.85)
    ax.text(THETA * 100 + 0.4, -1.45, "θ = 20%", fontsize=9, color=ps.TEXT, va="top", bbox=box)
    ax.text(41, -2.62, "ALBI grade 1 / 2 分界", fontsize=8.5, color=ps.TEXT_2, va="top", ha="right")
    ax.text(1, -3.93, "A：惡性度低、肝功能好\n→ 切除，復發多可補救移植", fontsize=9, color=ps.TEXT, va="bottom", bbox=box)
    ax.text(THETA * 100 + 1, -3.93, "C：切除後不可移植復發風險高\n→ 傾向移植", fontsize=9, color=ps.TEXT, va="bottom",
            bbox=box)
    ax.text(1, -1.45, "B：肝功能差 → 移植", fontsize=9, color=ps.TEXT, va="top", bbox=box)
    ax.set_xlim(0, 42)
    ax.set_ylim(-4.0, -1.4)
    ax.set_xlabel("惡性度：預測「如果切除」的 5 年不可移植復發機率 (%)")
    ax.set_ylabel("肝功能：ALBI 分數（越高越差）")
    ax.set_title("簡報的兩軸決策圖，套上真實病人（Milan 內）", loc="left")
    handles = [Line2D([], [], marker="o", linestyle="", color=ps.SERIES[0], alpha=0.6, label="切除病人"),
               Line2D([], [], marker="o", linestyle="", color=ps.SERIES[1], label="移植病人"),
               Line2D([], [], marker="o", linestyle="", markerfacecolor="none", markeredgecolor=ps.TEXT_2,
                      label="空心：不符合 Metroticket 2.0（D 區：P3 > τ）")]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(0, -0.13), ncol=3, fontsize=9)
    fig.savefig(FIG / "09_decision_map.png")
    plt.close(fig)


if __name__ == "__main__":
    main()
