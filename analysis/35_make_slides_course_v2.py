"""
35_make_slides_course_v2.py — 完整版課程簡報（修訂版），六個章節：
Introduction、Related Works、Datasets、Methods、Results、Discussion & Conclusion（另有 Appendix）。

和 31_make_slides_course.py 的差別
  臨床部分全部改用修訂版資料：切除組移除 222 列重複紀錄、移植組換成新檔並排除先切除過的人、模型改用 4 變項 Cox、
  加入和李醫師舊分數的比較、10 年存活、肝功能分組、移植策略比較。導論、文獻、影像方法與結果沿用第一版內容。
  只借用 31、32、34 的函式，不會讀取或改動既有的簡報檔。

內容來源
  數字：outputs/groups_v2.md、model_v2.md、cleaning_log_v2.md、course_numbers.json，以及 revised/outputs/*.md（用去重複資料重跑 02、03、08、09）。
        全部由程式讀取；「顯著、看不到好處」等說法用 check() 對照，不成立就中止。
  圖：revised/outputs/figures/01–05、15–17；outputs/figures/10–14、20、22–25。
  Data-health 版本的數字引自它公開的報告（2026-12-15），本專案沒有重跑。

輸出：HCC_LR_vs_LT_課程簡報_修訂版_<日期>.pptx（專案根目錄；也可以在命令列指定輸出路徑）。需先跑 24、25、26、28。
"""
import datetime as dt
import importlib.util
import json
import re
import sys
from pathlib import Path

from lxml import etree
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("revdeck", ROOT / "analysis" / "34_make_slides_revision.py")
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
S, M = K.S, K.M
W, H, MX, SX, SW, SB, WW, WY = M.W, M.H, M.MX, M.SX, M.SW, M.SB, M.WW, M.WY
C, T, S1, S2, DISPLAY = M.C, M.T, M.S1, M.S2, M.DISPLAY
Deck, text, node, arrow, rule, picture, table, chart, stat, img_ratio = (
    M.Deck, M.text, M.node, M.arrow, M.rule, M.picture, M.table, M.chart, M.stat, M.img_ratio)
cells, cmpr, diff, sg, check, two, bullets, GREY = K.cells, K.cmpr, K.diff, K.sg, K.check, K.two, K.bullets, K.GREY
OUT = ROOT / f"HCC_LR_vs_LT_課程簡報_修訂版_{dt.date.today():%Y%m%d}.pptx"
J = json.loads((ROOT / "outputs" / "course_numbers.json").read_text(encoding="utf-8"))
REV = {n: (ROOT / "revised" / "outputs" / f"{n}.md").read_text(encoding="utf-8") for n in ("eda_summary", "baseline_p2", "p1_recurrence", "p3_p4_proxy")}
OLD_FIG, NEW_FIG = ROOT / "outputs" / "figures", ROOT / "revised" / "outputs" / "figures"
REDONE = {"01", "02", "03", "04", "05", "15", "16", "17"}                  # 用去重複資料重畫的圖


def fig_path(n: str) -> Path:
    return next((NEW_FIG if n in REDONE else OLD_FIG).glob(f"{n}_*.png"))


def fig_in(slide, n, *a, **k):
    M.FIG = NEW_FIG if n in REDONE else OLD_FIG
    return M.fig_in(slide, n, *a, **k)


def fig_pair(slide, a, b, y, max_h, gap=0.45):
    """兩張輸出圖並排、等高（同 31，但兩張圖可以來自不同資料夾）。"""
    paths = [fig_path(n) for n, _ in (a, b)]
    rs = [img_ratio(p) for p in paths]
    h = min(max_h, (WW - gap) / sum(rs))
    x = MX + (WW - gap - h * sum(rs)) / 2
    pos = []
    for (n, d), p, r in zip((a, b), paths, rs):
        picture(slide, p, x, y, h=h, name=f"圖 {n}", descr=d)
        pos.append((x, r * h))
        x += r * h + gap
    return pos, h


def assets() -> dict:
    a = M.ASSET
    out = {"hero": a / "hero_24-5.jpg", **{f"m{i}": a / f"method_{i}.jpg" for i in range(1, 5)}, **{f"ph{k}": a / f"phase_79-{k}.jpg" for k in range(1, 7)}}
    return out if all(p.exists() for p in out.values()) else M.make_assets()


def find(report: str, pattern: str) -> tuple:
    m = re.search(pattern, REV[report])
    if m is None:
        raise SystemExit(f"revised/outputs/{report}.md 找不到：{pattern}")
    return m.groups()


pc = lambda x: f"{x:.0%}"  # noqa: E731


def pts(v: dict, d: str, c: str) -> str:
    """course_numbers.json 的差異 → 「+44（+13 至 +71）」"""
    f = lambda x: "0" if round(x) == 0 else sg(f"{round(x):+d}")  # noqa: E731
    return f"{f(v[d])}（{f(v[c][0])} 至 {f(v[c][1])}）"


# ================================================================ 內容

