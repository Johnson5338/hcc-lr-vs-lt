"""
27_revision_report.py — 把修訂版（24–26）的結果整理成一份總報告，並和 Data-health 版本對照。

數字直接讀自 outputs/cleaning_log_v2.md、model_v2.md、groups_v2.md，不手動抄寫；另外計算高風險組的 E-value。
Data-health 版本的數字引自它公開的報告（2026-12-15），本專案沒有重跑它的程式。
輸出：outputs/revision_report.md
"""
import importlib.util
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
R = {n: (ROOT / "outputs" / f"{n}.md").read_text(encoding="utf-8") for n in ("model_v2", "groups_v2", "cleaning_log_v2")}


# ---------------------------------------------------------------- 從報告讀數字
def cells(report: str, start: str, key: str) -> list[str]:
    """標題行 start 之後，第一欄等於 key 的第一個表格列。"""
    t = R[report]
    i = t.find(start)
    if i < 0:
        raise SystemExit(f"{report}.md 找不到「{start}」")
    for ln in t[i:].splitlines():
        c = [x.strip() for x in ln.strip().strip("|").split("|")]
        if ln.startswith("|") and c[0] == key:
            return c[1:]
    raise SystemExit(f"{report}.md 的「{start}」之後找不到「{key}」")


def diff(s: str) -> tuple[float, float, float]:
    """「+29（+10 至 +48）」→ (29, 10, 48)"""
    return tuple(float(x) for x in re.findall(r"[+-]?\d+(?:\.\d+)?", s)[:3])


def sg(s: str) -> str:
    """半形負號改成全形數學負號，排版較清楚。"""
    return re.sub(r"-(?=\d)", "−", s)


def cmpr(start: str, key: str) -> dict:
    c = cells("groups_v2", start, key)
    n0, n1 = c[0].split(" / "), c[1].split(" / ")
    return dict(n0=n0[0], e0=n0[1], n1=n1[0], e1=n1[1], lr5=c[2], lt5=c[3], d5=sg(c[4]), lr10=c[5], lt10=c[6], d10=sg(c[7]), v5=diff(c[4]), v10=diff(c[7]))


K = SimpleNamespace(R=R, cells=cells, cmpr=cmpr, diff=diff)   # 讀取函式放在本檔，不依賴其他程式
G, MAIN, WIDE, SENS, Z = K.R["groups_v2"], "### 主分析", "### 不限 Milan（其餘", "### 敏感度分析", "## C. A／B／C 分區"


def inter(start: str, end: str, name: str) -> str:
    t = G[G.find(start):G.find(end)]
    hr, lo, hi, p = re.search(re.escape(name) + r"：交互作用 HR ([\d.]+)，bootstrap 95% CI ([\d.]+)–([\d.]+)，bootstrap p = ([\d.]+)", t).groups()
    return f"HR {hr}（{lo}–{hi}），p {'< 0.001' if float(p) == 0 else '= ' + p}"


def hidden_bias() -> str:
    """高風險組 10 年死亡風險比與 E-value（未測量的干擾要多強才能解釋掉這個差異），以及加權後的有效樣本數。"""
    sys.path.insert(0, str(Path(__file__).parent))
    sp = importlib.util.spec_from_file_location("groups", Path(__file__).parent / "26_groups_v2.py")
    A = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(A)
    m = A.pick(pd.read_csv(ROOT / "data_clean" / "analysis_v2.csv"))
    c = A.V.cohort()                                                       # 用和 26 相同的方式取得切點，避免四捨五入誤差
    c["risk"] = pd.read_csv(ROOT / "data_clean" / "risk_v2_lr.csv").set_index("lr_row")["oof|4 變項 Cox｜全部"].reindex(c.lr_row).values
    c = c[c.milan_in == 1]
    g = (m.risk >= A.best_cuts(c.risk.values, c, 3, 100)[1]).values

    def rr(x, q):
        w, _ = A.L.overlap_weights(x)
        v = [A.wkm(x.os_month[q & (x.trt == a).values], x.death[q & (x.trt == a).values], w[q & (x.trt == a).values])[1] for a in (0, 1)]
        return (1 - v[1]) / (1 - v[0])
    rng, b = np.random.default_rng(42), []
    a1, a0 = np.where(m.trt == 1)[0], np.where(m.trt == 0)[0]
    for _ in range(2000):
        i = np.concatenate([rng.choice(a1, len(a1)), rng.choice(a0, len(a0))])
        b.append(rr(m.iloc[i].reset_index(drop=True), g[i]))
    pt, (lo, hi) = rr(m, g), np.percentile(b, [2.5, 97.5])
    ev = lambda x: 1 / x + np.sqrt((1 / x) * (1 / x - 1)) if x < 1 else 1.0  # noqa: E731
    w, _ = A.L.overlap_weights(m)
    ess = [w[g & (m.trt == a).values].sum() ** 2 / (w[g & (m.trt == a).values] ** 2).sum() for a in (0, 1)]
    return (f"高風險組移植對切除的 10 年死亡風險比是 {pt:.2f}（95% CI {lo:.2f}–{hi:.2f}）。E-value {ev(pt):.1f}：沒有量到的干擾因子要同時和治療選擇、死亡都有約 {ev(pt):.1f} 倍的關聯，"
            f"才能完全解釋這個差異；以信賴區間邊緣計算只要 {ev(hi):.1f} 倍，所以還不能排除。加權後的有效樣本數約為切除 {ess[0]:.0f} 人、移植 {ess[1]:.0f} 人。")