def build(out_path: Path) -> Path:
    A = assets()
    D = Deck()
    D.prs.core_properties.title = "可切除也可移植的肝癌：先切除，還是直接移植？（修訂版）"
    num = lambda t, size, color=C["wine"]: (t, {"size": size, "face": DISPLAY, "bold": True, "color": color})  # noqa: E731
    F, LF, EV, B, P, CE, DE = (J[k] for k in ("lr_flow", "lt_flow", "events", "balance", "policy", "cells", "decision"))
    main_, sens, z = "### 主分析", "### 敏感度分析", "## C. A／B／C 分區"
    al, hi, lm, hg, hp, lp = (cmpr(main_, k) for k in ("全部", "高風險", "低＋中風險", "高風險且肝功能好（ALBI 1 級）", "高風險且肝功能較差（ALBI 2–3 級）",
                                                       "低＋中風險且肝功能較差（ALBI 2–3 級）"))
    G = K.R["groups_v2"]
    tab = G[G.find(main_):G.find("### 不限 Milan（其餘")]
    pval = lambda k: float(re.search(re.escape(k) + r".*?bootstrap p = ([\d.]+)", tab).group(1))  # noqa: E731
    p_risk, p_albi, p_tum = pval("預測 NTR 風險每增加 10 個百分點"), pval("ALBI 每增加 1 個標準差"), pval("腫瘤分數每增加 1 個標準差")
    ci10 = lambda v: v["d10"].split("（")[1].rstrip("）")  # noqa: E731
    ci5 = lambda v: v["d5"].split("（")[1].rstrip("）")  # noqa: E731
    mm, oo = cells("model_v2", "## Milan 內", "4 變項 Cox｜全部"), cells("model_v2", "## Milan 內", "舊分數")
    ma, oa = cells("model_v2", "## 全部切除", "4 變項 Cox｜全部"), cells("model_v2", "## 全部切除", "舊分數")
    dC = diff(mm[4])
    cv = lambda r: float(r[0].split()[0])  # noqa: E731
    grp = J["groups"]
    cut1, cut2 = J["cuts"]
    check(dC[1] > 0, "模型在 Milan 內時間外測試顯著優於舊分數")
    check(hi["v10"][1] > 0 and hi["v5"][1] < 0, "高風險組：10 年差顯著、5 年差不顯著")
    check(hp["v10"][1] > 0 and all(v["v10"][1] < 0 < v["v10"][2] for v in (hg, lp, lm)), "只有高風險而且肝功能較差的人，10 年差的信賴區間不含 0")
    check(CE["lo_good"]["c10"][0] < 0 < CE["lo_good"]["c10"][1], "低、中風險而且肝功能好的人，10 年差的信賴區間包含 0")
    check(p_albi < 0.05 < p_tum and p_risk < 0.05, "移植的好處隨風險與 ALBI 改變，不隨腫瘤分數改變")
    check(int(hp["n1"]) == CE["hi_poor"]["n1"] and abs(hp["v10"][0] - CE["hi_poor"]["d10"]) < 1, "groups_v2.md 與 course_numbers.json 一致")
    # 沿用 34 的區塊時需要的名稱
    lo, mi = cmpr(main_, "低風險"), cmpr(main_, "中風險")
    model, old, modelA, oldA, ip, isig = mm, oo, ma, oa, p_risk, p_risk < 0.05
    log = K.R["cleaning_log_v2"]
    check(all(v["v10"][1] < 0 < v["v10"][2] for v in (lo, mi)), "低、中風險組 10 年差的信賴區間都包含 0")

    # ------------------------------------------------------------ 封面
    D.section("封面")
    s = D.prs.slides.add_slide(D.lay["dark"])
    s.shapes.title.text = "可切除也可移植的肝癌：\v先切除，還是直接移植？"
    s.placeholders[1].text = "從 CT 影像的腫瘤分割，\v到手術前找出誰適合直接移植"
    picture(s, A["hero"], 7.35, 0, w=W - 7.35, h=H, name="封面 CT",
            descr="腹部 CT 切片 24-5，黃線是 SegFormer 交叉驗證模型圈出的腫瘤")
    text(s, MX + 0.15, 0.72, 6.0, 0.4, [("課程期末專題", {"size": 15, "color": C["amber"], "bold": True})], name="標籤")
    text(s, MX + 0.15, 5.55, 6.2, 1.3, [
        {"runs": ["資料　林口長庚紀念醫院（去識別化）"], "after": 3},
        {"runs": ["課程指導　Po-Chih Kuo　　臨床指導　Jin-Chiao Lee, MD"], "after": 3},
        "2026 年 12 月"], size=13, color=C["soft"], name="資料與指導")
    cap = node(s, 7.35, H - 0.42, W - 7.35, 0.42, "CT 切片 24-5；黃線是本研究模型圈出的腫瘤（Dice 0.98）", fill=C["tx"],
               line_color=None, size=11.5, color=C["white"], align=PP_ALIGN.RIGHT, margin=0.25, name="影像說明")
    etree.SubElement(cap._element.spPr.find(qn("a:solidFill"))[0], qn("a:alpha"), val="72000")
    s.notes_slide.notes_text_frame.text = (
        "我們的題目是肝癌治療的一個兩難：有些病人的腫瘤切得下來，也符合換肝的條件，那應該先切除，還是直接移植？"
        "專題分兩個階段。比較早做的是影像：讓模型自動在 CT 上找到腫瘤；之後做的是臨床資料：在手術前預測誰切除後會復發到不能移植，再找出誰最適合直接移植。"
        "封面這張是真實的 CT，黃線是我們的模型圈出來的腫瘤，這位病人沒有參與該模型的訓練。")

    # ============================================================ Introduction
    D.section("Introduction")
    s = D.side("同一位病人，\v切除和移植\v都走得通", [
        "腫瘤切得下來，又符合 Milan 移植標準的病人，兩條路都可以選。",
        "目前沒有隨機試驗回答：誰該切除，誰該移植？",
        {"runs": [("Milan 標準：單顆 ≤ 5 cm；或最多 3 顆，每顆 ≤ 3 cm", {"size": 13})], "before": 10}],
        src="課程簡報（Jin-Chiao Lee, MD，2026 年 10 月）；Milan 標準：Mazzaferro 1996",
        notes=(
            "先建立背景。肝癌多半長在已經受損的肝臟。切除只拿掉腫瘤，剩下的病肝還在，以後可能再長新的腫瘤；"
            "移植是整個肝臟換掉，腫瘤和生病的肝臟一起處理，但需要捐贈的肝臟，而且要終身服用抗排斥藥。"
            "Milan 標準是最通用的換肝門檻：單顆不超過 5 公分，或最多三顆、每顆不超過 3 公分。"
            "我們討論的病人都在 Milan 標準內，所以問題不是能不能移植，而是值不值得直接移植。"))
    table(s, SX, 0.72, [1.75, 3.12, 3.11], [
        ["", "肝切除 LR", "肝移植 LT"],
        ["處理範圍", "切掉腫瘤與周邊肝臟", "整個肝臟換掉"],
        ["生病的肝臟", "留著，可能再長新腫瘤", "一起移除"],
        ["器官", "不需要", "需要捐贈的肝臟"],
        ["長期負擔", "低", "終身服用抗排斥藥"],
        ["復發之後", "仍在 Milan 內可補救移植", "選擇有限"]],
        row_hs=[0.7] + [1.0] * 5, size=17, head_size=20, aligns=["l", "l", "l"], bold_cols=(0,),
        head_colors={1: C["lr"], 2: C["lt"]}, name="切除與移植比較")

    s = D.side("先切除的代價：\v復發時可能\v已經不能移植", [
        *stat("28–41%", "文獻中，復發病人屬於 NTR 的比例", 44),
        [("不可移植復發（NTR）", {"bold": True, "color": C["amber"]}),
         "：復發時已超出 Milan 標準，失去補救移植的機會。"],
        "我們要在第一次手術前，預測誰會走到這一步。"],
        src="Zhang 2022（28%）、Fuster-Anglada 2024（35%）、Lima 2023（41%）",
        notes=(
            "先切除看起來保留了選項：復發了再換肝就好，這叫補救性移植。但前提是復發的時候還在 Milan 標準內。"
            "如果復發時腫瘤已經太大、太多，或跑到肝外，就失去移植機會。我們把這種情況叫做不可移植復發，NTR。"
            "三篇文獻的數字是 28% 到 41%，分母都是「已經復發的病人」。"
            "所以關鍵問題是：能不能在第一次手術前，就知道誰會走到 NTR？這些人也許應該直接移植。"))
    a0 = node(s, SX, 3.0, 1.75, 1.1, ["可切除，", "也可移植"], fill=C["wine"], line_color=None, size=17, color=C["white"], bold=True)
    b1 = node(s, SX + 2.45, 0.95, 1.75, 0.85, "直接移植", line_color=C["lt"], size=17, bold=True, lw=2.25)
    b2 = node(s, SX + 2.45, 4.25, 1.75, 0.85, "先切除", line_color=C["lr"], size=17, bold=True, lw=2.25)
    c1 = node(s, SX + 4.95, 0.95, 3.03, 0.85, ["復發率低", "但用掉一個捐贈肝臟"], size=15)
    d1 = node(s, SX + 4.95, 2.75, 3.03, 0.85, ["沒有復發", "保住器官"], size=15)
    d2 = node(s, SX + 4.95, 4.25, 3.03, 0.85, ["復發仍在 Milan 內", "可以補救移植"], size=15)
    d3 = node(s, SX + 4.95, 5.75, 3.03, 0.85, ["復發超出 Milan（NTR）", "失去移植機會"], fill=C["red"], line_color=None, size=15,
              color=C["white"], bold=True)
    for p, q in ((a0, b1), (a0, b2), (b2, d1), (b2, d3)):
        arrow(s, p, q, elbow=True)
    arrow(s, b1, c1)
    arrow(s, b2, d2)

    s = D.wide("分兩個階段，回答三個問題",
               notes=(
                   "這是整個專題的地圖。第一階段比較早做，是影像：用 CT 自動圈出腫瘤，再從腫瘤的樣子預測微血管侵犯，簡稱 MVI。"
                   "MVI 是癌細胞跑進顯微鏡下才看得到的小血管，跟復發關係很大，但要手術後看病理才知道，所以我們想用影像提前預測。"
                   "第二階段是臨床資料，人數多很多：先在切除病人身上學會預測 NTR，再依風險把病人分層，比較切除和移植的存活，最後找出誰最適合直接移植。"
                   "後面每一章都照這個順序，先影像、後臨床。"))
    lanes = [
        (2.1, "1", "影像", "較早完成", [["CT 截圖", "175 位病人"], ["自動圈出", "腫瘤"], ["從腫瘤外觀", "預測 MVI"]],
         ["問題一", "模型能不能自動找到腫瘤，並在術前看出微血管侵犯（MVI）？"]),
        (4.7, "2", "臨床", "接著進行", [["術前臨床資料", (f"切除 {F['p2']:,}、移植 {LF['era']}", {"size": 14})], ["預測切除後的", "NTR 風險"], ["依風險分層", "比較切除與移植"],
                                        ["找出適合", "直接移植的人"]],
         ["問題二、三", "術前能不能預測誰會 NTR？誰最可能受益於直接移植？"])]
    for y, n, ttl, sub, nodes, (qh, qt) in lanes:
        text(s, MX, y - 0.1, 0.75, 1.0, [[num(n, 54, C["red"])]], name=f"階段 {n}")
        text(s, MX + 0.75, y + 0.02, 1.3, 0.9, [{"runs": [(ttl, {"size": 20, "bold": True})], "after": 1},
                                                {"runs": [(sub, {"size": 13, "color": C["muted"]})]}], name=f"階段 {n} 名稱")
        prev = None
        for k, lines in enumerate(nodes):
            b = node(s, 2.65 + k * 2.62, y, 2.2, 0.95, lines, size=15, fill=C["tint"] if k else None,
                     line_color=C["wine"] if k else C["grey"])
            if prev is not None:
                arrow(s, prev, b)
            prev = b
        text(s, 2.65, y + 1.2, 10.1, 0.5, [[(qh + "　", {"bold": True, "color": C["red"]}), qt]], size=17,
             name=f"研究{qh}")
    rule(s, MX, 4.22, WW, (T.ACCENT_5, 0.5), 0.5)

    # ============================================================ Related Works
    D.section("Related Works")
    cw = [2.35, 3.45, 3.7, 2.83]
    s = D.wide("影像：腫瘤分割仍難，MVI 的線索在腫瘤邊緣", stage=S1,
               src="Bilic 2023；Xie 2021；Hu 2017；Xia 2023（完整書目見最後一頁）",
               notes=(
                   "影像相關的研究分兩塊。第一塊是分割。LiTS 是肝腫瘤分割最有名的公開比賽，最好的方法腫瘤 Dice 也只有 0.74，而且只找到一半多的病灶，"
                   "可見腫瘤比肝臟難很多。我們用的 SegFormer 是 2021 年的 Transformer 架構，準確度和運算量的平衡不錯。"
                   "第二塊是用影像預測 MVI。2017 年的統合分析指出，影像上腫瘤邊緣不平整是 MVI 的重要徵象。"
                   "2023 年 Radiology 的四中心研究，單用影像特徵的外部測試 AUC 是 0.72，加上臨床和放射科醫師判讀後才到 0.84。"
                   "這提醒我們兩件事：邊緣很重要，影像也需要和臨床資料結合。"))
    table(s, MX, 1.85, cw, [
        ["研究", "資料與方法", "主要結果", "對我們的意義"],
        [["LiTS 挑戰賽", "（Bilic 2023）"], ["75 種演算法", "CT 訓練 131 例、測試 70 例"], ["腫瘤 Dice 最高 0.74", "病灶召回率最高 0.55"],
         "腫瘤遠比肝臟難分割"],
        [["SegFormer", "（Xie 2021）"], "Transformer 編碼器＋輕量解碼器", "準確度與運算量兼顧", "本研究採用的分割模型"],
        [["邊緣與 MVI", "（Hu 2017）"], "統合分析 11 篇、1,648 例", "腫瘤邊緣不平整，是 MVI 的重要徵象", "邊緣形狀特徵的依據"],
        [["CT radiomics", "（Xia 2023）"], "4 個醫學中心、773 人", ["外部測試 AUC：只用影像 0.72", "加上臨床與影像判讀 0.84"],
         "影像要和臨床資料結合"]],
        row_hs=[0.5] + [1.05] * 4, size=15, aligns=["l"] * 4, bold_cols=(0,), name="影像相關研究")

    s = D.wide("臨床：整體偏向移植，但受益的是特定病人", stage=S2,
               src="Koh 2022；Vitale 2015；Yang 2023；Zhang 2022；Lima 2023；Kim 2025（完整書目見最後一頁）",
               notes=(
                   "臨床研究的大方向：統合分析 35 篇、一萬八千多人，切除的死亡風險是移植的 1.44 倍，復發風險 2.71 倍。"
                   "但 2010 年以後的研究，整體存活的差異就不顯著了，而且平均值沒辦法告訴我們是哪一位病人該移植。"
                   "Vitale 的模擬研究發現，肝功能好的人或已經有 MVI 的人，移植反而沒有好處。Yang 的研究先預測 MVI 風險再比較，"
                   "高風險的人移植好處特別大，這和我們第二階段的想法最接近。"
                   "Zhang 和 Lima 直接在術前預測 NTR，C-index 大約 0.68 到 0.69，是我們 P2 模型最直接的對照。"
                   "Kim 用機器學習選治療，但目標是三年存活，沒有看復發後還能不能移植。"
                   "我們做的事，是把這兩條線接起來：先預測 NTR，再用這個風險分層去比較切除和移植。"))
    table(s, MX, 1.78, cw, [
        ["研究", "資料與方法", "主要結果", "對我們的意義"],
        ["Koh 2022", "統合分析 35 篇、18,421 人", ["切除相對於移植：", "死亡 HR 1.44、復發 HR 2.71"], "平均值答不了「哪一位」"],
        ["Vitale 2015", "1,106 位切除病人，模擬改做移植", "只有 MELD ≥ 10 且沒有 MVI 的人受益", "移植的好處有條件"],
        ["Yang 2023", "切除 905、移植 117 人", ["MVI 高風險者的 5 年存活：", "移植 88%、切除 48%"], "先分風險，再比治療"],
        [["Zhang 2022", "Lima 2023"], ["Milan 內 293 人", "多中心 1,620 人"], ["術前預測 NTR：", "C-index 0.69、0.68"], "和我們的目標相同"],
        ["Kim 2025", "韓國登錄 3,915 人，機器學習", ["依模型選治療：死亡 HR 0.46", "（反事實估計）"], "只看存活，沒看能否補救移植"]],
        row_hs=[0.46] + [0.72] * 5, size=14.5, aligns=["l"] * 4, bold_cols=(0,), name="臨床相關研究")
    text(s, MX, 6.15, WW, 0.5, [[("本研究的位置　", {"bold": True, "color": C["red"]}),
                                 "先預測每個人的 NTR 風險，再依這個風險分層，比較切除與移植。"]], size=17,
         anchor=MSO_ANCHOR.MIDDLE, name="本研究的位置")

    # ============================================================ Datasets
    D.section("Datasets")
    s = D.wide("影像資料：175 位病人、919 張 CT 截圖", stage=S1,
               src="hcc_masks.zip（2026-11-20）README 與 index.csv；outputs/seg_audit.md",
               notes=(
                   "影像組有 175 位病人。上排是同一位病人在同一個位置附近的六張影像，顯影劑的時間點不同，所以亮度差很多，綠線是現有的腫瘤標註。"
                   "標註分三步完成：早期有一個自動分割方法，醫師逐一審閱，認為正確的 77 顆直接採用；其餘 97 顆由醫師圈出位置，再用 Segment Anything 描出邊界；"
                   "最後把這些標註對位到同一位病人的其他影像。"
                   "能放心拿來訓練的有 568 張、169 位病人。有代表切片又有 MVI 病理結果的是 167 人，陽性 49%。"
                   "限制要先講清楚：這些是 JPG 截圖，沒有 CT 的原始數值，也沒有像素大小；腫瘤邊界都還沒有經過醫師確認。"))
    tw = (WW - 5 * 0.12) / 6
    th = tw / 1.22
    for k in range(1, 7):
        picture(s, A[f"ph{k}"], MX + (k - 1) * (tw + 0.12), 1.8, w=tw, h=th, name=f"CT 79-{k}",
                descr=f"病人 79 的第 {k} 張影像，綠線為現有腫瘤標註")
    text(s, MX, 1.8 + th + 0.08, WW, 0.3, "同一位病人、同一位置附近的六張影像（顯影期不同）；綠線是現有標註", size=12.5, color=C["muted"],
         name="影像說明")
    prev = None
    for k, lines in enumerate([["早期自動分割", "醫師勾選正確 77 顆"], ["其餘由醫師圈位置", "SAM 描出邊界 97 顆"],
                               ["對位到其他影像", "共 912 個標註"], ["品質檢查後", "568 張可用於訓練"]]):
        b = node(s, MX + k * 3.2, 4.18, 2.73, 0.9, [{"runs": [(lines[0], {"bold": True})]}, lines[1]], size=14.5,
                 fill=C["tint"] if k == 3 else None, line_color=C["wine"] if k == 3 else C["grey"])
        if prev is not None:
            arrow(s, prev, b)
        prev = b
    for k, (n, cap) in enumerate([("894", "張影像有腫瘤標註（170 位病人）"), ("568", "張用於訓練與驗證（169 位病人）"),
                                  ("167", "位病人有 MVI 病理結果，陽性 49%")]):
        text(s, MX + k * 3.2, 5.38, 2.95, 1.3, [{"runs": [num(n, 38)], "after": 0}, (cap, {"size": 13.5})],
             name=f"影像數字 {k + 1}")
    text(s, MX + 9.6, 5.5, 2.73, 1.2, [{"runs": [("限制", {"bold": True, "color": C["red"], "size": 15})], "after": 3},
                                       ("JPG 截圖，沒有 HU 值與像素大小；邊界未經醫師確認", {"size": 13.5})], name="影像限制")

    s = D.side("臨床資料：\v篩出可以比較的\v兩組病人", [
        {"runs": [("只用手術前就知道的資料", {"bold": True, "color": C["amber"]})], "after": 6},
        {"runs": ["年齡、性別、B／C 型肝炎"], "bullet": C["amber"], "after": 4},
        {"runs": ["腫瘤大小、顆數、體積、AFP"], "bullet": C["amber"], "after": 4},
        {"runs": ["肝功能：ALBI、Child-Pugh"], "bullet": C["amber"], "after": 4},
        {"runs": ["血小板、白血球、NLR、INR"], "bullet": C["amber"], "after": 12},
        (f"切除組追蹤中位數 {F['fu_median']:.0f} 個月", {"size": 14})], stage=S2,
        src="outputs/cleaning_log_v2.md、course_numbers.json，analysis/24_clean_v2.py",
        notes=(
            f"臨床資料分兩組。切除組有 {F['raw']:,} 筆紀錄，其中 {F['dup']} 筆是重複的，移除後剩 {F['unique']:,} 人，術前符合 Milan 標準的有 {F['milan']:,} 人。"
            f"扣掉不知道復發有沒有超出 Milan 的 {F['p2_unknown']} 人，和資料無效的 {F['p1_bad']} 人，剩 {F['p2']:,} 人，用來評估 NTR 的預測。"
            f"另外，為了和移植組公平比較，只取 2005 到 2018 年、肝功能 Child-Pugh A 的 {F['compare']} 人。"
            f"移植組原本 {LF['raw']} 人，符合 Milan 的 {LF['milan']} 人；以前切除過、復發後才移植的人不算直接移植，排除後剩 {LF['no_resection']} 人；"
            f"再要求肝功能 Child-Pugh A、年代和切除組重疊，最後是 {LF['era']} 人。"
            "所有模型只用手術前就知道的變項，這是和臨床團隊開會時定下的原則。"))
    cols = [(SX, "切除組　2000–2018 年", C["lr"], [(f"{F['raw']:,} 筆", "全部切除紀錄"), (f"{F['unique']:,} 人", "移除重複紀錄"), (f"{F['milan']:,} 人", "術前符合 Milan")],
             [[f"重複紀錄 {F['dup']}"], [f"超出 Milan {F['beyond']}", f"無法判斷 {F['unk']}"]]),
            (SX + 4.23, f"移植組　{J['lt_years'][0]}–{J['lt_years'][1]} 年", C["lt"],
             [(f"{LF['raw']} 人", "全部移植病人"), (f"{LF['milan']} 人", "術前符合 Milan"), (f"{LF['no_resection']} 人", "以前沒有切除過"), (f"{LF['era']} 人", "和切除組比較")],
             [[f"超出 Milan {LF['known'] - LF['milan']}", f"腫瘤資料不明 {LF['raw'] - LF['known']}"], [f"移植前曾切除 {LF['milan'] - LF['no_resection']}"],
              [f"肝功能或追蹤不符 {LF['no_resection'] - LF['child_a']}", f"年代不重疊 {LF['child_a'] - LF['era']}"]])]
    for x, ttl, col, rows, gaps in cols:
        text(s, x, 0.5, 3.75, 0.4, ttl, size=17, bold=True, color=col, name=ttl)
        prev = None
        for i, (n, cap) in enumerate(rows):
            last = i == 3
            b = node(s, x, 1.0 + i * 1.47, 3.75, 0.82, [[(n + "　", {"size": 20, "face": DISPLAY, "bold": True}), (cap, {"size": 15})]],
                     fill=col if last else None, line_color=None if last else C["grey"], color=C["white"] if last else C["tx"])
            if prev is not None:
                arrow(s, prev, b, ia=2, ib=0)
                text(s, x + 2.05, 1.0 + (i - 1) * 1.47 + 0.82, 1.75, 0.65, gaps[i - 1], size=12, color=C["muted"], anchor=MSO_ANCHOR.MIDDLE, name="排除")
            prev = b
        if len(rows) == 3:                                                 # 切除組最後分成兩個用途
            for k, (n, cap, why) in enumerate([(f"{F['p2']:,} 人", "評估 NTR 預測", [f"扣掉復發型態不明 {F['p2_unknown']}、", f"資料無效 {F['p1_bad']}"]),
                                               (f"{F['compare']} 人", "和移植組比較", ["只取 2005–2018 年、", "Child-Pugh A"])]):
                h = node(s, x + k * 1.95, 1.0 + 3 * 1.47, 1.8, 0.82, [{"runs": [(n, {"size": 18, "face": DISPLAY, "bold": True})], "after": 0}, (cap, {"size": 13})],
                         fill=col, line_color=None, color=C["white"])
                xc, y0 = x + k * 1.95 + 0.9, 1.0 + 2 * 1.47 + 0.82
                ln = S.line(s, xc, y0, xc, y0 + 0.65, color=C["grey"], lw=1.5, name="箭頭")
                etree.SubElement(ln.line._get_or_add_ln(), qn("a:tailEnd"), type="triangle", w="med", len="med")
                text(s, x + k * 1.95, 1.0 + 3 * 1.47 + 0.87, 1.85, 0.45, why, size=11, color=C["muted"], name="條件")

    s = D.wide("合併資料前，先修正五個會改變結果的問題", stage=S2, src="outputs/cleaning_log.md、cleaning_log_v2.md；重複紀錄由組內 Data-health 版本先發現",
               notes=(
                   "醫院的資料來自不同年代、不同人整理，直接合併會出錯。我們找到五個會影響結果的問題。"
                   "第一，切除組有 222 筆重複的紀錄。如果不移除，同一個人可能同時出現在訓練和測試裡，模型看起來會比實際準。"
                   "第二，兩個檔案的存活編碼剛好相反：移植檔的 1 是存活，切除檔的 1 是死亡。如果沒發現，移植的結果會整個反過來。這一點已經和臨床端確認。"
                   "第三，移植組裡混了以前切除過、復發後才移植的人。他們屬於先切除的策略，不能算直接移植，所以排除。"
                   "第四，移植檔有兩個死亡欄位，13 個人互相矛盾。我們採用比較保守的算法，任一欄說死亡就算死亡，後面也測試了只用其中一欄，結論相同。"
                   "第五，有些腫瘤大小是公釐、有些是公分，性別和肝炎的編碼也不同，都先統一再合併。"))
    check("463 列" in (ROOT / "outputs" / "cleaning_log.md").read_text(encoding="utf-8"), "463 列以 mm 記錄")
    check("互相矛盾 13 人" in K.R["cleaning_log_v2"] and "補救性移植）共 48 人" in K.R["cleaning_log_v2"], "清理紀錄的 13 人與 48 人")
    table(s, MX, 1.8, [3.75, 4.15, 4.43], [
        ["發現的問題", "怎麼發現", "處理方式"],
        [f"切除組有 {F['dup']} 筆重複紀錄", ["10 個檢驗與腫瘤數值、", "追蹤時間全部相同"], ["移除，避免同一人同時出現在", "訓練和測試"]],
        ["兩個檔案的存活編碼相反", ["移植檔編碼 1 的人，", "多半追蹤到 2026 年"], ["移植 1 = 存活、切除 1 = 死亡", "（臨床端已確認）"]],
        ["移植組混了先切除過的人", ["分數表同時有切除與移植編號，", "或 CT 欄有註記"], ["排除 48 人：", "他們屬於「先切除」的策略"]],
        ["移植檔兩個死亡欄位互相矛盾", "交叉比對，13 人不一致", ["任一欄死亡就算死亡，", "另外測試只用單一欄位"]],
        ["單位與編碼不一致", ["463 列腫瘤以公釐記錄；", "性別、肝炎的編碼不同"], "換算並統一後再合併"]],
        row_hs=[0.45] + [0.88] * 5, size=16, head_size=14, aligns=["l", "l", "l"], bold_cols=(0,), name="資料問題")

    sm = lambda k: f"{abs(B[k]['smd']):.2f}"  # noqa: E731
    s = D.side("兩組病人\v本來就不同，\v不能直接比存活", [
        "移植病人的肝功能比較差、血小板比較低，腫瘤反而比較小。",
        "直接比存活，比到的可能是病人的差異，不是治療的差異。",
        {"runs": [("2005–2018 年手術、Child-Pugh A 的病人。標準化差大於 0.1 就算不平衡，以補值後的資料計算。", {"size": 13})], "before": 10}], stage=S2,
        src="outputs/course_numbers.json，analysis/28_course_numbers.py",
        notes=(
            "這張表是為什麼不能直接比較兩組存活的原因。醫師本來就會把肝功能差的病人送去移植，所以移植組的 ALBI 分數比較差，"
            f"血小板只有切除組的六成左右，Child-Pugh 6 分的比例是 {pc(B['cp_ge6']['lt'])}，切除組只有 {pc(B['cp_ge6']['lr'])}。腫瘤大小剛好相反，移植組比較小。"
            "標準化差是把兩組平均的差距除以標準差，超過 0.1 通常就認為不平衡。這裡大部分都遠超過 0.1，"
            "所以後面一定要先校正，才能比較治療效果。"))
    table(s, SX, 0.62, [3.35, 1.6, 1.6, 1.43], [
        ["術前條件", f"切除 {F['compare']} 人", f"移植 {LF['era']} 人", "標準化差"],
        ["ALBI 分數（越高肝功能越差）", sg(f"{B['albi']['lr']:.2f}"), sg(f"{B['albi']['lt']:.2f}"), sm("albi")],
        ["血小板（10⁹/L）", f"{B['platelet']['lr']:.0f}", f"{B['platelet']['lt']:.0f}", sm("platelet")],
        ["最大腫瘤徑（cm）", f"{B['max_size_cm']['lr']:.1f}", f"{B['max_size_cm']['lt']:.1f}", sm("max_size_cm")],
        ["Child-Pugh 6 分", pc(B["cp_ge6"]["lr"]), pc(B["cp_ge6"]["lt"]), sm("cp_ge6")],
        ["多顆腫瘤", pc(B["multi_tumor"]["lr"]), pc(B["multi_tumor"]["lt"]), sm("multi_tumor")],
        ["年齡（歲）", f"{B['age']['lr']:.1f}", f"{B['age']['lt']:.1f}", sm("age")],
        ["男性", pc(B["male"]["lr"]), pc(B["male"]["lt"]), sm("male")],
        ["AFP（log10）", f"{B['log_afp']['lr']:.2f}", f"{B['log_afp']['lt']:.2f}", sm("log_afp")]],
        row_hs=[0.62] + [0.665] * 8, size=16, head_size=14.5, head_colors={1: C["lr"], 2: C["lt"]},
        colors={(i, 3): C["red"] for i in range(1, 6)}, name="基本特徵比較")


    # ============================================================ Methods
    D.section("Methods")
    s = D.wide("方法一：先圈出腫瘤，再用腫瘤外觀預測 MVI", stage=S1,
               src="analysis/11–14；示範影像為切片 05-6（Dice 0.96）",
               notes=(
                   "這頁用一張真實的影像走過整個流程。第一步，原始截圖上常有醫師畫的彩色箭頭，直接指著腫瘤。如果不去掉，模型可能只是學會看箭頭。"
                   "第二步，我們把彩色標記補成周圍的灰階，補黑邊成正方形，再縮放到 512 乘 512。"
                   "第三步，用 SegFormer MiT-B2 分割，從 ImageNet 預訓練的權重開始，損失函數是交叉熵加 Dice。"
                   "第四步，從圈出來的範圍量特徵：形狀，像圓度、凸度、邊緣不規則度；強度，像腫瘤和周邊的亮度比；還有黃色這圈周邊環的異質性。"
                   "最後用 logistic regression 預測 MVI。"
                   "驗證時以病人為單位分成五折，同一位病人的所有影像一定在同一折，所以每張影像都由沒看過這位病人的模型預測，也沒有用測試折挑模型。"))
    iw, ig = 2.75, 0.443
    ih = iw / 1.22
    prev = None
    for k, (key, ttl, cap, d) in enumerate([
        ("m1", "原始截圖", "彩色箭頭會洩漏腫瘤的位置", "原始 CT 截圖，有藍色箭頭指向腫瘤"),
        ("m2", "前處理", "去除標記，補成正方形，縮放到 512×512", "去除箭頭後的影像"),
        ("m3", "SegFormer-B2 分割", "ImageNet 預訓練，損失函數為交叉熵加 Dice", "模型圈出的腫瘤（橘線）"),
        ("m4", "量特徵，預測 MVI", "形狀、強度、周邊環（黃色），再加臨床資料", "腫瘤放大圖，黃色為周邊環")]):
        x = MX + k * (iw + ig)
        pic = picture(s, A[key], x, 1.85, w=iw, h=ih, name=f"步驟 {k + 1}", descr=d)
        if prev is not None:
            arrow(s, prev, pic, color=C["red"], lw=2)
        prev = pic
        text(s, x, 1.85 + ih + 0.14, iw, 1.15, [
            {"runs": [num(f"{k + 1}  ", 19, C["red"]), (ttl, {"bold": True, "size": 16})], "after": 3},
            (cap, {"size": 13.5, "color": C["muted"]})], name=f"步驟 {k + 1} 說明")
    rule(s, MX, 5.55, WW, C["grey"], 0.5)
    text(s, MX, 5.72, 5.95, 0.95, [[("分割的驗證　", {"bold": True, "color": C["red"]}),
                                    "以病人為單位分 5 折；每張影像都由沒看過這位病人的模型預測。"]], size=15, line=1.1, name="分割驗證")
    text(s, MX + 6.4, 5.72, 5.93, 0.95, [[("MVI 的比較　", {"bold": True, "color": C["red"]}),
                                          "只用臨床、只用影像、兩者合併；L2 logistic，重複 20 次 5 折驗證。"]], size=15, line=1.1, name="MVI 驗證")

    s = D.side("方法二：\v三種結局互相競爭，\v一起建模", [
        "先發生可移植復發或死亡的人，就不會再以 NTR 當第一個事件。把他們當成「還沒發生」，會高估 NTR。",
        {"runs": [("驗證", {"bold": True, "color": C["amber"]})], "before": 6, "after": 4},
        {"runs": ["交叉驗證：5 折 × 3 次"], "bullet": C["amber"], "after": 4},
        {"runs": [f"時間外驗證：2000–2012 年訓練，2013–2018 年 {J['model_n']['test_y_milan']} 人測試"], "bullet": C["amber"]}], stage=S2,
        src="outputs/model_v2.md，analysis/25_model_v2.py；舊分數規則由組內 Data-health 版本反推",
        notes=(
            "第二階段的核心是預測 NTR。切除之後，第一個發生的事件只會是三種之一：NTR、可移植復發，或沒有復發就死亡。"
            "這叫競爭風險。如果只看 NTR，把其他兩種當成還在追蹤，算出來的 NTR 機率會偏高。"
            "所以我們對三種事件各建一個 Cox 模型，再合起來算：每個時間點，還沒發生任何事件的機率，乘上當下發生 NTR 的風險，一路加到五年。"
            "我們比較四類做法。第一是臨床端原本用的舊分數，零到十分，四分以上算高風險。第二是只用四個變項的 Cox。"
            "第三是 14 個變項的 Cox。第四是隨機森林、梯度提升和三者的集成。"
            f"模型用全部 {J['model_n']['all']:,} 位切除病人訓練，包含超出 Milan 的人，但一律在 Milan 內的病人身上評估，因為只有他們需要在切除和移植之間選擇。"
            "驗證除了交叉驗證，也用較早年代訓練、較新年代測試，模擬真的用在未來病人身上。"))
    st = node(s, SX, 1.21, 1.6, 1.0, ["切除後的", "第一個事件"], fill=C["wine"], line_color=None, color=C["white"], bold=True, size=15)
    for k, (nm, n, col) in enumerate([("不可移植復發（NTR）", f"{EV['ntr']} 人", C["red"]), ("可移植復發（Milan 內）", f"{EV['tr']} 人", C["grey"]),
                                      ("沒有復發就死亡", f"{EV['death']} 人", C["grey"])]):
        b = node(s, SX + 2.45, 0.6 + k * 0.8, 3.35, 0.62, nm, line_color=col, size=15.5, bold=(k == 0), lw=2.25 if k == 0 else 1.25)
        arrow(s, st, b, elbow=True)
        text(s, SX + 6.0, 0.6 + k * 0.8, 1.9, 0.62, [[num(n, 20, C["red"] if k == 0 else C["tx"])]], anchor=MSO_ANCHOR.MIDDLE, name=nm)
    node(s, SX, 3.12, SW, 0.95, [
        {"runs": [("5 年 NTR 機率 ＝ Σ", {"bold": True, "size": 17}), ("（還沒有任何事件的機率 × 當下發生 NTR 的風險）", {"size": 16})], "after": 3},
        ("三個 cause-specific Cox 模型（ridge 正則化）合起來計算", {"size": 13, "color": C["muted"]})],
        fill=C["tint"], line_color=None, name="公式")
    table(s, SX, 4.28, [2.1, 3.6, 2.28], [
        ["比較的做法", "使用的術前變項", "目的"],
        ["舊分數（臨床端）", "大小、顆數、AFP、NLR、白蛋白", "對照"],
        ["4 變項 Cox", "最大腫瘤徑、是否多顆、AFP、ALBI", "最後採用"],
        ["14 變項 Cox", "再加年齡、肝炎、血小板等", "變項多會不會更好"],
        ["森林、提升、集成", "同樣的 14 個變項", "演算法強會不會更好"]],
        row_hs=[0.42] + [0.5] * 4, size=14.5, head_size=13, aligns=["l", "l", "l"], bold_cols=(0,), hi_rows=(2,), name="比較的模型")

    s = D.wide("方法三：先加權，再分層比較，最後檢查結果穩不穩", stage=S2,
               src="outputs/course_numbers.json、groups_v2.md；overlap weights：Li 2018",
               notes=(
                   "比較切除和移植分三步。第一步是加權。我們先估計每位病人被選去移植的機率，再用 overlap weights，"
                   "讓兩組看起來最相似的病人權重最大。左圖灰色是加權前的標準化差，紅色是加權後，全部變成 0，代表這些術前條件已經平衡。"
                   f"第二步，依預測的 NTR 風險分成低、中、高三層，在每一層裡比較兩種治療的存活。切點是讓資料自己決定的，條件是每一層至少 100 人。"
                   "第三步，檢查結果穩不穩。信賴區間是重抽樣三千次算的，每一次都重新加權。"
                   "我們也換了 11 種做法，包括死亡的定義、時間從哪裡起算、納入哪些病人。最後用交互作用檢定，看移植的好處會跟著什麼改變。"))
    text(s, MX, 1.75, 5.5, 0.4, [[num("1  ", 20, C["red"]), ("加權：讓兩組術前條件一致", {"bold": True, "size": 17})]], name="步驟 1")
    nm = {"albi": "ALBI", "platelet": "血小板", "max_size_cm": "最大腫瘤徑", "cp_ge6": "Child-Pugh 6 分", "multi_tumor": "多顆腫瘤", "age": "年齡", "male": "男性",
          "log_afp": "AFP", "op_year": "手術年份"}
    smd = sorted(((nm[k], abs(B[k]["smd"]), abs(B[k]["smd_w"])) for k in nm), key=lambda v: v[1])
    check(max(v[2] for v in smd) < 0.005, "加權後的標準化差都是 0.00")
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, MX - 0.1, 2.15, 5.6, 4.6, [v[0] for v in smd],
          [("加權後", [round(v[2], 2) for v in smd], C["red"]), ("加權前", [round(v[1], 2) for v in smd], (T.ACCENT_5, 0.35))],
          fmt="0.00", vmin=0, vmax=1.1, gap=35, overlap=0, size=12, label_size=11, name="標準化差（絕對值）", value_axis=False, grid=False)
    x2, w2 = 6.45, W - MX - 6.45
    text(s, x2, 1.75, w2, 0.4, [[num("2  ", 20, C["red"]), ("分層：依預測的 5 年 NTR 風險分三層", {"bold": True, "size": 17})]], name="步驟 2")
    for k, (n_, rg, f) in enumerate([("低", f"< {cut1:.1%}", 0.75), ("中", f"{cut1 * 100:.1f}–{cut2:.1%}", 0.45), ("高", f"≥ {cut2:.1%}", 0)]):
        node(s, x2 + k * (w2 / 3), 2.25, w2 / 3 - 0.08, 0.6, [[(n_ + "　", {"bold": True, "size": 17}), (rg, {"size": 15})]],
             fill=(T.ACCENT_4, f), line_color=None, color=C["white"] if k == 2 else C["tx"], name=f"風險層 {n_}")
    text(s, x2, 2.95, w2, 0.6, "切點由資料決定，每一層至少 100 人；\n每一層用加權的 Kaplan–Meier 比較 5 年與 10 年存活", size=14, color=C["muted"], line=1.05, name="分層說明")
    text(s, x2, 3.9, w2, 0.4, [[num("3  ", 20, C["red"]), ("檢查：換個做法，結論還一樣嗎", {"bold": True, "size": 17})]], name="步驟 3")
    table(s, x2, 4.38, [1.7, w2 - 1.7], [
        ["檢查", "做法"],
        ["信賴區間", "重抽樣 3,000 次，每次都重新加權"],
        ["敏感度分析", "換 11 種做法，例如死亡定義、病人範圍"],
        ["交互作用", "移植的好處是否隨風險、肝功能或腫瘤改變"]],
        row_hs=[0.42] + [0.6] * 3, size=15, aligns=["l", "l"], bold_cols=(0,), name="穩健性檢查")


    # ============================================================ Results：影像
    D.section("Results")
    s = D.wide("起點是舊 U-Net：看起來很準，但分數偏樂觀", stage=S1, src="圖 10、11，analysis/10_seg_audit.py",
               notes=(
                   "影像的起點，是專案原本就有的 U-Net。左圖是它的預測和現有標註的重疊程度，Dice 是 1 代表完全重疊，0 代表完全沒碰到。"
                   "藍色是醫師審閱過的代表切片，中位數 0.91，看起來很好。但對位到其他期別的影像就掉到 0.72，品質有疑慮的只有 0.50。"
                   "更重要的是，這個模型沒有留下哪些影像用來訓練的紀錄，它很可能看過這些影像，所以分數偏樂觀。"
                   "右圖是實際的例子，從最好排到最差，最後兩張是完全沒抓到。所以我們決定重新訓練，而且用嚴格的交叉驗證。"))
    pos, h = fig_pair(s, ("10", "舊 U-Net 的 Dice 分布：代表切片中位 0.91，其他期別 0.72 與 0.50"),
                      ("11", "舊 U-Net 的 12 個實例，綠為現有標註、橘為 U-Net 預測"), WY, 4.05)
    for (x, w), t in zip(pos, [["代表切片中位 0.91；", "對位到其他期別的影像只有 0.72 與 0.50。"],
                               ["沒有切分紀錄，很可能看過這些影像，", "所以我們重新訓練。"]]):
        text(s, x, WY + h + 0.2, w, 0.75, t, size=15, line=1.1, name="圖說")

    s = D.side("重新訓練後，\v代表切片 Dice\v中位數 0.90", [
        *stat("95%", "的代表切片有抓到腫瘤（170 張）"),
        "每張影像都由沒看過這位病人的模型預測，所以這是真實表現的估計。",
        ("亮綠：現有標註　橘：SegFormer-B2 預測", {"size": 13})],
        stage=S1, src="圖 13，analysis/13_seg_eval.py；outputs/seg_cv_results.md",
        notes=(
            "重新訓練的 SegFormer，在醫師審閱的 170 張代表切片上，Dice 中位數 0.90，95% 的切片有抓到腫瘤。"
            "全部 568 張影像的話，病灶層級的偵測率是 86%。"
            "右邊 12 張依 Dice 從高排到低，綠線是現有標註，橘線是模型。大腫瘤幾乎完全重疊。"
            "最後一張 99-1 是失敗的例子：模型把右邊的腎臟當成腫瘤，真正的腫瘤在上面，沒有抓到。"
            "要提醒的是，現有標註的邊界沒有經過醫師確認，所以 Dice 代表和現有標註有多一致，不等於臨床準確度。"))
    fig_in(s, "13", SX, 0.45, SW, SB - 0.35, "SegFormer-B2 交叉驗證的 12 個實例，依 Dice 由高到低")

    s = D.side("漏抓變少了，\v小腫瘤仍是弱點", [
        *stat("88% → 95%", "代表切片偵測率：舊 U-Net → SegFormer", 33),
        "舊模型很可能看過這些影像，新模型沒看過，漏抓反而更少。",
        "小腫瘤有 21% 完全沒抓到，調整門檻也救不回來。",
        ("組內另一版（Data-health v3）平均 Dice 從 0.80 提高到 0.83，但沒有腫瘤的 18 張影像，有 17 張會誤畫。", {"size": 13})],
        stage=S1, src="圖 12，analysis/13_seg_eval.py；outputs/seg_cv_results.md",
        notes=(
            "這張圖把兩個模型放在一起。橫軸是 Dice，最左邊 0 附近那一柱，是完全沒抓到腫瘤的影像。"
            "橘色的舊 U-Net 這一柱明顯比較高，藍色的 SegFormer 比較低，也就是漏抓變少了，偵測率從 88% 到 95%。"
            "中位數兩者差不多，0.90 和 0.91，但舊模型是在可能看過的影像上得到的。"
            "下面的表是依腫瘤大小分三組：大腫瘤 98% 抓得到，小腫瘤只有 79%。"
            "我們試過把判斷門檻從 0.3 調到 0.6，代表切片的偵測率都在 94% 到 95%，所以漏掉的腫瘤是模型完全沒看到，不是門檻的問題。"
            "組內另一個版本 Data-health 的第三版，平均 Dice 從 0.80 進步到 0.83，數字引自他們的報告。但沒有腫瘤的 18 張影像裡，有 17 張會誤畫出腫瘤，所以只適合用在已經知道有腫瘤的病人。"))
    _, fy, _, fh = fig_in(s, "12", SX, 0.4, SW, 5.0, "代表切片 Dice 分布：SegFormer 交叉驗證與舊 U-Net")
    table(s, SX, fy + fh + 0.1, [3.0, 1.66, 1.66, 1.66], [
        ["依腫瘤大小（全部 568 張）", "小", "中", "大"], ["Dice 中位數", "0.67", "0.79", "0.90"], ["有抓到腫瘤", "79%", "88%", "98%"]],
        row_hs=[0.38, 0.4, 0.4], size=14.5, head_size=13.5, colors={(1, 1): C["red"], (2, 1): C["red"]}, name="依大小的分割表現")

    s = D.side("加上自動分割的\v影像，MVI 沒有\v預測得更準", [
        *stat("0.67 → 0.64", "AUC：只用臨床 → 加上自動分割的影像", 33),
        *stat("0.71", "改用現有標註來量影像特徵", 40),
        ("自動分割把邊緣畫得太平滑，「邊緣不平整」的訊號不見了。組內另一版做到 0.70。和只用臨床相比，差距都還在誤差範圍內。", {"size": 14})],
        stage=S1, src="圖 14，analysis/14_mvi_pilot.py；outputs/mvi_pilot.md",
        notes=(
            "接著用影像預測 MVI，167 位病人，一半陽性。AUC 0.5 是亂猜，1 是完美。"
            "藍色只用臨床資料，0.67；橘色實線加上自動分割量出來的影像特徵，0.64，沒有進步。"
            "但如果改用現有標註來量同樣的特徵，也就是橘色虛線，可以到 0.71。"
            "差別在邊緣：文獻說邊緣不平整是 MVI 的徵象，可是自動分割把邊緣畫得太平滑，形狀特徵和用現有標註量的相關只有 0.16，訊號就不見了。"
            "組內另一個版本 Data-health，用比較好的自動分割做到 0.70，但和只用臨床資料相比也還沒有顯著差別。"
            "要注意，和只用臨床資料相比，這兩個差距都還在誤差範圍內，樣本只有 167 人。"
            "病理上的 MVI 確實和 NTR 有關，風險是 2.8 倍，所以 MVI 值得預測，但需要醫師確認過的邊界。"))
    fig_in(s, "14", SX, 0.4, SW, SB - 0.3, "預測 MVI 的 ROC 曲線：臨床 0.67、加影像 0.64、現有標註 0.71")

    # ------------------------------------------------------------ Results：臨床
    n5, n5t = (find("eda_summary", k + r" \| [\d.]+% \| ([\d.]+)% \| ([\d.]+)%") for k in (r"不可移植復發（NTR）", r"可移植復發（Milan 內）"))
    med = find("eda_summary", r"不可移植復發（NTR）：中位 ([\d.]+) 月，2 年內占 (\d+)%；可移植復發（Milan 內）：中位 ([\d.]+) 月")
    r0 = lambda v: f"{float(v):.0f}"  # noqa: E731
    s = D.wide(f"NTR 來得早：{med[1]}% 發生在術後兩年內", stage=S2, src="圖 01、03（去重複後重跑），revised/outputs/eda_summary.md",
               notes=(
                   f"進入第二階段的結果。左圖是切除後第一個事件的累積發生率，{F['p2']:,} 人。藍線是 NTR，五年 {n5[0]}%，之後幾乎走平；"
                   f"橘線是可移植復發，一直往上，十年 {n5t[1]}%。"
                   f"右圖是復發的時間分布，藍色的 NTR 擠在最前面，中位數 {r0(med[0])} 個月，{med[1]}% 在兩年內；橘色的可移植復發中位數 {r0(med[2])} 個月。"
                   "這符合醫師講的兩種復發來源：早期復發多半是手術前就有看不見的轉移，晚期復發比較像生病的肝臟又長出新的腫瘤。"
                   "注意這兩張圖的藍色是 NTR、橘色是可移植復發，不是切除和移植。"))
    pos, h = fig_pair(s, ("01", "切除後首次事件的累積發生率：NTR、可移植復發、無復發死亡"), ("03", "NTR 與可移植復發的時間分布"), WY, 3.95)
    for (x, w), t in zip(pos, [[f"5 年內 {r0(n5[0])}% 的人發生 NTR，之後幾乎不再增加；", "可移植復發則持續上升。"],
                               f"復發時間中位數：NTR {r0(med[0])} 個月，可移植復發 {r0(med[2])} 個月。"]):
        text(s, x, WY + h + 0.2, w, 0.75, t, size=15, line=1.1, name="圖說")

    aft = find("eda_summary", r"復發後 5 年存活 ([\d.]+)%，中位存活 ([\d.]+) 月；.*?復發後 5 年存活 ([\d.]+)%，中位存活 ([\d.]+) 月")
    s = D.side(f"發生 NTR 之後，\v5 年存活只剩 {r0(aft[0])}%", [
        *stat(f"{r0(aft[0])}%", "NTR 病人復發後的 5 年存活"), *stat(f"{r0(aft[2])}%", "可移植復發的病人"),
        "真正要避免的不是所有復發，而是 NTR。"],
        stage=S2, src="圖 02（去重複後重跑），revised/outputs/eda_summary.md",
        notes=(
            f"這張圖說明為什麼我們盯著 NTR，而不是所有復發。從復發那天開始算，藍線是 NTR，五年存活 {r0(aft[0])}%，中位存活 {r0(aft[1])} 個月；"
            f"橘線是復發時仍在 Milan 內的人，五年存活 {r0(aft[2])}%，中位存活 {r0(aft[3])} 個月。"
            "要說明的是，可移植復發這組的存活，包含了部分病人後來接受補救性移植或其他根治治療的效果，資料裡沒有復發後的治療欄位，所以無法拆開。"))
    fig_in(s, "02", SX, 0.5, SW, SB - 0.4, "復發後的整體存活：NTR 明顯較差", "mid")

    g1 = [find("p1_recurrence", rf"\| {k} \| \d+ \| \d+% \| (\d+)% \| \d+% \| (\d+)% \|") for k in ("低", "中", "高")]
    a5 = "、".join(f"{v[0]}%" for v in g1)
    check(all(25 <= int(v[1]) <= 36 for v in g1), "P1 各組的復發中 NTR 約占三成")
    s = D.wide("任何復發：早期看腫瘤，晚期看肝臟", stage=S2, src="圖 16、15（去重複後重跑），revised/outputs/p1_recurrence.md",
               notes=(
                   f"先看比較簡單的題目：預測任何復發，{F['p1']:,} 人。左圖是影響復發的因子，右邊代表風險增加，實心點達統計顯著。"
                   "藍色是兩年內的早期復發，跟多顆腫瘤、AFP、肝功能差有關；橘色是兩年後的晚期復發，跟 C 型肝炎、年齡、低血小板有關，低血小板通常代表肝硬化。"
                   "也就是早期看腫瘤，晚期看肝臟。"
                   f"右圖是用模型把病人分三組，五年復發率 {a5}，分得開。"
                   f"但是每一組的復發裡，NTR 占 {'、'.join(v[1] + '%' for v in g1)}，都差不多三成。也就是任何復發風險高的人，不代表復發後不能移植，所以我們需要專門預測 NTR 的模型。"))
    pos, h = fig_pair(s, ("16", "早期與晚期復發的多變項風險比"), ("15", "任何復發的模型：三組的累積發生率"), WY - 0.05, 4.1)
    for (x, w), t in zip(pos, [["早期（藍）：多顆腫瘤、AFP、肝功能差", "晚期（橘）：C 型肝炎、年齡、低血小板"],
                               [f"三組 5 年復發 {a5}，分得開；", "但各組的復發中，NTR 都約占三成。"]]):
        text(s, x, WY + h + 0.15, w, 0.75, t, size=15, line=1.1, name="圖說")

    # ------------------------------------------------------------ 4 舊分數
    dcell = {(p, o): [x.strip() for x in re.search(rf"\| {p} \| 醫師實際分數 \| {re.escape(o)} \|(.+)\|", K.R["groups_v2"]).group(1).split("|")]
             for p in ("Milan 內", "全部切除") for o in ("NTR", "任何復發", "整體存活（死亡）")}
    check(all(diff(v[3])[1] > 0 for v in dcell.values()), "用醫師實際分數比較，模型在各結局都顯著較好")
    s = D.side("只用 4 個變項，\v就比舊分數\v更能分辨風險", [
        *stat(f"+{dC[0]:.3f}", f"Milan 內的 C-index 差距\n（95% CI {dC[1]:.3f} 至 {dC[2]:.3f}）", 42),
        ("舊分數：腫瘤 > 4.5 cm 3 分；\nAFP > 100、NLR > 2.5、多顆、\n白蛋白 < 3.5 各 2 分。", {"size": 13.5}),
        ("模型：大小、多顆、AFP、ALBI，\n用連續數值，不切成有或沒有。", {"size": 13.5})],
        stage=S2, src="outputs/model_v2.md、groups_v2.md D 節；舊分數規則由 Data-health 版本反推",
        notes=("李醫師提供了病人套用原本分數的結果，我們拿來和模型比較。C-index 0.5 是亂猜，1 是完美。"
               f"上面的圖，左邊兩組是 Milan 內的病人，也是真正需要選擇的人。舊分數在新年代是 {float(old[2]):.2f}，我們的模型是 {float(model[2]):.2f}，差距達到顯著。"
               f"右邊是全部切除病人，舊分數 {float(oldA[2]):.2f}，模型 {float(modelA[2]):.2f}，差距較小，但也顯著。"
               "舊分數在 Milan 內比較弱，一個原因是它把大小切在 4.5 公分，而 Milan 內大部分的腫瘤都不到 4.5 公分，這一項就分不出高低。"
               "下面的表用的是李醫師實際給的分數，不是我們反推的。不只 NTR，連任何復發和整體存活，模型也都顯著較好。"
               "我們試過 14 個變項、隨機森林、梯度提升和集成，都只比 4 個變項好不到 0.01，所以選最簡單的。"))
    text(s, SX, 0.5, SW, 0.35, "預測 NTR 的 C-index（0.5 = 亂猜，1 = 完美）", size=15, bold=True, name="圖表標題")
    cvv = lambda r: float(r[0].split()[0])  # noqa: E731
    M.chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, SX - 0.1, 0.82, SW + 0.1, 3.35,
            ["Milan 內\n交叉驗證", "Milan 內\n新年代", "全部切除\n交叉驗證", "全部切除\n新年代"],
            [("臨床端舊分數", (cvv(old), float(old[2]), cvv(oldA), float(oldA[2])), GREY),
             ("4 變項模型", (cvv(model), float(model[2]), cvv(modelA), float(modelA[2])), C["red"])],
            fmt="0.00", vmin=0.5, vmax=0.75, size=13, label_size=14, value_axis=False, grid=False, name="舊分數與模型的 C-index")
    rows = [["Milan 內、用醫師實際分數", "舊分數", "模型", "差（95% CI）"]]
    for o, nm in (("NTR", "不可移植復發 NTR"), ("任何復發", "任何復發"), ("整體存活（死亡）", "整體存活")):
        v = dcell[("Milan 內", o)]
        rows.append([nm, f"{float(v[1]):.2f}", f"{float(v[2]):.2f}", v[3]])
    table(s, SX, 4.35, [2.9, 1.15, 1.1, 2.83], rows, row_hs=[0.4] + [0.43] * 3, size=14.5, head_size=12.5, name="三種結局")
    text(s, SX, 6.15, SW, 0.6, [[("仍要記得　", {"bold": True, "color": C["red"]}), "0.65 是中等偏弱：適合分組，不適合單獨決定一位病人的治療。"]],
         size=14.5, name="提醒")

    hrm, hra = (find("baseline_p2", rf"\| {k} \| ([\d.]+) \(") [0] for k in ("多顆腫瘤", "ALBI 分數"))
    g5 = "、".join(pc(g["ntr5"]) for g in grp)
    s = D.wide("影響 NTR 最明顯的是多顆腫瘤和肝功能", stage=S2, src="圖 04（revised/outputs/baseline_p2.md）、圖 25（outputs/course_numbers.json）",
               notes=(
                   "哪些因子和 NTR 有關？左圖每一列是一個術前變項，點在中線右邊代表風險增加，線是 95% 信賴區間，實心點達統計顯著。"
                   f"最明顯的是多顆腫瘤，風險 {hrm} 倍；以及肝功能 ALBI，每變差一個標準差，風險 {hra} 倍。腫瘤體積方向一致，但還沒到顯著。"
                   f"右圖是用最後採用的 4 變項模型分三組，人數是 {grp[0]['n']}、{grp[1]['n']}、{grp[2]['n']} 人，五年 NTR 分別是 {g5}，最高組是最低組的兩倍多。"
                   "分組的切點是依李醫師建議，不強迫每組人數相同，讓資料自己決定。"))
    pos, h = fig_pair(s, ("04", "NTR 的多變項 Cox 風險比"), ("25", "4 變項模型三組的 NTR 累積發生率"), WY, 4.1)
    for (x, w), t in zip(pos, [[f"多顆腫瘤：風險 {hrm} 倍", f"ALBI 每變差 1 個標準差：風險 {hra} 倍"],
                               [f"低、中、高三組的 5 年 NTR 為 {g5}，", "高風險組是低風險組的兩倍多。"]]):
        text(s, x, WY + h + 0.15, w, 0.7, t, size=15, line=1.1, name="圖說")
    check(grp[2]["ntr5"] > 2 * grp[0]["ntr5"], "高風險組的 5 年 NTR 超過低風險組的兩倍")

    RC, CV_, TV = J["recal"], J["cal_cv"], J["cal_tv"]
    s = D.wide("預測機率會高估新年代，重新校準後就接近實際", stage=S2, src="圖 23，outputs/course_numbers.json，analysis/28_course_numbers.py",
               notes=(
                   "除了排序，我們也在意機率準不準。左圖把病人依預測機率分成五組，點越靠近斜線，代表預測和實際越接近。"
                   f"整體來說，五年平均預測 {pc(CV_['pred'])}，實際 {pc(CV_['obs'])}，高風險的三組很準，低風險的兩組會高估。"
                   f"拿到 2013 到 2018 年的病人時，預測 {pc(TV['pred'])}，實際只有 {pc(TV['obs'])}。新年代的病人 NTR 本來就變少了。"
                   f"所以我們試了重新校準：用 2013 到 2015 年的 {RC['n_early']} 人調整，再拿 2016 到 2018 年的 {RC['n_late']} 人測試，就是右圖。"
                   f"校準前預測是實際的 {RC['ratio_before']:.2f} 倍，校準後是 {RC['ratio_after']:.2f} 倍。"
                   "代表用在未來病人之前，要先用最近幾年的病人校準。校準只改變機率的大小，不會改變誰高誰低的排序。"))
    _, fy, fw, fh = fig_in(s, "23", MX, WY - 0.05, WW, 3.85, "左：五組的校準；右：新年代校準前後的預測與實際")
    for x, t in ((MX + 0.9, [f"5 年平均預測 {pc(CV_['pred'])}，實際 {pc(CV_['obs'])}；", "低風險的兩組被高估。"]),
                 (MX + 6.75, [f"預測／實際：校準前 {RC['ratio_before']:.2f} 倍，校準後 {RC['ratio_after']:.2f} 倍。", "用在新病人之前，要先用近年的病人校準。"])):
        text(s, x, fy + fh + 0.2, 5.5, 0.8, t, size=15, line=1.1, name="圖說")

    # ------------------------------------------------------------ 6 切除 vs 移植
    s = D.wide(f"NTR 高風險者，移植的 10 年存活多 {hi['v10'][0]:.0f} 個百分點", stage=S2, src="圖 22、outputs/groups_v2.md B 節；Milan 內、Child-Pugh A、2005–2018 年，overlap 加權",
               notes=("這是最重要的一頁。兩組病人的年齡、肝功能、腫瘤大小、年代等條件，在整個族群裡用權重調整到相同；高風險組裡面還有一點差異，下一頁有另外檢查。"
                      f"左圖是低風險和中風險的人：五年時移植低 {abs(lm['v5'][0]):.0f} 個百分點，信賴區間的邊緣碰到 0；到十年兩條線接近，移植 {lm['lt10']}、切除 {lm['lr10']}，看不到移植的好處。"
                      f"右圖是高風險的人：大約三到五年之後兩條線拉開，十年移植 {hi['lt10']}、切除 {hi['lr10']}，差 {hi['v10'][0]:.0f} 個百分點，信賴區間不包含 0。"
                      f"五年的差距是 {hi['v5'][0]:.0f} 個百分點，信賴區間還包含 0，所以五年不能下結論。"
                      + (f"風險越高移植越有利，這個趨勢的 p 值是 {ip:.3f}，剛達到顯著，還需要更多資料確認。" if isig else f"風險越高移植越有利的整體趨勢，p 值是 {ip:.3f}，接近但還沒有達到 0.05。")
                      + f"要注意，高風險組只有 {hi['n1']} 位移植病人，圖下方的數字是每個時間點還在觀察中的人數。"))
    _, fy, _, fh = fig_in(s, "22", MX, 1.62, 8.75, 4.1, "低＋中風險與高風險兩組的加權存活曲線：切除與移植")
    rx = 9.55
    table(s, rx, 1.75, [1.05, 1.1, 1.13], [["移植 − 切除", "5 年", "10 年"], ["高風險", two(hi["d5"]), two(hi["d10"])], ["低＋中", two(lm["d5"]), two(lm["d10"])],
                                           ["全部", two(al["d5"]), two(al["d10"])]],
          row_hs=[0.42] + [0.72] * 3, size=16, head_size=12, hi_rows=(1,), bold_cols=(0,), name="存活差")
    text(s, rx, 4.45, W - MX - rx, 0.3, "百分點；灰字是 95% 信賴區間", size=12, color=C["muted"], name="單位")
    text(s, rx, 4.95, W - MX - rx, 1.3, [{"runs": [("風險越高，移植越有利", {"size": 15, "bold": True, "color": C["red"]})], "after": 3},
                                         {"runs": [(f"趨勢檢定 p = {ip:.3f}\n" + ("（剛達到統計顯著）" if isig else "（接近，但未達 0.05）"), {"size": 14})], "line": 1.1}], name="趨勢")
    text(s, MX, 6.05, 8.75, 0.6, [[("解讀　", {"bold": True, "color": C["red"]}), "高風險的人，兩條線在 5 年後才明顯拉開；只看 5 年，會低估移植的好處。"]], size=16,
         anchor=MSO_ANCHOR.MIDDLE, name="解讀")

    # ------------------------------------------------------------ 7 敏感度
    names = [("死亡只看 OS_code", "死亡只看 OS_code"), ("死亡只看 mortality 欄", "死亡只看 mortality 欄"), ("切除組 OS_code 2 改當設限", "切除組編碼 2 不算死亡"),
             ("移植組只用治療前 CT", "移植組只用治療前 CT"), ("移植組 CT 到移植 ≤ 12 個月（含只有移植前 CT 者）", "CT 到移植在 12 個月內"),
             ("移植組從第一次 CT 起算（左截斷）", "從第一次 CT 起算存活"), ("移植組只留分數表有列、確認沒切除過的人", "只留確認沒切除過的移植者"),
             ("移植組排除曾做 RFA／TACE 者", "排除做過 RFA／TACE 者"), ("納入 Child-Pugh B／C", "加入 Child-Pugh B／C"),
             ("移植組不限年代（2004–2024）", "移植組不限年代"), ("高風險組內重新估計權重", "只在高風險組內重新配重")]
    sv = [(b, cmpr(sens, f"{a}：高風險")) for a, b in names]
    nsig = sum(v["v10"][1] > 0 for _, v in sv)
    check(all(v["v10"][0] > 0 for _, v in sv), "所有敏感度分析的 10 年差方向相同")
    rng10 = (min(v["v10"][0] for _, v in sv), max(v["v10"][0] for _, v in sv))
    s = D.wide(f"換 {len(sv)} 種做法檢查，高風險者移植較好的方向都一樣", stage=S2, src="outputs/groups_v2.md 敏感度分析，analysis/26_groups_v2.py",
               notes=("這一頁是檢查上一頁的結果會不會因為做法不同而改變。每一列換一個設定，重新算高風險組移植減切除的存活差。"
                      f"十年的差距從 {rng10[0]:.0f} 到 {rng10[1]:.0f} 個百分點，{len(sv)} 種做法方向都一樣，其中 {nsig} 種的信賴區間不包含 0。"
                      "比較重要的有三項。第一，兩個死亡欄位矛盾的問題，只看哪一欄結論都一樣。"
                      "第二，有些病人從第一次 CT 到移植隔了好幾年，這段時間要活著才等得到移植，會讓移植看起來比較好。我們只留下十二個月內移植的人，或是改從第一次 CT 開始算，來檢查這個偏差。"
                      "第三，加入肝功能比較差的病人，或是不限年代，結論也相同。"
                      "但是這些檢查沒辦法解決一個問題：在等待期間過世、最後沒有移植的人，不在資料裡。"))
    half = (len(sv) + 1) // 2
    cw = [2.95, 1.0, 1.95]
    for k, part in enumerate((sv[:half], sv[half:])):
        x = MX + k * (sum(cw) + 0.53)
        table(s, x, 1.8, cw, [["高風險組，改成…", "移植人數", "10 年差（95% CI）"]] + [[nm, v["n1"], v["d10"]] for nm, v in part],
              row_hs=[0.42] + [0.58] * len(part), size=14.5, head_size=12.5, colors={(i + 1, 2): C["red"] for i, (_, v) in enumerate(part) if v["v10"][1] > 0},
              name=f"敏感度分析 {k + 1}")
    text(s, MX, 5.82, WW, 0.3, f"主分析：移植 {hi['n1']} 人，10 年差 {hi['d10']}。紅字：95% 信賴區間不包含 0。單位：百分點。", size=12.5, color=C["muted"], name="表格說明")
    text(s, MX, 6.2, WW, 0.5, [[("還排除不掉的偏差　", {"bold": True, "color": C["red"]}), "等待期間過世或退出、最後沒移植的人不在資料裡，會讓移植看起來比較好。"]], size=15.5, name="偏差")

    # ------------------------------------------------------------ 風險 × 肝功能
    s = D.wide("好處集中在「NTR 高風險，而且肝功能較差」的人", stage=S2, src="outputs/groups_v2.md、course_numbers.json；Milan 內、Child-Pugh A；overlap 加權",
               notes=(
                   "前面看到高風險的人移植比較好，這一頁再問：是哪一種高風險？我們把 NTR 風險和肝功能放在一起，分成四種人。肝功能用 ALBI，1 級是好，2 到 3 級是較差。"
                   f"右上角，高風險而且肝功能較差，十年存活切除 {CE['hi_poor']['lr10']:.0%}、移植 {CE['hi_poor']['lt10']:.0%}，差 {CE['hi_poor']['d10']:.0f} 個百分點，信賴區間不包含 0。"
                   f"左上角，一樣是高風險，但肝功能好的人只差 {CE['hi_good']['d10']:.0f}。下面兩格，風險不高的人，不管肝功能好不好，都看不到好處。"
                   f"正式的檢定也支持：移植的好處隨 ALBI 改變，p 值 {p_albi:.3f}；但不隨腫瘤分數改變，p 值 {p_tum:.2f}。"
                   "臨床上說得通，因為移植同時換掉了病肝。"
                   f"一定要注意，最關鍵的這一格只有 {CE['hi_poor']['n1']} 位移植病人，而且是分組之後再分組，只能當作下一步要驗證的假說。"))
    gx, gy, cw_, ch_ = MX + 1.75, 2.2, 3.35, 1.72
    for j, t in enumerate((["肝功能好", "（ALBI 1 級）"], ["肝功能較差", "（ALBI 2–3 級）"])):
        text(s, gx + j * (cw_ + 0.12), 1.72, cw_, 0.4, [[(t[0], {"bold": True, "size": 16}), (t[1], {"size": 13, "color": C["muted"]})]],
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, name=t[0])
    for i, (lab, sub, ks) in enumerate((("NTR 高風險", f"≥ {cut2:.1%}", ("hi_good", "hi_poor")), ("低、中風險", f"< {cut2:.1%}", ("lo_good", "lo_poor")))):
        y = gy + i * (ch_ + 0.12)
        text(s, MX, y, 1.65, ch_, [{"runs": [(lab, {"bold": True, "size": 16})], "after": 2}, (sub, {"size": 13, "color": C["muted"]})],
             anchor=MSO_ANCHOR.MIDDLE, name=lab)
        for j, k in enumerate(ks):
            v, on = CE[k], k == "hi_poor"
            d_, ci_ = pts(v, "d10", "c10").rstrip("）").split("（")
            w_, g_ = (C["white"], C["soft"]) if on else (C["tx"], C["muted"])
            node(s, gx + j * (cw_ + 0.12), y, cw_, ch_, [
                {"runs": [(d_, {"size": 32, "bold": True, "face": DISPLAY, "color": w_})], "after": 0, "line": 0.95},
                {"runs": [(f"95% CI {ci_}", {"size": 12.5, "color": g_})], "after": 3},
                {"runs": [(f"10 年存活：切除 {v['lr10']:.0%}、移植 {v['lt10']:.0%}", {"size": 13.5, "color": w_})], "after": 1},
                (f"切除 {v['n0']} 人、移植 {v['n1']} 人", {"size": 12.5, "color": g_})],
                fill=C["red"] if on else C["tint"], line_color=None, name=f"{lab} {k}")
    text(s, MX, gy + 2 * ch_ + 0.22, 8.6, 0.3, "大數字：移植減切除的 10 年存活差（百分點）", size=12.5, color=C["muted"], name="單位")
    rx = 9.5
    rw = W - MX - rx
    text(s, rx, 1.75, rw, 0.7, "移植的好處，\n會跟著什麼改變？", size=17, bold=True, name="右標題")
    for k, (a_, b_, p_, on) in enumerate((("肝功能（ALBI）", "顯著", p_albi, True), ("NTR 風險", "剛達到顯著", p_risk, True), ("腫瘤分數", "不顯著", p_tum, False))):
        y = 2.65 + k * 0.98
        rule(s, rx, y - 0.08, rw, (T.ACCENT_5, 0.5), 0.5)
        text(s, rx, y, rw, 0.8, [{"runs": [(a_, {"size": 15, "bold": True})], "after": 1},
                                 [(f"p = {p_:.3f}", {"size": 16, "face": DISPLAY, "bold": True, "color": C["red"] if on else C["grey"]}), (f"　{b_}", {"size": 13.5, "color": C["muted"]})]],
             name=a_)
    text(s, rx, 5.55, rw, 0.6, "腫瘤分數：大小、多顆、AFP 合成", size=12, color=C["muted"], name="註解")
    node(s, MX, 6.2, WW, 0.55, [[("解讀　", {"bold": True, "color": C["red"]}), f"移植同時換掉病肝，所以肝功能差的人受益最多。但這一格只有 {CE['hi_poor']['n1']} 位移植病人，還要驗證"]],
         fill=C["tint"], line_color=None, size=15.5, name="解讀")

    # ------------------------------------------------------------ 策略與決策流程
    names5 = [("全部切除", "全部切除"), ("舊分數 ≥ 4 才移植", "舊分數 ≥ 4 才移植"), ("全部移植", "全部移植"), ("NTR 高風險才移植", "NTR 高風險才移植"),
              ("NTR 高風險且 ALBI 2–3 級才移植", "高風險且 ALBI 2–3 級\n才移植")]
    best = P["NTR 高風險且 ALBI 2–3 級才移植"]
    check(best["ci10"][0] > 0 and best["ci5"][0] < 0 and best["os10"] >= P["全部移植"]["os10"], "高風險且肝功能較差才移植：10 年優於全部切除、5 年不顯著、不輸全部移植")
    s = D.wide("只讓最適合的人移植，估計的存活不輸全部移植", stage=S2, src="outputs/course_numbers.json，analysis/28_course_numbers.py",
               notes=(
                   "最後把結果變成可以用的建議。左圖比較五種策略：如果全部的人照這個規則治療，估計的平均十年存活。"
                   f"全部切除是 {pc(P['全部切除']['os10'])}，全部移植是 {pc(P['全部移植']['os10'])}。只讓高風險而且肝功能較差的人移植，是 {pc(best['os10'])}，"
                   f"比全部切除多 {best['d10'] * 100:.0f} 個百分點，信賴區間 {best['ci10'][0] * 100:.0f} 到 {best['ci10'][1] * 100:.0f}。"
                   f"而且只有 {pc(best['share'])} 的人需要移植；這個比例是加權後的族群，實際的切除病人裡是 {pc(DE['high_poor']['share'])}。"
                   "右邊是對應的流程：先看 NTR 風險，再看肝功能，兩個都符合才優先討論直接移植。"
                   f"實際做了切除的 {F['compare']} 人裡，這群人十年存活只有 {pc(DE['high_poor']['os10'])}，其他人是六成到七成多。"
                   "要誠實說明：這個規則是看過同一批資料之後才提出來的，數字會偏樂觀，一定要用外院的病人驗證。五年的差距也還不顯著。"))
    text(s, MX, 1.72, 6.0, 0.35, "估計的平均 10 年存活", size=15, bold=True, name="圖表標題")
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, MX - 0.1, 2.02, 6.2, 3.55, [f"{n}（{pc(P[k]['share'])}）" for k, n in names5][::-1], [("10 年存活", [P[k]["os10"] for k, _ in names5][::-1], GREY)],
          fmt="0%", vmin=0, vmax=0.9, gap=45, size=13, label_size=15, point_colors=[C["red"]] + [GREY] * 4, value_axis=False, grid=False, name="五種策略的 10 年存活")
    text(s, MX, 5.62, 6.0, 0.3, "括號：需要移植的比例（加權後的族群）", size=12, color=C["muted"], name="比例")
    fx0 = 6.95
    fw0 = W - MX - fx0
    q1 = node(s, fx0, 1.75, 2.75, 0.8, ["預測 5 年 NTR", f"≥ {cut2:.1%}？"], fill=C["wine"], line_color=None, color=C["white"], size=15, bold=True, name="問題一")
    q2 = node(s, fx0, 3.2, 2.75, 0.8, ["肝功能較差？", "（ALBI 2–3 級）"], fill=C["wine"], line_color=None, color=C["white"], size=15, bold=True, name="問題二")
    q3 = node(s, fx0, 4.65, 2.75, 0.95, ["優先討論", "直接移植"], fill=C["lt"], line_color=None, color=C["white"], size=17, bold=True, name="建議移植")
    e1 = node(s, fx0 + 3.6, 1.75, fw0 - 3.6, 0.8, "先切除", line_color=C["lr"], lw=2.25, size=16, bold=True, name="先切除")
    e2 = node(s, fx0 + 3.6, 3.2, fw0 - 3.6, 0.8, ["先切除，", "密切追蹤"], line_color=C["lr"], lw=2.25, size=15, bold=True, name="先切除並追蹤")
    for a_, b_, ia, ib in ((q1, q2, 2, 0), (q2, q3, 2, 0), (q1, e1, 3, 1), (q2, e2, 3, 1)):
        arrow(s, a_, b_, ia=ia, ib=ib)
    for x, y, t in ((fx0 + 1.45, 2.7, "是"), (fx0 + 1.45, 4.15, "是"), (fx0 + 3.0, 1.82, "否"), (fx0 + 3.0, 3.27, "否")):
        text(s, x, y, 0.4, 0.3, t, size=13, color=C["muted"], name="是否")
    cap = lambda v: f"占 {pc(v['share'])}；切除後 10 年存活 {pc(v['os10'])}"  # noqa: E731
    text(s, fx0 + 3.0, 2.6, fw0 - 3.0, 0.5, cap(DE["rest"]), size=12, color=C["muted"], align=PP_ALIGN.RIGHT, name="比例 1")
    text(s, fx0 + 3.0, 4.05, fw0 - 3.0, 0.5, cap(DE["high_good"]), size=12, color=C["muted"], align=PP_ALIGN.RIGHT, name="比例 2")
    text(s, fx0 + 2.9, 4.85, fw0 - 2.9, 0.6, cap(DE["high_poor"]), size=13, bold=True, color=C["red"], name="比例 3")
    node(s, MX, 6.2, WW, 0.55, [[("注意　", {"bold": True, "color": C["amber"]}), ("規則是看過同一批資料後才定的，數字偏樂觀；用在病人之前，要先用外院資料驗證", {"color": C["white"]})]],
         fill=C["wine"], line_color=None, size=15.5, name="注意")

    # ============================================================ Discussion & Conclusion
    D.section("Discussion & Conclusion")
    share = EV["ntr"] / (EV["ntr"] + EV["tr"])
    s = D.wide("和文獻對照：NTR 比例與移植受益的方向一致",
               src="revised/outputs、outputs/groups_v2.md；Zhang 2022、Fuster-Anglada 2024、Lima 2023、Altaf 2024、Xia 2023、Yang 2023、Vitale 2015",
               notes=(
                   f"把我們的結果放回文獻裡看。第一，復發的人裡有 {pc(share)} 是 NTR，落在文獻的 28% 到 41% 之間，代表我們的資料和定義是合理的。"
                   f"第二，預測 NTR 的能力，我們的 C-index {float(mm[2]):.2f}，文獻大約 0.68 到 0.69，略低。可能的原因是我們只收 Milan 標準內的病人，腫瘤大小差異比較小，本來就比較難分。"
                   "第三，預測 MVI，文獻做到 0.84，是用多期 CT 原始檔加上放射科醫師判讀，我們只有單張截圖。"
                   "第四，高風險的人移植比較好，方向和 Yang 的研究一致，他們的差距更大。我們的五年差距還不顯著，要到十年才顯著。"
                   "第五，受益的人。Vitale 用模擬的方法發現，MELD 比較高，也就是肝功能比較差的人才受益，和我們看到的肝功能這個條件是同一個方向。"))
    table(s, MX, 1.8, [2.75, 3.25, 3.6, 2.73], [
        ["", "本研究", "文獻", "怎麼看"],
        ["復發中屬於 NTR 的比例", f"{pc(share)}（{EV['ntr']}／{EV['ntr'] + EV['tr']} 人）", ["28%（Zhang）、41%（Lima）", "35%（Fuster-Anglada）"], "落在文獻範圍內"],
        ["術前預測 NTR", [f"C-index {float(mm[2]):.2f}", f"5 年 AUC {float(mm[1]):.2f}"], ["C-index 0.68（Lima）", "AUC 0.72（Altaf）"], ["略低；可能因為只收", "Milan 內，差異較小"]],
        ["術前預測 MVI（AUC）", ["只用臨床 0.67", "加影像 0.64–0.71"], ["只用影像 0.72", "加臨床與判讀 0.84（Xia）"], "我們只有單張 JPG 截圖"],
        [["高風險者的存活", "移植 vs 切除"], [f"5 年 {hi['lt5']} vs {hi['lr5']}", f"10 年 {hi['lt10']} vs {hi['lr10']}"], ["5 年 88% vs 48%", "（依 MVI 風險，Yang）"], "方向一致"],
        ["誰從移植受益", ["NTR 高風險，", "而且 ALBI 2–3 級"], ["MELD ≥ 10 且沒有 MVI", "（模擬研究，Vitale）"], "都指向肝功能較差的人"]],
        row_hs=[0.46] + [0.87] * 5, size=15, aligns=["l"] * 4, bold_cols=(0,), head_colors={1: C["red"]}, name="與文獻對照")

    algo = [("集成", "集成（Cox＋森林＋提升）｜全部"), ("梯度提升", "梯度提升｜全部"), ("隨機存活森林", "隨機存活森林｜全部"), ("14 變項 Cox", "14 變項 Cox｜全部"),
            ("4 變項 Cox（採用）", "4 變項 Cox｜全部"), ("舊分數", "舊分數")]
    av = [(n, cells("model_v2", "## Milan 內", k)) for n, k in algo]
    up = max(max(cv(r) - cv(mm), float(r[2]) - float(mm[2])) for _, r in av)
    check(up < 0.01, "更複雜的模型最多只比 4 變項 Cox 多不到 0.01")
    s = D.side("換更強的演算法，\v只多不到 0.01", [
        *stat(f"+{up:.3f}", "C-index：最好的模型比 4 變項 Cox 多"),
        {"runs": [("瓶頸在資料，不在演算法。", {"bold": True})], "after": 8},
        {"runs": ["可能有幫助的新資訊："], "after": 4},
        {"runs": ["原始 CT（DICOM）的腫瘤邊緣"], "bullet": C["amber"], "after": 4},
        {"runs": ["PIVKA-II、HBV DNA、門脈高壓"], "bullet": C["amber"], "after": 4},
        {"runs": ["兩個年代一致的檢驗值"], "bullet": C["amber"]}],
        src="outputs/model_v2.md，analysis/25_model_v2.py",
        notes=(
            "大家可能會問：換更厲害的模型會不會更準？我們試過。在完全相同的切分下，比較 4 變項 Cox、14 變項 Cox、隨機存活森林、梯度提升，以及三者集成。"
            f"最好的只比 4 變項 Cox 多 {up:.3f}，而且折與折之間的差異就有 0.03 到 0.04，所以這個進步可以忽略。"
            "但和最下面的舊分數相比，所有模型都明顯比較好。"
            "這代表瓶頸不在演算法，而在資料裡的資訊量。比較可能有幫助的是新的資訊："
            "原始 CT 檔的腫瘤邊緣、PIVKA-II 和 HBV DNA 這些我們沒有的血液指標，以及讓兩個年代的檢驗值一致。"
            "所以最後選最簡單的 4 變項 Cox，好解釋，臨床上也容易算。"))
    text(s, SX, 0.55, SW, 0.35, "預測 NTR 的 C-index，Milan 內（從 0.5 亂猜開始）", size=15, bold=True, name="圖表標題")
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, SX - 0.1, 0.95, SW + 0.1, 5.8, [n for n, _ in av][::-1],
          [("時間外驗證（2013–2018 年）", [float(r[2]) for _, r in av][::-1], GREY), ("交叉驗證", [cv(r) for _, r in av][::-1], C["wine"])],
          fmt="0.000", vmin=0.5, vmax=0.7, gap=55, overlap=-6, size=14, label_size=13, name="各演算法的 C-index", value_axis=False, grid=False)

    s = D.wide("研究限制", src="outputs/revision_report.md「限制」",
               notes=(
                   "五個限制。第一，這是回溯性的觀察資料，醫師為什麼選移植、為什麼選切除，有些理由沒有記錄，加權只能校正有測量到的變項。"
                   "而且等待移植期間過世或退出的人不在資料裡，會讓移植看起來比較好。"
                   f"第二，移植組還是太小，主分析 {al['n1']} 人，高風險組 {hi['n1']} 人，高風險又肝功能較差的只有 {hp['n1']} 人。"
                   "第三，我們原本設定的主要比較是五年，五年的差距還不顯著，十年是次要比較；而且比較了很多個分組，沒有校正多重比較，規則也是看過資料後才定的。"
                   "第四，資料都來自同一家醫院，模型會高估新年代的風險，用之前要重新校準。"
                   "第五，影像是單張截圖，標註邊界沒有經過醫師確認；也沒有移植後復發的日期，所以移植後復發只能用死亡替代。"))
    y = 1.82
    for k, (ttl, body) in enumerate([
        ("觀察性資料", "醫師選擇治療的理由沒有全部記錄；等待移植時過世或退出的人不在資料裡"),
        ("移植組太小", f"主分析 {al['n1']} 人，高風險 {hi['n1']} 人，其中肝功能較差的只有 {hp['n1']} 人"),
        ("初步證據", "主要比較（5 年）還不顯著；比較了多個分組，規則也是看過資料後才定的"),
        ("單一醫院", "新年代的 NTR 風險被高估，需要重新校準，也需要外院資料驗證"),
        ("影像與標籤", "單張 JPG 截圖、邊界未經醫師確認；沒有移植後復發的日期")]):
        if k:
            rule(s, MX, y - 0.02, WW, (T.ACCENT_5, 0.5), 0.5)
        text(s, MX, y, 0.7, 0.92, [[num(str(k + 1), 30, C["red"])]], anchor=MSO_ANCHOR.MIDDLE, name=f"限制 {k + 1}")
        text(s, MX + 0.75, y, 2.6, 0.92, ttl, size=19, bold=True, anchor=MSO_ANCHOR.MIDDLE, name=ttl)
        text(s, MX + 3.45, y, WW - 3.45, 0.92, body, size=17, anchor=MSO_ANCHOR.MIDDLE, name=f"{ttl} 說明")
        y += 0.97

    s = D.prs.slides.add_slide(D.lay["close"])
    D._common(s, "結論", None, None, (
        "三個結論，對應一開始的三個問題。第一，影像可以自動找到腫瘤，代表切片 Dice 中位數 0.90、偵測率 95%，但用來預測 MVI 還沒有比臨床資料好，需要更好的影像和醫師確認的邊界。"
        f"第二，手術前就能估計 NTR 風險。只用四個變項，C-index {float(mm[2]):.2f}，比臨床原本的分數 {float(oo[2]):.2f} 好，差距達到顯著；不過這還是中等的預測力，適合分組，不適合單獨決定一位病人的治療。"
        f"第三，最可能受益於直接移植的，是 NTR 高風險而且肝功能較差的人，十年存活多 {hp['v10'][0]:.0f} 個百分點，信賴區間 {hp['v10'][1]:.0f} 到 {hp['v10'][2]:.0f}，但只有 {hp['n1']} 位移植病人，需要驗證。"
        "接下來有四件事：用其他醫院的移植病人驗證；取得原始 CT 和醫師確認的邊界；補上移植後復發和肝衰竭的正式標籤；用近年的病人重新校準模型。謝謝大家。"))
    y = 1.95
    for k, (ttl, body) in enumerate([
        ("影像能自動找到腫瘤，但還不能取代臨床資料", "代表切片 Dice 中位數 0.90、偵測率 95%；加進 MVI 預測沒有進步"),
        ("手術前就能估計 NTR 風險，而且比舊分數準", f"4 個變項，C-index {float(mm[2]):.2f} vs {float(oo[2]):.2f}（2013–2018 年病人，差距顯著）"),
        ("最可能受益於直接移植的人：高風險且肝功能較差", f"10 年存活 {sg(format(hp['v10'][0], '+.0f'))} 個百分點（95% CI {ci10(hp)}），\n但移植只有 {hp['n1']} 人，需要驗證")]):
        text(s, MX + 0.15, y - 0.12, 0.8, 1.1, [[num(str(k + 1), 48, C["amber"])]], name=f"結論 {k + 1}")
        text(s, MX + 1.0, y, 7.0, 1.3, [{"runs": [(ttl, {"size": 21, "bold": True, "color": C["white"]})], "after": 5},
                                        (body, {"size": 15, "color": C["soft"]})], name=f"結論 {k + 1} 內容")
        y += 1.55
    text(s, 9.0, 1.98, 3.85, 0.4, [("接下來", {"size": 17, "bold": True, "color": C["amber"]})], name="接下來")
    text(s, 9.0, 2.5, 3.83, 4.0, [{"runs": [t], "after": 14, "line": 1.12, "bullet": C["amber"]} for t in (
        "用其他醫院的移植病人，驗證高風險組的結果", "取得原始 CT（DICOM）與醫師確認的腫瘤邊界",
        "補上移植後復發、切除後肝衰竭的正式標籤", "用近年的病人重新校準模型")],
        size=16, color=C["white"], name="下一步")

    # ============================================================ 附錄
    D.section("Appendix")

    # ------------------------------------------------------------ 5 分組
    a_, b_ = "### Milan 內", "### 全部切除"
    k100 = "**資料找切點，每組至少 100 人**"
    i100, j100 = K.R["groups_v2"].find(k100), K.R["groups_v2"].find("**資料找切點，每組至少 50 人**")
    cut_txt = lambda i: K.R["groups_v2"][i:i + 200].split("（")[1].split("）")[0]  # noqa: E731
    check(cut_txt(i100) == cut_txt(j100), "兩種最低人數得到相同切點")
    cp = re.findall(r"風險 ([\d.]+%)、([\d.]+%)", K.R["groups_v2"][i100:i100 + 200])[0]
    top = {q: (cells("groups_v2", a_, f"前 {q}%"), cells("groups_v2", b_, f"前 {q}%")) for q in (33, 20, 10)}
    g3 = {k: K.R["groups_v2"][i100:].split(f"| {k} |")[1].split("|")[0:4] for k in ("低", "中", "高", "低（驗證）", "中（驗證）", "高（驗證）")}
    g3 = {k: [x.strip() for x in v] for k, v in g3.items()}
    s = D.wide("取消人數相同：Milan 內的高風險組沒有更集中", src="圖 20、outputs/groups_v2.md A 節，analysis/26_groups_v2.py",
               notes=("李醫師建議不要強迫每組人數一樣，因為真正高風險的人會被稀釋。我們讓資料自己找切點，條件是每組至少 50 人或 100 人，兩種設定得到一樣的切點。"
                      f"結果三組變成 {g3['低'][0]}、{g3['中'][0]}、{g3['高'][0]} 人，高風險組的五年 NTR 是 {g3['高'][1]}，和原本差不多。"
                      f"我們也把高風險組越縮越小。在 Milan 內，縮到前 10%，NTR 也只到 {top[10][0][1]}。不過十年存活從前 33% 的 {top[33][0][3]} 降到前 10% 的 {top[10][0][3]}，代表這些人確實比較危險。"
                      f"如果看全部切除病人，李醫師的想法就很明顯：前 10% 的人，五年 NTR 高達 {top[10][1][1]}。"
                      "原因是 Milan 內的腫瘤本來就都不大，彼此很像，單靠術前資料很難再挑出更高風險的一群。"
                      f"在 2013 到 2018 年的病人驗證，低風險和中風險的 NTR 幾乎一樣，所以實際上只分得出高風險和其他人。"))
    _, fy, fw, fh = fig_in(s, "20", MX, 1.7, 7.6, 3.4, "三等分與資料找切點兩種分組的 NTR 累積發生率")
    text(s, MX, fy + fh + 0.2, 7.6, 1.6, bullets([
        f"兩種最低人數（50、100 人）得到相同的切點：風險 {cp[0]} 與 {cp[1]}。",
        f"2013–2018 年驗證：低、中兩組的 5 年 NTR 相近（{g3['低（驗證）'][1]}、{g3['中（驗證）'][1]}），\n高風險組仍然較高（{g3['高（驗證）'][1]}），所以實際上能分出兩群人。"]), size=15, name="分組說明")
    tx = 8.5
    text(s, tx, 1.75, W - MX - tx, 0.35, "高風險組縮小後的 5 年 NTR", size=15, bold=True, name="表格標題")
    table(s, tx, 2.15, [1.53, 1.4, 1.4], [["取風險最高的", "Milan 內", "全部切除"]] + [[f"前 {q}%", top[q][0][1], top[q][1][1]] for q in (33, 20, 10)],
          row_hs=[0.45] + [0.6] * 3, size=17, head_size=13, hi_rows=(3,), name="縮小高風險組")
    text(s, tx, 4.65, W - MX - tx, 1.6, [[("結論　", {"bold": True, "color": C["red"]}), "這個想法在全部切除病人\n成立；Milan 內的病人彼此太像，\n縮小也集中不了多少。"]],
         size=15.5, line=1.1, name="分組結論")

    dc = J["dca"]
    s = D.side("依模型決定，\v淨效益比\v舊分數高", [
        *stat(f"{pc(dc['lo'])}–{pc(dc['hi'])}", "模型淨效益最高的門檻範圍", 38),
        f"門檻 20% 時，每 100 人的淨效益：\n模型 {dc['at20']['model']:.1f}、舊分數 {dc['at20']['old']:.1f}、\n全部移植 {sg(format(dc['at20']['all'], '.1f'))}。",
        ("門檻：NTR 機率高到多少，才願意改做移植。這是價值判斷，要由臨床團隊決定。", {"size": 13.5})], stage=S2,
        src="圖 24，outputs/course_numbers.json，analysis/28_course_numbers.py",
        notes=(
            "備用頁。Decision curve 看模型拿來做決定有沒有用。橫軸是門檻，也就是 NTR 機率高到多少才願意移植；縱軸是淨效益，越高越好。"
            f"門檻在 {pc(dc['lo'])} 到 {pc(dc['hi'])} 之間時，紅線在最上面，代表依模型決定，比依舊分數、全部移植或全部切除都好。"
            "這裡假設移植之後就不會發生 NTR，所以是理想狀況。"))
    fig_in(s, "24", SX, 0.5, SW, SB - 0.4, "Decision curve：模型、舊分數、全部移植、全部切除", "mid")

    p3n = find("p3_p4_proxy", r"全部 (\d+) 位移植病人，死亡 (\d+)")
    mi_, mo_ = (find("p3_p4_proxy", rf"\| {k} \| \d+ \| \d+ \| (\d+%)")[0] for k in (r"符合 Metroticket 2\.0", r"不符合"))
    li_, lo_ = (find("p3_p4_proxy", rf"\| {k} \| \d+ \| \d+ \| (\d+%)")[0] for k in (r"Milan 內", r"超出 Milan"))
    hr_, hp_ = find("p3_p4_proxy", r"不符合 Metroticket 2\.0 \| ([\d.]+) \([^)]*\) \| ([\d.]+)")
    check(float(hp_) > 0.05, "Metroticket 的差異不顯著")
    p4n = find("p3_p4_proxy", r"全部切除病人 n = (\d+)，90 天內死亡 (\d+)，([\d.]+%)")
    s = D.wide("移植後復發與肝衰竭，目前只能用替代指標", stage=S2, src="圖 17（新移植資料重跑），revised/outputs/p3_p4_proxy.md",
               notes=(
                   f"備用頁。移植後復發和切除後肝衰竭，資料都沒有正式標籤。左圖用移植後死亡代替復發：不符合 Metroticket 2.0 的人，五年存活 {mo_}，符合的人 {mi_}，"
                   f"風險 {hr_} 倍，但不顯著。右表用切除後 90 天內死亡代替肝衰竭：{int(p4n[0]):,} 人中 {p4n[1]} 人死亡，肝功能越差比例越高，不過最差的組人數很少。"))
    fx, fy, fw, fh = fig_in(s, "17", MX, 1.85, 7.55, 3.2, "移植後整體存活：依 Milan 標準與 Metroticket 2.0 分組")
    text(s, MX, fy + fh + 0.2, 7.4, 1.5, [
        {"runs": [(f"移植後復發 → 用移植後死亡代替（{p3n[0]} 人，死亡 {p3n[1]} 人）", {"bold": True})], "after": 4},
        {"runs": [f"符合 vs 不符合 Metroticket 2.0：5 年存活 {mi_} vs {mo_}（HR {hr_}，不顯著）"], "after": 4},
        f"Milan 內 vs 超出：5 年存活 {li_} vs {lo_}（不顯著）"], size=14.5, name="P3 說明")
    x2 = 8.5
    text(s, x2, 1.8, W - MX - x2, 0.65, [("切除後肝衰竭 → 用 90 天內死亡代替", {"bold": True}), (f"{int(p4n[0]):,} 人，死亡 {p4n[1]} 人（{p4n[2]}）", {"size": 13, "color": C["muted"]})],
         size=14.5, name="P4 說明")
    r4 = []
    for lab, a_, b_ in (("ALBI 1 級", "ALBI grade", "1"), ("ALBI 2 級", "ALBI grade", "2"), ("Child-Pugh 5 分", "Child-Pugh 分數", "5"), ("Child-Pugh 6 分", "Child-Pugh 分數", "6"),
                        ("Child-Pugh ≥ 7 分", "Child-Pugh 分數", "≥ 7"), ("ICG R15 < 10%", "ICG R15", "< 10%"), ("ICG R15 10–20%", "ICG R15", "10–20%"), ("ICG R15 > 20%", "ICG R15", "> 20%")):
        n_, q_ = find("p3_p4_proxy", rf"\| {a_} \| {b_} \| (\d+) \| \d+ \| ([\d.]+%)")
        r4.append([lab, f"{int(n_):,}", q_])
    table(s, x2, 2.5, [1.95, 1.15, 1.23], [["肝功能指標", "人數", "90 天死亡"]] + r4, row_hs=[0.42] + [0.44] * 8, size=14, head_size=13, name="90 天死亡率")

    # ------------------------------------------------------------ 9 版本比較
    s = D.wide("和 Data-health 版本比較，各取較好的部分", src="github.com/cs113062273-bot/Data-health（2026-12-15）的報告；outputs/revision_report.md",
               notes=("Data-health 版本也做了改良，我們逐項比較，各取較好的部分。"
                      "資料清理，他們先找到重複紀錄，也反推出舊分數的規則，我們驗證之後採用。"
                      f"預測模型，他們最好的隨機森林是 0.658，我們的 4 變項模型是 {float(model[2]):.3f}，差不到 0.01，我們選比較簡單、移植病人也能算的。"
                      "影像分割，他們的 v3 比較好，平均 Dice 0.83，我們是 0.80。這部分採用他們的結果，數字引自他們的報告，我們沒有重跑。"
                      "它的限制也要說：在 18 張沒有腫瘤的影像中，有 17 張會誤畫出腫瘤，所以只能用在已經知道有腫瘤的病人。"
                      "影像預測 MVI，他們 0.70，比我們的 0.64 高，但和只用臨床資料的 0.67 相比，還沒有顯著差別。"
                      "李醫師提到模型可能太依賴某一張影像，而且邊界不準。這需要完整的 CT 序列和確認過的邊界，是下一階段的工作。"))
    sm = {"size": 12, "color": C["muted"], "bold": False}
    table(s, MX, 1.8, [3.2, 2.6, 2.9, 3.63], [
        ["項目", "我們原版", "Data-health 版", "最後採用"],
        ["重複紀錄、舊分數規則", "沒有", "有", "Data-health（已驗證）"],
        [["預測 NTR 的 C-index", ("Milan 內、新年代", sm)], "0.63（14 變項）", "0.66（隨機森林）", f"{float(model[2]):.2f}（4 變項，最簡單）"],
        [["腫瘤分割 Dice 平均", ("代表切片", sm)], "0.80", "0.83", ["Data-health v3", ("無腫瘤的影像會誤畫（17／18 張）", sm)]],
        [["用影像預測 MVI 的 AUC", ("只用臨床：0.67", sm)], "0.64", "0.70", "都還沒有顯著優於臨床"],
        ["切除 vs 移植的移植人數", "45", "45", f"{al['n1']}（新資料，排除曾切除者）"]],
        row_hs=[0.45] + [0.8] * 5, size=16, head_size=14, aligns=["l", "c", "c", "l"], bold_cols=(0, 3), name="版本比較")

    # ------------------------------------------------------------ 10 待確認
    s = D.wide("請李醫師確認的事，以及下一步", src="outputs/cleaning_log_v2.md、revision_report.md",
               notes=("最後是想請李醫師確認的事。第一，移植檔有兩個死亡欄位，13 位病人互相矛盾，哪一欄才對。"
                      "第二，哪些移植病人以前切除過。分數表只列了一部分，還有 105 位移植病人沒有列到，我們只能看註記。"
                      "第三，移植後的復發日期。說明頁提到有，但檔案裡找不到這一欄。第四，切除組編碼 2 和 9 的意思。"
                      "第五，有沒有等待期間過世或退出的病人，這會影響移植組的公平性。"
                      "下一步，等跨院或國外的移植資料，用完全沒看過的病人驗證高風險組的結果。影像方面，等完整的 CT 序列，必要時到醫院運算。"))
    check("沒有列到的移植病人 105 人" in log, "分數表沒有列到的移植病人 105 人")
    text(s, MX, 1.7, 6.8, 0.4, "想請李醫師確認", size=19, bold=True, color=C["red"], name="確認標題")
    y = 2.2
    for k, (a, b) in enumerate([
        ("移植檔的兩個死亡欄位，哪一欄對？", "OS_code 與 mortality 有 13 人互相矛盾"),
        ("哪些移植病人以前切除過？", "分數表沒有列到的 105 人，只能看 CT 欄的註記"),
        ("移植後的復發日期在哪裡？", "說明頁提到有，檔案裡找不到這一欄"),
        ("切除組 OS_code 的 2 和 9 是什麼？", "48 人與 374 人；目前當成死亡與失聯"),
        ("有沒有等待期間過世或退出的人？", "少了這些人，會讓移植看起來比較好")]):
        text(s, MX, y, 0.6, 0.82, [[num(str(k + 1), 28, C["red"])]], anchor=MSO_ANCHOR.MIDDLE, name=f"確認 {k + 1}")
        text(s, MX + 0.65, y, 6.2, 0.82, [{"runs": [(a, {"size": 16.5, "bold": True})], "after": 1}, (b, {"size": 13.5, "color": C["muted"]})],
             anchor=MSO_ANCHOR.MIDDLE, name=a)
        y += 0.9
    text(s, 7.95, 1.7, 4.9, 0.4, "下一步", size=19, bold=True, color=C["red"], name="下一步標題")
    text(s, 7.95, 2.35, 4.88, 3.9, bullets([
        "用其他醫院或國外的移植病人，\n驗證高風險組的 10 年結果",
        "取得完整 CT 序列，用多張切片\n訓練，改善腫瘤邊界",
        "影像無法移出時，到長庚醫院運算",
        "補上移植後復發，完成移植後復發\n的預測（P3）"], after=16), size=17, name="下一步")

    for sl in D.prs.slides:
        S.breaks(sl._element)
    s = D.wide("哪些內容不是由本資料計算的", src="outputs/revision_report.md、README.md",
               notes=("備用頁。除了這張表列出的內容，簡報裡所有的圖和數字，都由 analysis 資料夾的程式從醫院提供的去識別化原始檔計算，重跑可以得到相同結果。"))
    table(s, MX, 1.85, [3.2, WW - 3.2], [
        ["類別", "內容"],
        ["引用的文獻數字", "Related Works 與文獻對照頁的數字，來自各論文的摘要或全文（書目見最後一頁）"],
        ["引用的組內另一版本", "Data-health 的分割 v3（平均 Dice 0.83）與 MVI AUC 0.70，引自它公開的報告，我們沒有重跑"],
        ["文獻或臨床慣例的門檻", "Milan 標準；Metroticket 2.0；ALBI 分級 −2.60／−1.39；標準化差 0.1；舊分數以 4 分為界"],
        ["我們選定的設定", "主分析年代 2005–2018；每一風險層至少 100 人；Cox 的 ridge 強度"],
        ["編碼的判讀", "存活編碼已由臨床端確認；切除組編碼 2 當死亡、9 當失聯，以及哪些人曾切除過，仍待確認"],
        ["替代結局", "移植後復發用移植後死亡代替；切除後肝衰竭用 90 天內死亡代替"]],
        row_hs=[0.46] + [0.7] * 6, size=15, aligns=["l", "l"], bold_cols=(0,), name="資料來源說明")

    s = D.wide("參考文獻", notes="備用頁。20 篇書目都已逐篇核對，簡報引用的數字來自各論文的摘要或全文。")
    refs = [
        "Mazzaferro V, et al. Liver transplantation for the treatment of small hepatocellular carcinomas in patients with cirrhosis. N Engl J Med 1996;334:693–699.",
        "Koh JH, et al. Liver resection versus liver transplantation for hepatocellular carcinoma within Milan criteria: a meta-analysis of 18,421 patients. Hepatobiliary Surg Nutr 2022;11:78–93.",
        "Vitale A, et al. Survival Benefit of Liver Transplantation Versus Resection for Hepatocellular Carcinoma: Impact of MELD Score. Ann Surg Oncol 2015;22:1901–1907.",
        "Yang P, et al. Liver resection versus liver transplantation for hepatocellular carcinoma within the Milan criteria based on estimated microvascular invasion risks. Gastroenterol Rep 2023;11:goad035.",
        "Zhang XF, et al. Non-transplantable Recurrence After Resection for Transplantable Hepatocellular Carcinoma: Implication for Upfront Treatment Choice. J Gastrointest Surg 2022;26:1021–1029.",
        "Lima HA, et al. TBS-Based Preoperative Score to Predict Non-transplantable Recurrence and Identify Candidates for Upfront Resection Versus Transplantation for Hepatocellular Carcinoma. Ann Surg Oncol 2023;30:3363–3373.",
        "Altaf A, et al. Impact of an artificial intelligence based model to predict non-transplantable recurrence among patients with hepatocellular carcinoma. HPB 2024;26:1040–1050.",
        "Fuster-Anglada C, et al. Histological predictors of aggressive recurrence of hepatocellular carcinoma after liver resection. J Hepatol 2024;81:995–1004.",
        "Imamura H, et al. Risk factors contributing to early and late phase intrahepatic recurrence of hepatocellular carcinoma after hepatectomy. J Hepatol 2003;38:200–207.",
        "Kim HU, et al. Machine Learning-Based Selection of Resection vs Transplant and Survival in Hepatocellular Carcinoma. JAMA Netw Open 2025;8:e2532353.",
        "Mazzaferro V, et al. Metroticket 2.0 Model for Analysis of Competing Risks of Death After Liver Transplantation for Hepatocellular Carcinoma. Gastroenterology 2018;154:128–139.",
        "Bilic P, et al. The Liver Tumor Segmentation Benchmark (LiTS). Med Image Anal 2023;84:102680.",
        "Ronneberger O, et al. U-Net: Convolutional Networks for Biomedical Image Segmentation. MICCAI 2015:234–241.",
        "Xie E, et al. SegFormer: Simple and Efficient Design for Semantic Segmentation with Transformers. NeurIPS 2021.",
        "Kirillov A, et al. Segment Anything. ICCV 2023:4015–4026.",
        "Hu H, et al. A non-smooth tumor margin on preoperative imaging assesses microvascular invasion of hepatocellular carcinoma: A systematic review and meta-analysis. Sci Rep 2017;7:15375.",
        "Xia TY, et al. Predicting Microvascular Invasion in Hepatocellular Carcinoma Using CT-based Radiomics Model. Radiology 2023;307:e222729.",
        "Li F, et al. Balancing Covariates via Propensity Score Weighting. J Am Stat Assoc 2018;113:390–400.",
        "Vickers AJ, Elkin EB. Decision curve analysis: a novel method for evaluating prediction models. Med Decis Making 2006;26:565–574.",
        "Johnson PJ, et al. Assessment of Liver Function in Patients With Hepatocellular Carcinoma: A New Evidence-Based Approach—The ALBI Grade. J Clin Oncol 2015;33:550–558.",
    ]
    for c, (a_, b_) in enumerate([(0, 9), (9, 20)]):
        text(s, MX + c * 6.3, 1.8, 6.03, 5.0, [
            {"runs": [(f"{k + 1}.  ", {"bold": True, "color": C["red"]}), refs[k]], "after": 4.5, "hang": 0.2 if k < 9 else 0.28}
            for k in range(a_, b_)], size=10.5, name=f"參考文獻 {c + 1}")

    for sl in D.prs.slides:
        S.breaks(sl._element)
    D.save(out_path)
    return out_path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else OUT
    if target.exists() and "課程簡報_修訂版" not in target.name and "draft" not in target.name:
        raise SystemExit("不可以覆蓋既有的簡報。")
    print(f"已輸出：{build(target)}")