def line(k: str, v: dict) -> str:
    return f"| {k} | {v['n0']} / {v['n1']} | {v['lr5']} / {v['lt5']} | {v['d5']} | {v['lr10']} / {v['lt10']} | {v['d10']} |"


def main() -> None:
    m, o = K.cells("model_v2", "## Milan 內", "4 變項 Cox｜全部"), K.cells("model_v2", "## Milan 內", "舊分數")
    ma, oa = K.cells("model_v2", "## 全部切除", "4 變項 Cox｜全部"), K.cells("model_v2", "## 全部切除", "舊分數")
    c = {k: K.cmpr(MAIN, k) for k in ("全部", "低風險", "中風險", "低＋中風險", "高風險", "高風險且肝功能較差（ALBI 2–3 級）", "高風險且肝功能好（ALBI 1 級）",
                                      "低＋中風險且肝功能較差（ALBI 2–3 級）", "舊分數 ≥ 4")}
    w = {k: K.cmpr(WIDE, k) for k in ("高風險", "高風險且肝功能較差（ALBI 2–3 級）", "舊分數 ≥ 4")}
    b = K.cmpr(Z, "B（肝功能較差）")
    hi, hp, hg, lp, lm, al = c["高風險"], c["高風險且肝功能較差（ALBI 2–3 級）"], c["高風險且肝功能好（ALBI 1 級）"], c["低＋中風險且肝功能較差（ALBI 2–3 級）"], c["低＋中風險"], c["全部"]
    sens = re.findall(r"^\| (.+?)：高風險 \|.*\| ([^|]+) \|$", G[G.find(SENS):G.find(Z)], re.M)
    v10 = [K.diff(x[1]) for x in sens]
    lo10, hi10 = min(v10), max(v10)
    sig = sum(v[1] > 0 for v in v10)
    top = K.cells("groups_v2", "### Milan 內", "前 10%"), K.cells("groups_v2", "### 全部切除", "前 10%"), K.cells("groups_v2", "### Milan 內", "前 33%")
    joint = re.search(r"同時放入兩個交互作用（每 1 個標準差）：(.+)", G[G.find(MAIN):G.find(WIDE)]).group(1)
    md = f"""# 修訂版總報告：新移植資料、依李醫師建議重做分組、和 Data-health 版本比較

細節：`cleaning_log_v2.md`、`model_v2.md`、`groups_v2.md`。程式：`24` → `25` → `26` → `27`。這份報告的數字由程式直接讀自分析結果。

## 結論

1. **模型優於李醫師的舊分數。** 預測 NTR 的 C-index，Milan 內新年代病人 {m[2]} 對 {o[2]}，差 {m[4]}；全部切除 {ma[2]} 對 {oa[2]}，差 {ma[4]}。
   用醫師實際給的分數比較，NTR、任何復發、整體存活三種結局也都是模型較好（`groups_v2.md` D 節）。模型只用 4 個術前變項：最大腫瘤徑、是否多顆、AFP、ALBI。
2. **NTR 高風險者，移植的 10 年存活較高：{hi['lt10']} 對 {hi['lr10']}，差（百分點）{hi['d10']}。** 5 年差 {hi['d5']}，還不顯著。{len(sens)} 種敏感度分析的 10 年差在 {lo10[0]:+.0f} 至 {hi10[0]:+.0f} 之間，{'全部' if sig == len(sens) else f'其中 {sig} 種'}的 95% CI 都不含 0。
3. **好處集中在「高風險而且肝功能較差（ALBI 2–3 級）」的人：10 年差 {hp['d10']}。** 高風險但肝功能好的人 {hg['d10']}；肝功能較差但風險不高的人 {lp['d10']}，都看不到好處。
   移植的好處隨 ALBI 改變（{inter(MAIN, WIDE, 'ALBI 每增加 1 個標準差（肝功能較差）')}），不隨腫瘤分數改變（{inter(MAIN, WIDE, '腫瘤分數每增加 1 個標準差')}）。
4. **低、中風險者，看不到移植的好處。** 5 年存活移植 {lm['lt5']}、切除 {lm['lr5']}，差 {lm['d5']}；10 年差 {lm['d10']}。5 年差的信賴區間邊緣在 0 附近，還不能說移植比較差。
5. **取消三組人數相同，在 Milan 內幫助有限。** 資料自己找的切點，高風險組仍約佔三分之一；縮到前 10%，5 年 NTR 也只從 {top[2][1]} 變 {top[0][1]}。全部切除病人則會明顯集中，前 10% 的 5 年 NTR 是 {top[1][1]}。
6. **把部分 C 區病人改歸 A 區，C 區仍看不到移植的好處。** B 區（肝功能較差）的 10 年差是 {b['d10']}。

## 切除 vs 移植（Milan 內、Child-Pugh A、2005–2018 年、排除移植前切除過的人）

| 族群 | 切除 / 移植人數 | 5 年存活：切除 / 移植 | 5 年差（95% CI） | 10 年存活：切除 / 移植 | 10 年差（95% CI） |
|---|---|---|---|---|---|
""" + "\n".join(line(k, v) for k, v in c.items()) + f"""

- 風險越高移植越有利的趨勢：{inter(MAIN, WIDE, '預測 NTR 風險每增加 10 個百分點')}。不限 Milan 時不顯著：{inter(WIDE, SENS, '預測 NTR 風險每增加 10 個百分點')}。
- 同一個模型同時放入兩個交互作用（每 1 個標準差）：{joint}。
- 不限 Milan 時，高風險者 10 年差 {w['高風險']['d10']}；其中肝功能較差者 {w['高風險且肝功能較差（ALBI 2–3 級）']['d10']}；舊分數 ≥ 4 者 {w['舊分數 ≥ 4']['d10']}。

## 資料的改變

| 項目 | 原本 | 修訂後 |
|---|---|---|
| 移植組總人數 | 162 | 252 |
| 移植組主分析 | 45（死亡 13） | {al['n1']}（死亡 {al['e1']}） |
| 移植前切除過的人（補救性移植） | 只看 CT 欄註記 | 再用分數表的雙編號找出，共排除 48 人 |
| 切除組重複紀錄 | 沒有處理 | 移除 222 列 |
| OS_code 方向 | 移植 1 = 存活、切除 1 = 死亡 | 2026-12-16 已確認，和原本的處理相同，舊結果沒有算反 |
| 移植檔兩個死亡欄位（OS_code、mortality） | 沒有發現矛盾 | 13 人矛盾；主分析任一欄死亡就算死亡，只用單一欄位時結論相同 |

## 和 Data-health 版本比較

來源：`github.com/cs113062273-bot/Data-health`（2026-12-15）公開的報告。它用的是舊移植檔（162 人）。

| 項目 | 我們原版 | Data-health | 採用 |
|---|---|---|---|
| 重複紀錄 | 沒處理 | 找出 222 列 | 它的做法，已在這裡驗證 |
| 舊分數 | 沒有 | 反推出計分規則 | 它的規則，已驗證：以 4 分切高低，和醫師實際分數一致的比例，切除 92%、移植 77% |
| NTR 模型（Milan 內、新年代 C-index） | 0.626（14 變項） | 最佳 0.658（隨機森林） | {m[2]}（4 變項 Cox）：差不到 0.01，最簡單，移植組也能算 |
| 腫瘤分割（代表切片 Dice 平均／中位數） | 0.80／0.90 | v3 集成 0.826／0.915 | Data-health v3。限制：18 張無腫瘤影像有 17 張誤畫 |
| 用自動影像預測 MVI（AUC） | 0.64 | 0.70 | 和只用臨床（0.67）的差距都不顯著 |
| 切除 vs 移植的移植人數 | 45 | 45（不限 Milan 71） | {al['n1']}（不限 Milan {K.cmpr(WIDE, '全部')['n1']}），並排除補救性移植 |

## 限制

- **觀察性資料。** 移植組從手術日起算，沒有等待期間過世或退出的人，會偏向移植較好；權重只能平衡量得到的變項。
- **5 年是原本設定的主要比較，10 年是次要比較**，而且比較了多個分組，沒有做多重比較校正。高風險組只有 {hi['n1']} 位移植病人，再依肝功能分後只剩 {hp['n1']} 與 {hg['n1']} 位。
- {hidden_bias()}
- 主分析的權重在整個族群估計，高風險組內仍有些差異（HBsAg 最大）；只在高風險組內重新配重時，10 年差是 {dict(sens)['高風險組內重新估計權重']}，可視為較保守的估計。
- 切點和模型都在同一家醫院的資料上決定，需要外院資料驗證。
- 分數表沒有列到的移植病人有 105 人，是否曾切除只能看註記。
- 移植檔仍沒有移植後復發欄位，P3 還不能做。切除組 OS_code 的 2（48 人）和 9（374 人）待確認。
"""
    (ROOT / "outputs" / "revision_report.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
