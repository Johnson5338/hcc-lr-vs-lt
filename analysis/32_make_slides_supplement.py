"""
32_make_slides_supplement.py — 補充投影片（PowerPoint，16:9），版型與 31_make_slides_course.py 相同。

內容：第二輪測試（結果還能不能更好），以及李醫師課程簡報第 13–18 頁構想的資料檢驗。
      章節標籤沿用課程簡報（Results、Discussion & Conclusion），每一頁都可以直接複製到課程簡報裡。
本程式只借用 31 的版型與繪圖函式，不會讀取或改動 HCC_LR_vs_LT_課程簡報_*.pptx。

內容來源
  圖：outputs/figures/18、19（分析程式輸出的原檔）。
  數字：outputs/p2_more.md、seg_tta.md、mvi_more.md、benefit_policy.md。
        每一頁用到的數字都先用 need() 對照報告原文，對不上就中止，避免簡報和報告不一致。
  CT 影像：segmentation_slices/ 的真實切片；多尺度預測來自 data_clean/seg512/pred_segformer_tta.npy（16_seg_tta.py）。
  文獻：Altaf 2024、Lima 2023、Vitale 2015 的數字沿用課程簡報核對過的書目。

輸出：HCC_LR_vs_LT_補充投影片_<日期>.pptx（專案根目錄；也可以在命令列指定輸出路徑）
中間檔：outputs/slide_assets/supplement/
"""
import copy
import datetime as dt
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from lxml import etree
from PIL import Image
from pptx.chart.data import XyChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_MARKER_STYLE, XL_TICK_MARK
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Pt

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "analysis" / file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M = load("course_deck", "31_make_slides_course.py")      # 只取版型與繪圖函式；它的 build() 不會被執行
W, H, MX, SX, SW, SB, WW, WY = M.W, M.H, M.MX, M.SX, M.SW, M.SB, M.WW, M.WY
C, T, I, S1, S2 = M.C, M.T, M.I, M.S1, M.S2
text, node, table, chart, rule, picture, fig_in, stat = M.text, M.node, M.table, M.chart, M.rule, M.picture, M.fig_in, M.stat
ASSET = ROOT / "outputs" / "slide_assets" / "supplement"
OUT = ROOT / f"HCC_LR_vs_LT_補充投影片_{dt.date.today():%Y%m%d}.pptx"
GREY = (T.ACCENT_5, 0.35)                 # 圖表裡的對照色（與課程簡報相同）
LEE = "李醫師課程簡報"

REPORTS = {n: (ROOT / "outputs" / f"{n}.md").read_text(encoding="utf-8").replace("−", "-")
           for n in ("p2_more", "seg_tta", "mvi_more", "benefit_policy")}


def breaks(el) -> None:
    """文字裡的「\n」改成同一段內的強制換行（格式不變），用來控制中文折行的位置。"""
    for r in list(el.iter(qn("a:r"))):
        t = r.find(qn("a:t"))
        if t is None or "\n" not in (t.text or ""):
            continue
        parts = t.text.split("\n")
        t.text, prev = parts[0], r
        for part in parts[1:]:
            br, nr = etree.Element(qn("a:br")), copy.deepcopy(r)
            if r.find(qn("a:rPr")) is not None:
                br.append(copy.deepcopy(r.find(qn("a:rPr"))))
            nr.find(qn("a:t")).text = part
            prev.addnext(br)
            br.addnext(nr)
            prev = nr


def need(report: str, *snippets: str) -> None:
    """投影片上的數字必須仍在分析報告裡。報告重跑後若有變動，這裡會中止。"""
    for sn in snippets:
        if sn.replace("−", "-") not in REPORTS[report]:
            raise SystemExit(f"outputs/{report}.md 找不到「{sn}」。報告的數字可能已更新，請對照後修改本程式。")


# ---------------------------------------------------------------- 素材：多尺度推論多抓到的代表切片
def seg_assets() -> list[dict]:
    """1.0× 整張沒有預測、改用多尺度後碰到腫瘤的代表切片：真實 CT、現有標註（綠）、多尺度預測（橘）。"""
    ev = load("segeval", "13_seg_eval.py")
    data = ROOT / "data_clean" / "seg512"
    meta = pd.read_csv(data / "meta.csv", dtype={"patient": str})
    masks = np.load(data / "masks.npy", mmap_mode="r")
    tta = np.load(data / "pred_segformer_tta.npy", mmap_mode="r")
    saved = np.zeros(masks.shape, np.uint8)
    for k in sorted(meta.fold.unique()):
        saved[meta.fold.values == k] = np.load(data / f"pred_segformer_fold{k}.npy")
    ASSET.mkdir(parents=True, exist_ok=True)
    out = []
    for i in np.where(meta.is_source.values)[0]:
        if ev.binarize(saved[i]).sum():
            continue
        pred = ev.binarize(np.asarray(tta[i]))
        m = ev.metrics(pred, np.asarray(masks[i]))
        if not m["detected"]:
            continue
        r = meta.iloc[i]
        img, gt, _ = M.load_slice(f"P{int(r.patient):03d}_{r.stem}")
        s = max(int(r.orig_h), int(r.orig_w))                     # 512 → 原始大小（與 15_export_seg_slices.py 相同）
        big = np.asarray(Image.fromarray(pred.astype(np.uint8) * 255).resize((s, s), Image.BILINEAR))
        pr = big[int(r.pad_top):int(r.pad_top) + int(r.orig_h), int(r.pad_left):int(r.pad_left) + int(r.orig_w)] > 127
        ys, xs = np.where(gt | pr)
        cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
        half = max(max(np.ptp(xs), np.ptp(ys)) * 0.95, 0.15 * max(img.shape[:2]))
        box = tuple(int(round(v)) for v in (cx - half, cy - half, cx + half, cy + half))
        path = ASSET / f"rescued_{r.stem}.jpg"
        M.render(img, box, (640, 640), contours=[(gt, M.GT_RGB), (pr, M.PRED_RGB)], width=6).save(path, quality=92)
        out.append({"stem": r.stem, "dice": float(m["dice"]), "path": path})
    return sorted(out, key=lambda d: -d["dice"])


# ---------------------------------------------------------------- 補充的繪圖函式
def num(t: str, size: float, color=C["wine"]):
    return (t, {"size": size, "face": M.DISPLAY, "bold": True, "color": color})


def line(slide, x1, y1, x2, y2, color=C["grey"], lw=1.0, dash=False, name="線"):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, I(x1), I(y1), I(x2), I(y2))
    c.line.width = Pt(lw)
    M.set_color(c.line.color, color)
    if dash:
        c.line.dash_style = MSO_LINE.DASH
    c.name = name
    return c


def dot(slide, x, y, d, color, name="點"):
    s = slide.shapes.add_shape(MSO_SHAPE.OVAL, I(x - d / 2), I(y - d / 2), I(d), I(d))
    s.fill.solid()
    M.set_color(s.fill.fore_color, color)
    s.line.fill.background()
    s.name = name
    return s


def tag(slide, page: str):
    """寬版右上角：這一頁檢驗的是李醫師課程簡報的哪一頁。"""
    return text(slide, W - MX - 5.2, 0.46, 5.2, 0.36, [(f"檢驗的構想：{LEE}{page}", {"size": 12.5, "color": C["muted"]})],
                align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE, name="構想出處")


def bullets(items, color=C["red"], after=7, **kw):
    return [{"runs": it if isinstance(it, list) else [it], "bullet": color, "after": after, "line": 1.1, **kw} for it in items]


def xy_chart(slide, x, y, w, h, series, name, descr, xmax, ymin, ymax):
    """series：(名稱, [(x, y)…], 顏色, [標籤位置…])。直線連接各點，每個點標出數值。"""
    cd = XyChartData()
    for nm, pts, _, _ in series:
        sr = cd.add_series(nm)
        for px, py in pts:
            sr.add_data_point(px, py)
    gf = slide.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES, I(x), I(y), I(w), I(h), cd)
    gf.name = name
    gf._element.nvGraphicFramePr.cNvPr.set("descr", descr)
    ch = gf.chart
    ch.font.size = Pt(13)
    M.set_color(ch.font.color, C["muted"])
    dr = ch._chartSpace.find(qn("c:txPr")).find(".//" + qn("a:defRPr"))
    etree.SubElement(dr, qn("a:latin"), typeface="+mn-lt")
    etree.SubElement(dr, qn("a:ea"), typeface="+mn-ea")
    ch.has_title = False
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(13)
    xa, ya = ch.category_axis, ch.value_axis
    xa.minimum_scale, xa.maximum_scale, xa.major_unit = 0, xmax, 1
    xa.tick_labels.number_format = '0" 年"'
    xa.tick_labels.number_format_is_linked = False
    xa.has_major_gridlines = False
    xa.major_tick_mark = XL_TICK_MARK.NONE
    M.set_color(xa.format.line.color, (T.ACCENT_5, 0.4))
    ya.minimum_scale, ya.maximum_scale, ya.major_unit = ymin, ymax, 0.1
    ya.tick_labels.number_format = "0%"
    ya.tick_labels.number_format_is_linked = False
    ya.has_major_gridlines = True
    ya.major_gridlines.format.line.color.rgb = M.GRID
    ya.major_gridlines.format.line.width = Pt(0.75)
    ya.format.line.fill.background()
    ya.major_tick_mark = XL_TICK_MARK.NONE
    for i, (nm, pts, col, pos) in enumerate(series):
        s = ch.plots[0].series[i]
        s.format.line.width = Pt(2.75)
        M.set_color(s.format.line.color, col)
        s.marker.style = XL_MARKER_STYLE.CIRCLE
        s.marker.size = 9
        s.marker.format.fill.solid()
        M.set_color(s.marker.format.fill.fore_color, col)
        M.set_color(s.marker.format.line.color, C["white"])
        for j, ((px, py), p) in enumerate(zip(pts, pos)):
            dl = s.points[j].data_label
            dl.position = p
            dl.text_frame.text = f"{py:.0%}"
            r = dl.text_frame.paragraphs[0].runs[0]
            r.font.size = Pt(14)
            r.font.bold = True
            M.set_color(r.font.color, col)
    return ch


# ================================================================ 內容
def build(out_path: Path) -> Path:
    D = M.Deck()
    p = D.prs.core_properties
    p.title = "補充投影片：結果還能更好嗎？構想經得起資料檢驗嗎？"
    p.subject = "課程期末簡報補充：HCC 切除 vs 移植，第二輪測試"

    # ------------------------------------------------------------ 封面
    need("p2_more", "| MT（14 個變項） | 不更新（目前的做法） | 0.635 | 17.7% | 1.44（1.08–2.03） | 24% |",
         "| MT（14 個變項） | 重新校準（只調整體高低） | 0.635 | 11.8% | 0.96（0.72–1.35） | 1% |")
    need("benefit_policy", "| 全部切除 | 0% | 79.4% | — |", "| NTR 風險 ≥ 20% 才移植 | 30% | 81.1% | +1.7（-5.3 至 +7.8） |",
         "| 全部移植 | 100% | 79.0% | -0.4（-14.6 至 +11.9） |")
    D.section("封面")
    s = D.prs.slides.add_slide(D.lay["dark"])
    s.shapes.title.text = "結果還能更好嗎？\v構想經得起資料檢驗嗎？"
    s.placeholders[1].text = f"第二輪測試，以及{LEE}\v第 13–18 頁構想的資料版"
    text(s, MX + 0.15, 0.72, 6.0, 0.4, [("課程期末專題　補充投影片", {"size": 15, "color": C["amber"], "bold": True})], name="標籤")
    text(s, MX + 0.15, 5.55, 6.2, 1.3, [
        {"runs": ["資料　林口長庚紀念醫院（去識別化）"], "after": 3},
        {"runs": ["課程指導　Po-Chih Kuo　　臨床指導　Jin-Chiao Lee, MD"], "after": 3},
        "2026 年 12 月"], size=13, color=C["soft"], name="資料與指導")
    y = 1.2
    for k, (n, cap) in enumerate([
        ("1.44 → 0.96", "風險的絕對值可以修正：預測 ÷ 實際（1 代表準確）"),
        ("14 種做法", "都沒有讓排序能力再進步，C-index 仍約 0.63"),
        ("81.1% vs 79.4%", ["只移植高風險者 vs 全部切除的平均 5 年存活", "差距還不顯著"])]):
        if k:
            rule(s, 7.9, y - 0.27, 4.93, (T.BACKGROUND_1, -0.45), 0.5)
        text(s, 7.9, y, 4.93, 1.5, [{"runs": [num(n, 40, C["amber"])], "after": 2},
                                    *[(c, {"size": 15, "color": C["soft"]}) for c in (cap if isinstance(cap, list) else [cap])]],
             name=f"重點數字 {k + 1}")
        y += 1.85
    s.notes_slide.notes_text_frame.text = (
        "這份是課程簡報的補充。報告完之後，我們回頭問了兩個問題。第一，目前的結果還能不能更好？第二，李醫師在課程簡報裡提出的幾個構想，"
        "當時只是示意圖，用我們的資料算出來是什麼樣子？右邊三個數字是最主要的結果：風險的絕對值可以修正；排序能力試了 14 種做法都沒有再進步；"
        "依風險分配器官，平均存活略高，但差距還不顯著。後面依照課程簡報的順序，先影像、後臨床，一頁一頁說明。")

    # ============================================================ Overview
    D.section("Overview")
    need("seg_tta", "| 代表切片 | 1.0×（目前的做法） | 94.7% | 94.1% | 92.9% | 90.0% |", "| 代表切片 | 折衷做法 | 97.1% | 95.3% | 94.1% | 90.0% |")
    need("mvi_more", "| A 臨床（術前） | 0.669 ± 0.021 |", "| 臨床＋影像＋紋理（自動分割） | 0.642 ± 0.020 |",
         "| 臨床＋邊緣形狀三特徵（多期別平均） | 0.668 ± 0.023 |")
    need("benefit_policy", "| 0 個百分點 | 21%（5% 至 35%） | 28% | 81.1% |",
         "| B：肝功能較差（ALBI 2 級以上） | 274 / 21 | 66% | 78% | +12（-12 至 +32） |")
    s = D.wide("第二輪回答了兩個問題", src="outputs/final_report.md 第 3.10、3.11 節",
               notes=(
                   "先講結論。第二輪做了兩件事。左邊是第一個問題：結果還能不能更好。我們在不拿新資料的前提下，把能試的都試了。"
                   "分割改用多尺度推論，偵測率從 94.7% 到 97.1%，但多抓到的幾張大多只碰到腫瘤邊緣，所以幫助有限。"
                   "MVI 換了幾種影像特徵的算法，還是沒有超過只用臨床資料。P2 試了 14 種做法，C-index 都在 0.62 到 0.65 之間，可以說到了現有資料的上限。"
                   "唯一明確改善的是風險的絕對值：原本高估 44%，重新校準後差距在 4% 以內。"
                   "右邊是第二個問題：李醫師簡報裡的五個構想，當時是示意圖，這次都用資料算了一遍。方向大致相符，但移植組只有 45 人，沒有一個達到統計顯著。"
                   "後面依照課程簡報的順序，先影像、後臨床，逐頁說明。"))
    sub = lambda a, b: [(a, {"bold": True}), (b, {"size": 12, "color": C["muted"]})]  # noqa: E731
    v = lambda t: (t, {"bold": True})  # noqa: E731
    blocks = [
        (MX, "1", "結果還能更好嗎？", "排序能力已到上限；風險的絕對值可以修正。",
         [["測試", "結果", "判定"],
          [sub("分割", "改用多尺度推論"), ["偵測率 94.7% → 97.1%", "多抓到的大多只碰到邊緣"], v("幫助有限")],
          [sub("MVI 預測", "換影像特徵的算法"), ["自動分割 AUC 0.64–0.67", "只用臨床 0.67"], v("沒有進步")],
          [sub("P2 排序能力", "14 種新做法"), ["C-index 0.62–0.65", "原本 0.63"], v("到上限")],
          [sub("P2 風險絕對值", "用新病人重新校準"), ["預測 ÷ 實際", "1.44 → 0.96"], v("改善")]],
         {(1, 2): C["muted"], (2, 2): C["muted"], (3, 2): C["muted"], (4, 2): C["green"]}),
        (MX + 6.3, "2", "李醫師簡報的構想，資料支持嗎？", "方向大致相符；移植組只有 45 人，都還不顯著。",
         [["構想", "資料顯示", "判定"],
          [sub("效益曲線", "第 14 頁"), ["NTR 10% 時 −4、30% 時 +8", "（5 年存活，百分點）"], v("方向相符")],
          [sub("兩軸分區", "第 13 頁"), ["好處集中在肝功能較差的人", "（+12 個百分點）"], v("部分相符")],
          [sub("Policy value", "第 17 頁"), ["只移植高風險者 81.1%", "全部切除 79.4%、全部移植 79.0%"], v("方向相符")],
          [sub("效用函數", "第 16 頁"), ["打平點在 NTR 21%", "（95% CI 5–35%）"], v("區間很寬")],
          [sub("MVI 中介標籤", "第 18 頁"), ["真正的 MVI：C 0.62 → 0.76", "預測的 MVI：沒有進步"], v("還做不到")]],
         {(1, 2): C["green"], (3, 2): C["green"], (4, 2): C["muted"], (5, 2): C["muted"]})]
    for x, n, q, a, rows, cols in blocks:
        text(s, x, 1.68, 0.7, 1.0, [[num(n, 50, C["red"])]], name=f"問題 {n}")
        text(s, x + 0.72, 1.8, 5.3, 0.95, [{"runs": [(q, {"size": 21, "bold": True})], "after": 3},
                                           (a, {"size": 15, "color": C["muted"]})], name=f"問題 {n} 與答案")
        table(s, x, 2.9, [1.6, 3.3, 1.13], rows, row_hs=[0.42] + [0.64] * (len(rows) - 1), size=14, aligns=["l", "l", "c"],
              colors=cols, name=f"問題 {n} 的結果")
    text(s, MX, 6.05, 6.03, 0.5, [[("要再明顯進步　", {"bold": True, "color": C["red"]}), "需要新的資料：完整 CT、更多移植病人。"]],
         size=15, anchor=MSO_ANCHOR.MIDDLE, name="左欄小結")

    # ============================================================ Results：影像
    D.section("Results")
    need("seg_tta", "| 1.0×（目前的做法） | 0.90 | 0.80 | 94.7% | 89.7% | 0.08 |",
         "| 1.0×，找不到東西時才改用多尺度（事後加上） | 0.90 | 0.81 | 97.1% | 91.8% | 0.12 |",
         "| 1.0×（目前的做法） | 0.82 | 0.68 | 88.6% | 86.1% | 0.15 |",
         "| 1.0×，找不到東西時才改用多尺度（事後加上） | 0.82 | 0.68 | 90.3% | 87.7% | 0.18 |",
         "| 全部影像 | 1.0×（目前的做法） | 88.6% | 86.8% | 83.6% | 75.5% |", "| 全部影像 | 折衷做法 | 90.3% | 87.3% | 84.2% | 75.7% |",
         "其中代表切片 4 張（82-1、18-1、152-2、216-4），Dice 是 0.40、0.36、0.10、0.01")
    A = seg_assets()
    if [(a["stem"], f"{a['dice']:.2f}") for a in A] != [("82-1", "0.40"), ("18-1", "0.36"), ("152-2", "0.10"), ("216-4", "0.01")]:
        raise SystemExit(f"多尺度推論多抓到的代表切片與 seg_tta.md 不符：{[(a['stem'], round(a['dice'], 2)) for a in A]}")
    s = D.side("不重新訓練，\v只改推論方式，\v幫助有限", [
        *stat("94.7 → 97.1%", "有任何重疊就算抓到（代表切片 170 張）", 31),
        *stat("90.0 → 90.0%", "要求 Dice ≥ 0.5 時，沒有變", 31),
        ("做法：平常照舊；整張找不到腫瘤時，才把影像放大 1.5 倍、2 倍再預測。這條規則是看過結果才想到的。", {"size": 14})],
        stage=S1, src="outputs/seg_tta.md，analysis/16_seg_tta.py",
        notes=(
            "回到影像。課程簡報提過，小腫瘤有兩成抓不到。在不重新訓練的前提下，我們試了一個推論技巧："
            "平常照原本的方式預測，只有整張影像完全找不到東西的時候，才把影像放大 1.5 倍和 2 倍再預測一次。"
            "照原本的定義，只要預測和腫瘤有任何重疊就算抓到，代表切片的偵測率從 94.7% 升到 97.1%，多了 4 張。"
            "但是看實際的影像：上面這四張就是多出來的 4 張，綠線是現有標註，橘線是模型圈的。"
            "前兩張重疊得還可以，Dice 0.40 和 0.36；後兩張只碰到邊緣，Dice 0.10 和 0.01。"
            "所以如果把標準提高到 Dice 至少 0.5，偵測率完全沒有變，都是 90%。偽陽性也稍微變多。"
            "結論是：這個做法只是讓模型不再交白卷，沒有把腫瘤圈得更準。要真正改善小腫瘤，還是要重新訓練，或是拿到解析度更好的原始影像。"
            "另外，這條規則是看過結果才想到的，數字會偏樂觀。"))
    text(s, SX, 0.5, SW, 0.35, "原本整張沒有預測、改用多尺度後碰到腫瘤的 4 張代表切片", size=15, bold=True, name="影像標題")
    iw = (SW - 3 * 0.13) / 4
    for k, a in enumerate(A):
        x = SX + k * (iw + 0.13)
        picture(s, a["path"], x, 0.95, w=iw, h=iw, name=f"CT {a['stem']}",
                descr=f"切片 {a['stem']}：綠線為現有標註，橘線為多尺度推論的預測，Dice {a['dice']:.2f}")
        text(s, x, 0.95 + iw + 0.06, iw, 0.3, [[(f"{a['stem']}　", {"color": C["muted"]}),
                                               (f"Dice {a['dice']:.2f}", {"bold": True, "color": C["red"] if a["dice"] < 0.3 else C["tx"]})]],
             size=13.5, name=f"Dice {a['stem']}")
    text(s, SX, 0.95 + iw + 0.4, SW, 0.3, "綠：現有標註　橘：多尺度推論圈出的範圍　Dice：兩者重疊的程度（1 是完全重疊）", size=12.5,
         color=C["muted"], name="影像說明")
    table(s, SX, 3.78, [3.3, 2.34, 2.34], [
        ["改用這條規則之前 → 之後", "代表切片（170 張）", "全部影像（568 張）"],
        ["有任何重疊（原本的偵測定義）", "94.7% → 97.1%", "88.6% → 90.3%"],
        ["Dice ≥ 0.1", "94.1% → 95.3%", "86.8% → 87.3%"],
        ["Dice ≥ 0.5", "90.0% → 90.0%", "75.5% → 75.7%"],
        ["Dice 中位數", "0.90 → 0.90", "0.82 → 0.82"],
        ["偽陽性區塊（每張）", "0.08 → 0.12", "0.15 → 0.18"]],
        row_hs=[0.44] + [0.46] * 5, size=14.5, head_size=13.5, hi_rows=(3,), name="推論方式比較")

    need("mvi_more", "| C 臨床＋影像（代表切片，自動分割） | 0.644 ± 0.022 |", "| C′ 臨床＋影像（代表切片，現有標註） | 0.712 ± 0.022 |",
         "| 臨床＋影像（多期別平均，自動分割） | 0.665 ± 0.026 |", "| 臨床＋影像（代表切片，多尺度分割） | 0.655 ± 0.021 |",
         "| 臨床＋影像＋紋理（現有標註） | 0.698 ± 0.025 |", "| 臨床＋邊緣形狀三特徵（自動分割） | 0.661 ± 0.021 |",
         "| 臨床＋邊緣形狀三特徵（現有標註） | 0.732 ± 0.016 | +0.058（+0.009 至 +0.110） |",
         "| 圓度 | 0.72 | 0.63 | 0.57 | -0.38 |", "| 凸度 | 0.75 | 0.67 | 0.65 | -0.35 |", "| 邊緣不規則度 | 0.69 | 0.58 | 0.54 | +0.39 |",
         "| 代表切片，自動分割 | 0.13 | 0.34 | 0.00 | 0.16 |")
    s = D.side("MVI 的瓶頸\v在邊界形狀，\v不在特徵算法", [
        *stat("0.73", "臨床＋邊緣形狀（用現有標註量）的 AUC；只用臨床是 0.67", 44),
        *stat("0.16", "同樣的邊緣形狀，自動分割和現有標註量出來的相關", 44),
        ("Dice 高，不代表邊界的形狀對。", {"size": 14})],
        stage=S1, src="outputs/mvi_more.md，analysis/17_mvi_more.py",
        notes=(
            "MVI 這邊，課程簡報的結論是：加上自動分割量出來的影像特徵，沒有比只用臨床資料好。這一輪我們換了幾種算法："
            "把同一位病人的多個期別平均、改用多尺度分割、加上紋理特徵、只取邊緣形狀。"
            "圖上酒紅色的五條都用自動分割，全部在 0.64 到 0.67 之間，沒有一個超過灰色的臨床模型 0.669。"
            "綠色的三條是用現有標註來量同樣的特徵，全部都比較高。其中只取三個邊緣形狀特徵的最好，0.732，"
            "比臨床模型多 0.06，這是九個比較裡唯一信賴區間不含 0 的。"
            "下面的表說明原因：圓度、凸度、邊緣不規則度這三個特徵，用現有標註量的時候，單獨就有 0.69 到 0.75 的區辨力；"
            "用自動分割量，就掉到 0.58 到 0.67。而且兩種量法算出來的數值幾乎不相關，平均只有 0.16。"
            "也就是說，自動分割的 Dice 雖然有 0.90，邊界的形狀卻不對。所以瓶頸不在特徵怎麼算，而在邊界準不準。"
            "要提醒的是，現有標註的邊界也沒有經過醫師確認，而且這是多個比較中的一個，需要新的資料確認。"))
    text(s, SX, 0.5, SW, 0.35, "預測 MVI 的 AUC（167 位病人；從 0.5 亂猜開始）", size=15, bold=True, name="圖表標題")
    mv = [("只用臨床（術前）", 0.669, GREY), ("自動分割：原本的影像特徵", 0.644, C["wine"]), ("自動分割：加上紋理", 0.642, C["wine"]),
          ("自動分割：多期別平均", 0.665, C["wine"]), ("自動分割：多尺度分割", 0.655, C["wine"]), ("自動分割：只取邊緣形狀", 0.661, C["wine"]),
          ("現有標註：原本的影像特徵", 0.712, C["green"]), ("現有標註：加上紋理", 0.698, C["green"]), ("現有標註：只取邊緣形狀", 0.732, C["green"])][::-1]
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, SX - 0.1, 0.85, SW + 0.1, 3.8, [m[0] for m in mv], [("AUC", [m[1] for m in mv], C["wine"])],
          fmt="0.000", vmin=0.5, vmax=0.8, gap=45, size=12.5, label_size=12.5, name="MVI 各種影像特徵的 AUC", value_axis=False, grid=False,
          point_colors=[m[2] for m in mv])
    table(s, SX, 4.8, [3.38, 1.53, 1.53, 1.54], [
        ["邊緣形狀與 MVI 的關係（單變項 AUC）", "圓度", "凸度", "邊緣不規則度"],
        ["用現有標註量", "0.72", "0.75", "0.69"], ["用自動分割量", "0.63", "0.67", "0.58"], ["兩種量法的相關", "0.13", "0.34", "0.00"]],
        row_hs=[0.42] * 4, size=14.5, head_size=13.5, colors={(3, 1): C["red"], (3, 2): C["red"], (3, 3): C["red"]}, name="邊緣形狀特徵")

    # ============================================================ Results：臨床
    need("p2_more", "| MT（目前，14 個變項） | 0.631 ± 0.028 | — | — | 0.626 |",
         "| M0＋ALBI（4 個變項） | 0.643 ± 0.028 | +0.012 | 12/15 | 0.642 |",
         "| 只用文獻三變項（TBS、AFP > 400、ALBI 分級） | 0.622 ± 0.033 | -0.008 | 5/15 | 0.679 |",
         "| MT＋檢驗值各來源內標準化 | 0.620 ± 0.031 | -0.010 | 2/15 | 0.623 |", "| MT＋缺值指標 | 0.646 ± 0.030 | +0.015 | 13/15 | 0.621 |",
         "| MT＋手術年份 | 0.645 ± 0.022 | +0.015 | 12/15 | 0.610 |", "| MT＋訓練時加入超出 Milan 的病人 | 0.635 ± 0.034 | +0.005 | 8/15 | 0.638 |",
         "| DeepSurv（MT 的 14 個變項） | 0.634 ± 0.032 | +0.003 | 8/15 | 0.636 |",
         "| 直接對 5 年 CIF 建模（Fine–Gray 類，MT 變項） | 0.622 ± 0.025 | -0.008 | 5/15 | 0.579 |")
    s = D.side("再試 14 種做法，\v排序能力\v沒有穩定進步", [
        *stat("14 種", "新做法，沒有一種在兩種驗證都勝出", 44),
        *stat("4 個變項", "大小、顆數、AFP、ALBI，\n就和 14 個變項一樣好", 36),
        ("折與折之間的差異約 0.03，圖上的差距大多在這個範圍內。", {"size": 14})],
        stage=S2, src="outputs/p2_more.md，analysis/22_p2_more.py",
        notes=(
            "接著是最核心的 P2 模型。課程簡報的結論是 C-index 0.63，換隨機森林、梯度提升也只多 0.01。"
            "這一輪我們從資料的角度再試了 14 種做法，圖上列出其中 8 種，第一列是原本的模型。"
            "包括：把兩個年代的檢驗值各自標準化、加入缺值指標和手術年份、只用文獻的三個變項、訓練時把超出 Milan 的病人也加進來、"
            "用神經網路 DeepSurv、以及直接對累積發生率建模。"
            "深色是交叉驗證，淺色是用較早年代訓練、較新年代測試。沒有一種做法兩邊都明確勝出。"
            "例如只用文獻三個變項，在新年代最好，0.68，但交叉驗證反而比較低；加入手術年份，交叉驗證變好，新年代卻變差。"
            "交叉驗證每一折之間的差異大約 0.03，所以這些差距幾乎都在誤差範圍內。"
            "比較有用的發現是第二列：只用腫瘤大小、顆數、AFP 和 ALBI 四個變項，兩種驗證都是 0.64，不輸給 14 個變項，模型可以簡化。"))
    text(s, SX, 0.5, SW, 0.35, "預測 NTR 的 C-index（從 0.5 亂猜開始）", size=15, bold=True, name="圖表標題")
    pv = [("MT（原本，14 個變項）", 0.631, 0.626), ("M0＋ALBI（4 個變項）", 0.643, 0.642), ("只用文獻三變項", 0.622, 0.679),
          ("檢驗值各年代內標準化", 0.620, 0.623), ("加入缺值指標", 0.646, 0.621), ("加入手術年份", 0.645, 0.610),
          ("訓練時加入超出 Milan 的病人", 0.635, 0.638), ("DeepSurv（神經網路）", 0.634, 0.636), ("直接對累積發生率建模", 0.622, 0.579)][::-1]
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, SX - 0.1, 0.85, SW + 0.1, 5.9, [r[0] for r in pv],
          [("時間外驗證（2013–2018 年）", [r[2] for r in pv], GREY), ("交叉驗證", [r[1] for r in pv], C["wine"])],
          fmt="0.000", vmin=0.5, vmax=0.7, gap=45, overlap=-6, size=13, label_size=12.5, name="P2 各種做法的 C-index", value_axis=False,
          grid=False)

    need("p2_more", "| 全部切除病人 | 0.706 ± 0.024 |", "| 其中 Milan 內 | 0.640 ± 0.030 |", "| 其中超出 Milan | 0.632 ± 0.044 |", "共 2298 人",
         "| X（2000–2012） | 948 | 582 | 119（20%） | 36% |", "| Y（2013–2018） | 650 | 360 | 0（0%） | 24% |",
         "| M0（3 個變項） | 0.569 ± 0.056 | 0.654 ± 0.091 |", "| M0＋ALBI | 0.616 ± 0.049 | 0.661 ± 0.080 |",
         "| MT（14 個變項） | 0.593 ± 0.059 | 0.637 ± 0.062 |", "摘要都沒有限定 Milan 內")
    s = D.wide("為什麼提不上去：族群窄，兩個年代的紀錄也不同", stage=S2,
               src="outputs/p2_more.md，analysis/22_p2_more.py；Lima 2023、Altaf 2024（書目見課程簡報）",
               notes=(
                   "為什麼 C-index 提不上去？我們找到兩個和資料有關的原因。第一，族群太窄。同樣的 14 個變項，如果把超出 Milan 的病人也算進來，"
                   "全部 2,298 位切除病人的 C-index 是 0.71；只看 Milan 內就掉到 0.64。腫瘤大小的範圍越寬，越容易分出高低。"
                   "課程簡報裡拿來比較的兩篇文獻，Lima 的 0.68 和 Altaf 的 0.72，摘要都沒有限定 Milan 內，所以不能直接跟我們的 0.63 比。"
                   "第二，兩個年代的紀錄方式不同。2000 到 2012 年的復發病人裡，有 20% 不知道復發時有沒有超出 Milan，這些人在主分析被排除，"
                   "留下來的人當中 NTR 的比例就偏高，36% 對 24%。這可能是模型高估新年代風險的原因之一。"
                   "第三張表是各年代自己做交叉驗證：同樣的模型，在較早年代只有 0.57 到 0.62，在新年代有 0.64 到 0.66。"
                   "所以上限有一部分來自資料本身，不是模型。"))
    pw, xs = 3.81, [MX, MX + 4.26, MX + 8.52]
    heads = ["同樣的變項，換一群病人", "復發型態的紀錄不同", "較早年代本身就難預測"]
    caps = [["同樣 14 個變項，放寬到全部 2,298 位切除病人就有 0.71。",
             "Lima 2023（0.68）、Altaf 2024（0.72）的摘要沒有限定 Milan 內，不能直接和我們的 0.63 比。"],
            ["較早年代有 20% 的復發不知道有沒有超出 Milan，被主分析排除。",
             "留下來的人 NTR 比例偏高，模型因此高估新年代的風險。"],
            ["同樣的模型，在較早年代的資料裡只有 0.57–0.62，新年代有 0.64–0.66。",
             "上限有一部分來自資料本身。"]]
    for k, x in enumerate(xs):
        text(s, x, 1.72, 0.5, 0.62, [[num(str(k + 1), 30, C["red"])]], anchor=MSO_ANCHOR.MIDDLE, name=f"原因 {k + 1}")
        text(s, x + 0.5, 1.72, pw - 0.5, 0.62, heads[k], size=17, bold=True, anchor=MSO_ANCHOR.MIDDLE, name=heads[k])
        text(s, x, 5.05, pw, 1.7, [{"runs": [t], "after": 6, "line": 1.1} for t in caps[k]], size=14, name=f"原因 {k + 1} 說明")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, xs[0] - 0.1, 2.4, pw + 0.2, 2.55, ["全部切除病人", "其中 Milan 內", "其中超出 Milan"],
          [("C-index", [0.706, 0.640, 0.632], C["wine"])], fmt="0.000", vmin=0.5, vmax=0.76, gap=70, size=12.5, label_size=14,
          name="不同族群的 C-index", value_axis=False, grid=False, point_colors=[GREY, C["wine"], GREY])
    table(s, xs[1], 2.55, [1.22, 0.62, 1.0, 0.97], [
        ["手術年代", "復發", "型態不明", "NTR 比例"], ["2000–2012", "582", ["119 人", "（20%）"], "36%"], ["2013–2018", "360", "0 人", "24%"]],
        row_hs=[0.46, 0.64, 0.5], size=14, head_size=12.5, colors={(1, 2): C["red"]}, name="復發型態紀錄")
    text(s, xs[1], 4.25, pw, 0.5, ["NTR 比例：已知型態的復發中，", "超出 Milan 標準的佔多少"], size=12, color=C["muted"], name="NTR 比例說明")
    table(s, xs[2], 2.55, [1.61, 1.1, 1.1], [
        ["年代內交叉驗證", "2000–2012", "2013–2018"], ["M0（3 個變項）", "0.569", "0.654"], ["M0＋ALBI", "0.616", "0.661"],
        ["MT（14 個變項）", "0.593", "0.637"]], row_hs=[0.46, 0.5, 0.5, 0.5], size=14, head_size=12.5, pad=0.05, name="各年代內的 C-index")

    need("p2_more", "| 低 | 6.8% | 13.6% | 9.0% | 10.0% |", "| 中 | 12.2% | 17.2% | 11.4% | 11.7% |", "| 高 | 18.0% | 22.2% | 15.0% | 14.1% |",
         "| MT（14 個變項） | 加入 2013–2015 年重新訓練 | 0.653 | 15.6% | 1.27（0.95–1.79） | 16% |",
         "2016–2018 年實際的 5 年 NTR：12.3%", "335 位病人", "315 位病人", "實際的 5 年 NTR 是 18.3%；其餘病人是 10.4%")
    s = D.side("風險的絕對值\v可以修正", [
        *stat("1.44 → 0.96", "預測 ÷ 實際（1 代表準確），\n在沒參與校準的 315 位病人上驗證", 36),
        "做法：模型不變，只用 2013–2015 年的 335 位病人，把整體風險調低。",
        "校準後幾乎沒有人超過 20%，門檻 θ 要改用相對位置，例如風險最高的四分之一。"],
        stage=S2, src="outputs/p2_more.md「絕對風險（校準）能不能修正」，analysis/22_p2_more.py",
        notes=(
            "排序能力提不上去，但風險的絕對值是另一回事。課程簡報提過，模型會高估新年代的病人。這一輪我們測試能不能修正。"
            "做法是：模型本身不動，仍然用 2000 到 2012 年訓練；拿 2013 到 2015 年的 335 位病人，把整體風險往下調；"
            "最後在完全沒參與的 2016 到 2018 年、315 位病人上驗證。"
            "圖上深色是實際發生的 NTR，灰色是校準前的預測，紅色是校準後。校準前每一層都高估；校準後，三層都比較接近實際。"
            "整體來說，預測除以實際從 1.44 變成 0.96，也就是從高估 44% 變成只差 4%。這個修正不改變病人的排序，所以 C-index 一樣是 0.635。"
            "另一個做法是把新的病人加進去重新訓練，C-index 稍微上升到 0.653，但高估只減輕到 1.27。"
            "有一個要注意的後果：校準之後，幾乎沒有人的預測風險超過 20%。所以決策規則的門檻不能再用固定的 20%，"
            "應該改用相對位置，例如風險最高的四分之一。原本被判為高風險的那 24% 的人，實際五年 NTR 是 18%，其他人是 10%，排序還是有意義的。"))
    text(s, SX, 0.5, SW, 0.35, "2016–2018 年的病人依預測風險分三層：5 年 NTR", size=15, bold=True, name="圖表標題")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, SX - 0.1, 0.85, SW + 0.1, 3.35, ["低風險層", "中風險層", "高風險層"],
          [("實際發生", [0.068, 0.122, 0.180], C["wine"]), ("校準前的預測", [0.136, 0.172, 0.222], GREY),
           ("校準後的預測", [0.090, 0.114, 0.150], C["red"])],
          fmt="0.0%", vmin=0, vmax=0.26, gap=70, size=13, label_size=13.5, name="校準前後的預測與實際", value_axis=False, grid=False)
    table(s, SX, 4.4, [3.0, 1.35, 2.38, 1.25], [
        ["更新方式（實際 5 年 NTR 12.3%）", "平均預測", "預測 ÷ 實際（95% CI）", "C-index"],
        ["不更新", "17.7%", "1.44（1.08–2.03）", "0.635"],
        ["重新校準：只調整體高低", "11.8%", "0.96（0.72–1.35）", "0.635"],
        ["加入 2013–2015 年重新訓練", "15.6%", "1.27（0.95–1.79）", "0.653"]],
        row_hs=[0.46] + [0.52] * 3, size=14.5, head_size=13, hi_rows=(2,), name="校準方式比較")

    need("mvi_more", "n = 163，NTR 40", "n = 92，NTR 17", "只用臨床 NTR 風險：C-index 0.672", "只用臨床 NTR 風險：C-index 0.621",
         "| 病理 MVI（術後才知道，代表上限） | 2.43（1.26–4.71） | 0.008 | 0.727 | +0.055（+0.001 至 +0.137） |",
         "| 預測 MVI：臨床＋影像，現有標註（每 10 個百分點） | 1.10（0.95–1.28） | 0.198 | 0.670 |",
         "| 預測 MVI：臨床＋影像，自動分割（每 10 個百分點） | 1.05（0.89–1.25） | 0.565 | 0.671 |",
         "| 預測 MVI：只用臨床（每 10 個百分點） | 1.05（0.86–1.28） | 0.651 | 0.671 |",
         "| 病理 MVI（術後才知道，代表上限） | 3.18（1.20–8.44） | 0.020 | 0.755 | +0.134（+0.007 至 +0.260） |",
         "| 預測 MVI：臨床＋影像，現有標註（每 10 個百分點） | 0.98（0.75–1.27） | 0.853 | 0.597 |",
         "| 預測 MVI：臨床＋影像，自動分割（每 10 個百分點） | 0.90（0.67–1.20） | 0.463 | 0.617 |",
         "| 預測 MVI：只用臨床（每 10 個百分點） | 0.90（0.64–1.25） | 0.523 | 0.616 |")
    s = D.wide("真正的 MVI 能讓 NTR 預測進步，預測出來的 MVI 還不行", stage=S2,
               src="outputs/mvi_more.md「MVI 當中介標籤」，analysis/17_mvi_more.py；Altaf 2024（書目見課程簡報）",
               notes=(
                   "這一頁把影像和臨床兩個階段接起來。李醫師的簡報第 18 頁提到，MVI 可以當中介標籤：先從 CT 預測 MVI，再把預測值餵給復發模型。"
                   "我們檢驗這條路值不值得走。影像組有 163 位病人，都是 2013 到 2014 年開刀，P2 模型訓練時沒有看過他們。"
                   "只用臨床 NTR 風險，C-index 是 0.67；如果再加上病理報告的 MVI，升到 0.73。"
                   "只看術前符合 Milan 的 92 位，從 0.62 升到 0.76，MVI 陽性的人 NTR 風險是 3.2 倍。"
                   "病理 MVI 要手術後才知道，所以這代表的是上限：如果影像能完美預測 MVI，P2 可以進步這麼多。"
                   "這和前面『現有欄位已到上限』的結論是一致的：缺的是新的資訊。文獻也是同樣的方向，Altaf 2024 加入術後病理之後，測試的 AUC 從 0.72 升到 0.76。"
                   "但是，把我們目前預測出來的 MVI 加進去，不管用哪一個版本，C-index 都沒有進步。"
                   "所以這條路有根據，但 MVI 的預測要比現在的 0.64 到 0.71 準很多才有用，這需要原始 CT 和醫師確認過的邊界。"
                   "要提醒的是，Milan 內的 NTR 只有 17 例，信賴區間很寬；而且加上變項後的 C-index 是在同一批病人上估計的，會略偏樂觀。"))
    tag(s, "第 18 頁")
    text(s, MX, 1.8, 7.3, 0.35, "預測 NTR 的 C-index：臨床 NTR 風險再加上一個變項", size=15, bold=True, name="圖表標題")
    iv = [("只用臨床 NTR 風險", 0.672, 0.621), ("＋預測的 MVI（只用臨床）", 0.671, 0.616), ("＋預測的 MVI（自動分割）", 0.671, 0.617),
          ("＋預測的 MVI（現有標註）", 0.670, 0.597), ("＋病理 MVI（術後才知道）", 0.727, 0.755)][::-1]
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, MX - 0.1, 2.15, 7.4, 3.85, [r[0] for r in iv],
          [("影像組全部病人（163 人，NTR 40）", [r[1] for r in iv], GREY), ("其中術前符合 Milan（92 人，NTR 17）", [r[2] for r in iv], C["wine"])],
          fmt="0.000", vmin=0.5, vmax=0.8, gap=45, overlap=-6, size=13, label_size=13, name="MVI 當中介標籤的 C-index", value_axis=False,
          grid=False)
    text(s, MX, 6.08, 7.3, 0.6, "臨床 NTR 風險來自 2000–2012 年訓練的模型，沒看過這批 2013–2014 年的病人；加上變項後的 C-index 在同一批病人上估計，略偏樂觀。",
         size=12, color=C["muted"], name="估計方式說明")
    for y0, ttl, big, col, l1, l2 in [
        (1.8, "術前符合 Milan 的病人", "0.62 → 0.76", C["red"], "病理 MVI：HR 3.18（95% CI 1.20–8.44）", "C-index 增加 0.134（+0.007 至 +0.260）"),
        (3.22, "影像組全部病人", "0.67 → 0.73", C["wine"], "病理 MVI：HR 2.43（95% CI 1.26–4.71）", "C-index 增加 0.055（+0.001 至 +0.137）")]:
        text(s, 8.15, y0, 4.68, 1.3, [{"runs": [(ttl, {"size": 15, "bold": True})], "after": 0},
                                      {"runs": [num(big, 32, col)], "after": 1},
                                      {"runs": [(l1, {"size": 13})], "after": 1}, (l2, {"size": 13})], name=f"{ttl}：加上病理 MVI")
    text(s, 8.15, 4.72, 4.68, 2.0, bullets([
        "「先預測 MVI，再餵給復發模型」有根據：真正的 MVI 帶來額外的預測力。",
        "目前預測出來的 MVI（AUC 0.64–0.71）加進去沒有進步，要準很多才有用。",
        "文獻方向相同：Altaf 2024 加入術後病理後，測試 AUC 由 0.72 升到 0.76。"], after=5), size=14, name="中介標籤小結")

    # ------------------------------------------------------------ 切除 vs 移植：構想的資料版
    need("benefit_policy", "LR 1354 人（死亡 388）、LT 45 人（死亡 13）", "| 1 年 | 92% | 91% | -2（-12 至 +8） |", "| 3 年 | 87% | 86% | -0（-12 至 +10） |",
         "| 5 年 | 79% | 79% | -0（-15 至 +13） |", "| 8 年 | 70% | 74% | +4（-10 至 +19） |", "| 10 年 | 62% | 74% | +12（-3 至 +27） |")
    s = D.side("兩組的存活\v前 5 年幾乎一樣，\v之後才拉開", [
        *stat("79% vs 79%", "加權後的 5 年存活：切除 vs 移植", 36),
        *stat("62% vs 74%", "10 年存活：差 12 個百分點\n（95% CI −3 至 +27）", 36),
        ("估計個人化效益時，兩種治療要各用自己的基線風險。", {"size": 14})],
        stage=S2, src="outputs/benefit_policy.md 第 0 節，analysis/23_benefit_policy.py",
        notes=(
            "進入切除和移植的比較之前，有一個這一輪才注意到的現象。課程簡報報告過，加權之後兩組的五年存活都是 79%。"
            "把時間拉長來看：一年、三年、五年，兩條線幾乎重疊；八年開始分開；十年時切除 62%、移植 74%，差 12 個百分點。"
            "信賴區間是負 3 到正 27，還包含 0，而且移植組只有 45 人、13 人死亡，越後面人數越少，所以這只是一個訊號。"
            "但它符合臨床的直覺：移植把生病的肝臟一起換掉，好處要時間久了才看得出來。"
            "這個現象對方法有影響。一般的 Cox 模型假設兩組的風險永遠維持固定的比例，會把五年後才出現的差距，平均攤到前五年，"
            "結果高估移植在五年內的好處。所以後面幾頁的模型，都讓切除和移植各自有自己的基線風險。"
            "這也提醒我們，李醫師的構想圖用五年存活當縱軸，可能會低估移植的好處，十年存活也應該一起看。"))
    text(s, SX, 0.5, SW, 0.35, "加權後的整體存活（2005–2018 年手術；切除 1,354 人、移植 45 人）", size=15, bold=True, name="圖表標題")
    yrs = [1, 3, 5, 8, 10]
    lr, lt = [0.92, 0.87, 0.79, 0.70, 0.62], [0.91, 0.86, 0.79, 0.74, 0.74]
    up, dn = XL_LABEL_POSITION.ABOVE, XL_LABEL_POSITION.BELOW
    xy_chart(s, SX - 0.1, 0.85, SW + 0.1, 3.6, [("切除 LR", list(zip(yrs, lr)), C["lr"], [up, up, dn, dn, dn]),
                                                ("移植 LT", list(zip(yrs, lt)), C["lt"], [dn, dn, up, up, up])],
             "加權存活曲線上的五個時間點", "切除與移植在術後 1、3、5、8、10 年的加權存活：前 5 年重疊，10 年時 62% 對 74%", 10.7, 0.5, 1.0)
    table(s, SX, 4.6, [1.63] + [1.27] * 5, [
        ["術後", "1 年", "3 年", "5 年", "8 年", "10 年"], ["切除", "92%", "87%", "79%", "70%", "62%"], ["移植", "91%", "86%", "79%", "74%", "74%"],
        ["移植 − 切除", "−2", "0", "0", "+4", "+12"], ["95% CI", "−12 至 +8", "−12 至 +10", "−15 至 +13", "−10 至 +19", "−3 至 +27"]],
        row_hs=[0.4] * 5, size=14, head_size=13, bold_cols=(0,),
        colors={(1, 0): C["lr"], (2, 0): C["lt"], (3, 5): C["red"], **{(4, j): C["muted"] for j in range(6)}}, name="各時間點的加權存活")

    need("benefit_policy", "| 10% | 89% | 85% | -4（-23 至 +8） | -6（-24 至 +6） | +3（-16 至 +19） |",
         "| 15% | 85% | 82% | -3（-16 至 +10） | -3（-16 至 +8） | +8（-6 至 +23） |",
         "| 20% | 79% | 78% | -1（-15 至 +13） | +0（-13 至 +12） | +13（-1 至 +30） |",
         "| 25% | 71% | 74% | +3（-16 至 +22） | +6（-13 至 +23） | +21（-2 至 +42） |",
         "| 30% | 61% | 70% | +8（-21 至 +37） | +13（-16 至 +39） | +28（-6 至 +61） |",
         "依序是 -3、-18、+18 個百分點", "主分析 0.72（0.31–1.65，p = 0.43）", "+1、+7、+17 個百分點", "預測風險很少超過 35%")
    s = D.wide("效益曲線：NTR 風險越高，移植相對越有利，但還不顯著", stage=S2,
               src="圖 18，analysis/23_benefit_policy.py；outputs/benefit_policy.md 第 1 節",
               notes=(
                   "這是李醫師簡報第 14 頁那張構想圖的資料版。原圖是示意圖：惡性度低的時候，切除和移植兩條線接近；中等的時候差距最大；極高的時候兩條線都低。"
                   "我們用預測的 NTR 風險當作惡性度，算出同一位病人在兩種治療下的五年存活。"
                   "左圖藍線是切除，橘線是移植，色帶是 95% 信賴區間，底部的短線是每一位移植病人的位置。"
                   "切除的存活隨風險下降得比較快，移植比較平，兩條線在 NTR 20% 左右交叉。"
                   "右圖是兩者的差：NTR 10% 時，移植少 4 個百分點；30% 時多 8 個百分點。"
                   "方向和構想圖的前半段相符：低風險時移植沒有比較好，高風險時比較好。但所有的信賴區間都包含 0，斜率的差也不顯著，p 值 0.43。"
                   "圖上的黑點是不靠模型、直接把病人分三層算出來的差異，負 3、負 18、正 18，並不是平滑上升，所以模型的曲線只是近似。"
                   "右邊的表多了十年的結果，效益比五年大，NTR 20% 時是正 13 個百分點，因為兩組的差距五年後才拉開。"
                   "構想圖的後半段，也就是惡性度極高時效益消失，我們沒辦法檢驗，因為 Milan 內的病人預測風險很少超過 35%。"
                   "補充一點：如果改用一般的 Cox 模型，這三個風險點的五年效益會變成正 1、正 7、正 17，看起來漂亮很多，但那是高估，所以我們不採用。"))
    tag(s, "第 14 頁")
    fw = 9.0
    _, fy, _, fh = fig_in(s, "18", MX, 1.72, fw, 3.6, "效益曲線：切除與移植的 5 年存活隨預測 NTR 風險的變化，以及兩者的差與 95% 信賴區間")
    tx = MX + fw + 0.28
    text(s, tx, 1.72, W - MX - tx, 0.32, "移植 − 切除的存活差（百分點）", size=13.5, bold=True, name="表格標題")
    cell = lambda a, b: [(a, {"bold": True, "size": 15}), (b, {"size": 11, "color": C["muted"]})]  # noqa: E731
    table(s, tx, 2.08, [0.95, 1.05, 1.05], [
        ["預測 NTR", "5 年", "10 年"],
        ["10%", cell("−4", "−23 至 +8"), cell("+3", "−16 至 +19")], ["15%", cell("−3", "−16 至 +10"), cell("+8", "−6 至 +23")],
        ["20%", cell("−1", "−15 至 +13"), cell("+13", "−1 至 +30")], ["25%", cell("+3", "−16 至 +22"), cell("+21", "−2 至 +42")],
        ["30%", cell("+8", "−21 至 +37"), cell("+28", "−6 至 +61")]],
        row_hs=[0.4] + [0.57] * 5, size=14.5, head_size=13, aligns=["c", "c", "c"], name="各風險點的移植效益")
    tw3 = (WW - 2 * 0.4) / 3
    for k, (hd, body) in enumerate([
        ("方向和構想相符", ["NTR 10% 時移植少 4 個百分點，", "30% 時多 8 個；95% 信賴區間都包含 0。"]),
        ("實際的點不是平滑上升", ["三個風險層的實際差異是 −3、−18、+18", "（圖上的點），曲線只是近似。"]),
        ("構想的後半段無法檢驗", ["「惡性度極高時效益消失」這一段：", "Milan 內的預測風險很少超過 35%。"])]):
        text(s, MX + k * (tw3 + 0.4), 5.72, tw3, 1.0, [{"runs": [(hd, {"size": 16, "bold": True, "color": C["red"]})], "after": 3},
                                                       *[{"runs": [(b, {"size": 14})], "line": 1.1} for b in body]], name=hd)

    need("benefit_policy", "| A：腫瘤惡性度低、肝功能好 | 541 / 13 | 92% | 85% | -7（-31 至 +10） |",
         "| C：腫瘤惡性度高、肝功能好 | 496 / 11 | 83% | 73% | -10（-40 至 +17） |",
         "| B：肝功能較差（ALBI 2 級以上） | 274 / 21 | 66% | 78% | +12（-12 至 +32） |",
         "| 移植 × 腫瘤惡性度 | 1.04（0.57–1.91） | 0.90 |", "| 移植 × 肝功能較差（ALBI 較高） | 0.65（0.31–1.34） | 0.25 |")
    s = D.wide("兩軸分區：移植的好處集中在肝功能較差的人", stage=S2,
               src="outputs/benefit_policy.md 第 2 節，analysis/23_benefit_policy.py；Vitale 2015（書目見課程簡報）",
               notes=(
                   "李醫師簡報第 13 頁，是用兩個軸決定治療：橫軸是腫瘤惡性度，縱軸是肝功能。"
                   "A 區肝功能好、惡性度低，切除就好；B 區肝功能差，移植可以同時解決肝臟和腫瘤；"
                   "C 區肝功能好但惡性度較高，切除後容易發生不可移植復發，所以傾向移植；D 區惡性度超過上限，移植後復發機率太高。"
                   "我們把病人照這個方式分區：肝功能用 ALBI 分級，腫瘤惡性度用只含大小、顆數、AFP 的分數，以中位數分高低。"
                   "結果是：A 區，切除 92%、移植 85%，移植沒有比較好，和構想相符。B 區，切除 66%、移植 78%，移植多 12 個百分點，也和構想相符。"
                   "但是 C 區，切除 83%、移植 73%，移植反而低 10 個百分點，資料沒有支持構想。"
                   "右邊的交互作用是同樣的訊息：肝功能這個軸的 HR 是 0.65，方向是肝功能越差移植越有利；腫瘤這個軸是 1.04，幾乎沒有作用。"
                   "所以課程簡報裡『高 NTR 風險的人移植比較好』這個結果，有一部分其實是肝功能差的人移植比較好，因為 ALBI 正是 NTR 模型裡最強的因子。"
                   "這和 Vitale 2015 的結論一致：肝功能好的時候，移植沒有存活上的好處。"
                   "要注意三件事：每一區只有十幾位移植病人，信賴區間都包含 0；Milan 內只靠大小、顆數和 AFP，惡性度的範圍本來就很窄；"
                   "D 區在 Milan 內沒有病人，無法檢驗。要真正檢驗 C 區，需要更好的惡性度指標，例如 MVI。"))
    tag(s, "第 13 頁")
    gx, gy, bw, bh, gap = 1.6, 2.3, 2.6, 1.9, 0.1
    for x, w, t in [(gx, bw, "腫瘤惡性度低"), (gx + bw + gap, bw, "腫瘤惡性度較高"), (gx + 2 * (bw + gap), 1.0, "超過上限 τ")]:
        text(s, x, 1.82, w, 0.4, t, size=14, bold=True, color=C["muted"], align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, name=t)
    for y, a, b in [(gy, "肝功能好", "ALBI 1 級"), (gy + bh + gap, "肝功能較差", "ALBI 2–3 級")]:
        text(s, MX, y, 1.08, bh, [{"runs": [(a, {"size": 14, "bold": True, "color": C["muted"]})], "after": 2},
                                  (b, {"size": 12, "color": C["muted"]})], anchor=MSO_ANCHOR.MIDDLE, name=a)

    def zone(x, y, w, h, letter, idea, lr_os, lt_os, diff, n, verdict, ok, hi=False):
        vc = C["green"] if ok else C["red"]
        node(s, x, y, w, h, [
            {"runs": [num(letter, 26), (f"　構想：{idea}", {"size": 13, "color": C["muted"]})], "after": 1},
            {"runs": [(f"切除 {lr_os}", {"size": 16, "bold": True, "color": C["lr"]}), ("　", {"size": 16}),
                      (f"移植 {lt_os}", {"size": 16, "bold": True, "color": C["lt"]})], "after": 1},
            {"runs": [(f"差 {diff}", {"size": 13.5})], "after": 1},
            {"runs": [(n, {"size": 12, "color": C["muted"]}), ("　", {"size": 12}), (verdict, {"size": 13, "bold": True, "color": vc})]}],
            fill=C["tint"] if hi else None, line_color=C["wine"] if hi else C["grey"], align=PP_ALIGN.LEFT, margin=0.14, name=f"{letter} 區",
            lw=2.0 if hi else 1.25)

    zone(gx, gy, bw, bh, "A", "切除即可", "92%", "85%", "−7（−31 至 +10）", "541／13 人", "方向相符", True)
    zone(gx + bw + gap, gy, bw, bh, "C", "傾向移植", "83%", "73%", "−10（−40 至 +17）", "496／11 人", "尚未支持", False)
    zone(gx, gy + bh + gap, 2 * bw + gap, bh, "B", "移植同時解決肝功能與新腫瘤", "66%", "78%", "+12（−12 至 +32）", "274／21 人", "方向相符", True,
         hi=True)
    dz = node(s, gx + 2 * (bw + gap), gy, 1.0, 2 * bh + gap, [
        {"runs": [num("D", 26, C["muted"])], "after": 3}, {"runs": [("構想：", {"size": 12})], "after": 0},
        {"runs": [("不建議移植", {"size": 12})], "after": 8}, ("Milan 內", {"size": 12}), ("沒有這類", {"size": 12}), ("病人，", {"size": 12}),
        ("無法檢驗", {"size": 12, "bold": True})], color=C["muted"], line_color=(T.ACCENT_5, 0.4), margin=0.06, name="D 區")
    dz.line.dash_style = MSO_LINE.DASH
    text(s, MX, 6.3, 7.5, 0.45, ["5 年存活經 overlap 加權；差＝移植減切除（百分點），括號內是 95% CI；人數為切除／移植。",
                                 "腫瘤惡性度：大小、顆數、AFP 的分數，以中位數分高低。"], size=12, color=C["muted"], name="分區說明")
    rx = 8.35
    text(s, rx, 1.82, W - MX - rx, 0.4, "兩個軸各自和治療的交互作用", size=15, bold=True, anchor=MSO_ANCHOR.MIDDLE, name="交互作用標題")
    table(s, rx, 2.3, [1.85, 1.9, 0.73], [
        ["每增加 1 個標準差", "HR（95% CI）", "p"], ["移植 × 腫瘤惡性度", "1.04（0.57–1.91）", "0.90"],
        ["移植 × 肝功能較差", "0.65（0.31–1.34）", "0.25"]], row_hs=[0.44, 0.5, 0.5], size=14, head_size=13, name="交互作用")
    text(s, rx, 3.8, W - MX - rx, 0.3, "HR 小於 1：這個軸越高，移植相對越有利", size=12, color=C["muted"], name="HR 說明")
    text(s, rx, 4.3, W - MX - rx, 2.3, bullets([
        "A、B 區的方向和構想相符；\n三區的信賴區間都包含 0。",
        "C 區是構想中最該移植的一群，資料還沒支持。",
        "Milan 內只靠大小、顆數、AFP，範圍很窄；\n檢驗 C 區需要更好的惡性度指標，如 MVI。"]), size=14.5, name="分區小結")

    need("benefit_policy", "10 年（次要）：全部切除 62.1%；全部移植 74.3%，多 +12.2（-2.6 至 +26.2）；θ = 20% 的規則 69.2%，多 +7.1（-0.5 至 +14.1）",
         "全部切除 80.1%、全部移植 79.2%、依規則 85.4%", "拿到全部移植 59% 的增益")
    s = D.side("器官給高風險者，\v平均存活略高，\v但還不顯著", [
        {"runs": [(f"檢驗的構想：{LEE}第 17 頁", {"size": 12.5, "color": C["amber"]})], "after": 8},
        *stat("81.1%", "所有人的平均 5 年存活：\n只移植 NTR ≥ 20% 的人（佔 30%）", 44),
        *stat("79.4% / 79.0%", "全部切除 / 全部移植", 30),
        ("比全部切除多 1.7 個百分點\n（95% CI −5.3 至 +7.8）。", {"size": 14})],
        stage=S2, src="圖 19，analysis/23_benefit_policy.py；outputs/benefit_policy.md 第 3 節",
        notes=(
            "李醫師簡報第 17 頁提到 policy value：如果所有人都照模型的建議治療，平均結果會是多少。這是評估決策模型最直接的方式。"
            "圖的橫軸是接受移植的比例，也就是用掉多少器官；縱軸是所有人的平均五年存活。"
            "最左邊的黑點是全部切除，79.4%，臺灣目前的做法接近這裡；最右邊是全部移植，79.0%，幾乎一樣。"
            "橘線是照 NTR 風險由高到低移植：只移植風險 20% 以上的人，大約是 30% 的病人，平均存活 81.1%，比全部切除多 1.7 個百分點，也比全部移植高。"
            "虛線是隨機挑同樣人數去移植。橘線在虛線上面，代表同樣數量的器官，優先給風險高的人比較划算。"
            "但是色帶很寬，1.7 個百分點的信賴區間是負 5.3 到正 7.8，包含 0。"
            "我們也用不靠模型的方法核對過，結果是 85.4% 對 80.1%，方向相同，幅度比較大，同樣不顯著。"
            "如果看十年：全部切除 62%，依規則 69%，全部移植 74%，移植越多越好，但器官也用得越多。依規則用三成的器官，拿到全部移植大約六成的增益。"))
    _, fy, _, fh = fig_in(s, "19", SX, 0.45, SW, 5.55, "Policy value：橫軸是接受移植的比例，縱軸是所有人的平均 5 年存活；依 NTR 風險移植的曲線高於隨機分配")
    text(s, SX, fy + fh + 0.12, SW, 0.62, [[("看 10 年　", {"bold": True, "color": C["red"]}),
                                           "全部切除 62.1%、依規則 69.2%、全部移植 74.3%：\n移植越多平均存活越高，用掉的器官也越多。"]],
         size=14, line=1.1, name="10 年的結果")

    need("benefit_policy", "| 5 個百分點 | 27%（8% 至 37%） | 12% | 80.8% |", "| 10 個百分點 | 32%（15% 至 39%） | 5% | 80.2% |",
         "73% 的重抽樣中，效益隨 NTR 風險上升")
    s = D.wide("效用函數規則：打平點在 NTR 21%，但區間很寬", stage=S2,
               src="outputs/benefit_policy.md 第 4 節，analysis/23_benefit_policy.py",
               notes=(
                   "李醫師簡報第 16 頁的決策規則，用的是三個硬門檻。同一頁最下面提到進階版本：用『預期存活增益減掉器官成本』當效用函數，取代硬門檻。"
                   "有了效益曲線，這件事就可以算了。規則是：預期移植比切除多活的百分點，要超過 c，才建議移植。c 是我們願意為一個器官要求的最低增益。"
                   "圖上每一列是一個 c，紅點是對應的 NTR 門檻，橫線是 95% 信賴區間。"
                   "c 等於 0，也就是只要移植不比切除差就移植，門檻是 NTR 21%。這和我們當初憑臨床判斷設定的 20% 很接近，算是互相印證。"
                   "如果要求至少多活 5 個百分點，門檻升到 27%，只有 12% 的人會被建議移植；要求 10 個百分點，門檻 32%，只剩 5%。"
                   "但是信賴區間非常寬，c 等於 0 的門檻是 5% 到 35%。而且只有 73% 的重抽樣得到『效益隨風險上升』的曲線，其餘的根本定不出門檻，"
                   "所以實際的不確定性比圖上還大。"
                   "結論是：流程已經寫好，但目前的資料還不能把器官成本換算成確定的門檻。c 要設多少，是器官分配的價值判斷，需要移植團隊決定。"))
    tag(s, "第 16 頁")
    text(s, MX, 1.8, 7.0, 0.35, "移植至少要比切除多 c 個百分點才建議移植：c 對應的 NTR 門檻", size=15, bold=True, name="圖表標題")
    ax0, ax1, ay = 2.6, 6.9, 5.3
    X = lambda v: ax0 + (ax1 - ax0) * v / 40  # noqa: E731
    line(s, X(20), 2.55, X(20), ay, C["grey"], 1.0, dash=True, name="原先的門檻")
    text(s, X(20) - 1.4, 2.25, 2.8, 0.28, "原先設定的 θ = 20%", size=12, color=C["muted"], align=PP_ALIGN.CENTER, name="原先的門檻標籤")
    for (c_, desc, est, lo, hi), y in zip([("0", "不比切除差就移植", 21, 5, 35), ("5", "至少多 5 個百分點", 27, 8, 37),
                                           ("10", "至少多 10 個百分點", 32, 15, 39)], (3.15, 3.95, 4.75)):
        text(s, MX, y - 0.33, 2.1, 0.66, [{"runs": [(f"c = {c_}", {"size": 17, "bold": True})], "after": 0},
                                          (desc, {"size": 12, "color": C["muted"]})], anchor=MSO_ANCHOR.MIDDLE, name=f"c = {c_}")
        line(s, X(lo), y, X(hi), y, C["wine"], 2.5, name=f"c = {c_} 的 95% CI")
        for e in (lo, hi):
            line(s, X(e), y - 0.08, X(e), y + 0.08, C["wine"], 2.5, name="區間端點")
        dot(s, X(est), y, 0.21, C["red"], name=f"c = {c_} 的門檻")
        text(s, X(est) + 0.16, y - 0.47, 1.7, 0.3, [[(f"{est}%", {"size": 15, "bold": True, "color": C["red"]}),
                                                     (f"（{lo}–{hi}%）", {"size": 12, "color": C["muted"]})]], name=f"c = {c_} 的數值")
    line(s, ax0, ay, ax1, ay, C["grey"], 1.0, name="橫軸")
    for t in (0, 10, 20, 30, 40):
        line(s, X(t), ay, X(t), ay + 0.07, C["grey"], 1.0, name="刻度")
        text(s, X(t) - 0.4, ay + 0.1, 0.8, 0.25, f"{t}%", size=12, color=C["muted"], align=PP_ALIGN.CENTER, name=f"刻度 {t}%")
    text(s, ax0 - 0.6, ay + 0.42, ax1 - ax0 + 1.2, 0.5, "門檻 θ：預測「如果切除」的 5 年 NTR 機率\n（點：估計；橫線：95% CI）", size=12.5, color=C["muted"],
         align=PP_ALIGN.CENTER, name="橫軸標題")
    rx = 7.95
    text(s, rx, 1.8, W - MX - rx, 0.35, "照這條規則治療的結果", size=15, bold=True, name="表格標題")
    table(s, rx, 2.2, [1.9, 1.45, 1.53], [
        ["器官成本 c", "建議移植", "平均 5 年存活"], ["0 個百分點", "28%", "81.1%"], ["5 個百分點", "12%", "80.8%"],
        ["10 個百分點", "5%", "80.2%"], ["全部切除（對照）", "0%", "79.4%"]],
        row_hs=[0.44] + [0.5] * 4, size=14.5, head_size=13, colors={(4, j): C["muted"] for j in range(3)}, name="效用函數規則的結果")
    text(s, rx, 4.95, W - MX - rx, 1.75, bullets([
        "c = 0 的打平點是 21%，\n和原先憑臨床判斷設的 20% 接近。",
        "只有 73% 的重抽樣得到上升的效益曲線，\n其餘無法定義門檻；實際的不確定性比圖上更大。",
        "c 要設多少是價值判斷，不是統計問題。"], after=5), size=14, name="效用函數小結")

    # ============================================================ Discussion & Conclusion
    D.section("Discussion & Conclusion")
    s = D.wide("對照李醫師的簡報與影片：做了什麼，還缺什麼",
               src=f"{LEE}（2026 年 10 月）第 13–19 頁與說明影片；outputs/final_report.md",
               notes=(
                   "這一頁把李醫師的簡報和影片裡提到的內容，和我們做的事情對照一遍。左邊六項是課程簡報報告時就已經完成的。"
                   "中間六項是這一輪補上的，也就是前面幾頁的內容：效益曲線、兩軸分區、policy value、效用函數、MVI 當中介標籤，"
                   "以及方法清單裡的 DeepSurv 和 Fine–Gray 類模型。"
                   "右邊六項目前做不到，原因都是資料：移植後復發和切除後肝衰竭沒有正式的標籤；radiomics、腫瘤周邊 5 毫米和影片裡特別提到的肌肉量，"
                   "需要完整的 CT；PIVKA-II、病毒量這些欄位，切除組的資料裡沒有；外部驗證需要其他醫院的資料。"
                   "最後一項比較特別：惡性度的上限 τ，因為我們的病人都在 Milan 內，沒有惡性度極高的人，所以無法檢驗。"
                   "另外有幾個方法我們沒有做：causal forest 和雙重穩健估計，因為移植組只有 45 人，太複雜的方法只會更不穩；"
                   "ComBat 和 IBSI 特徵需要原始 CT；衛星結節當中介標籤也還沒有檢驗。"))
    cw, cg = 3.95, 0.24
    groups = [
        ("先前已完成", "課程簡報報告過的內容", C["green"], [
            ("P1 任何復發、P2 不可移植復發", "第 15 頁　C-index 0.61、0.63"),
            ("決策規則（τ、θ、λ）", "第 16 頁　τ、λ 用替代指標"),
            ("傾向分數加權後比較切除與移植", "第 17 頁　overlap 加權"),
            ("校準、decision curve、時間外驗證", "第 17、19 頁"),
            ("Cox、隨機存活森林、梯度提升", "第 17 頁　只比 Cox 多約 0.01"),
            ("CT 腫瘤分割、MVI 影像 pilot", "第 15、18、19 頁與影片")]),
        ("這一輪補上", "本份補充投影片的內容", C["red"], [
            ("效益曲線", "第 14 頁　方向相符，未達顯著"),
            ("兩軸分區", "第 13 頁　A、B 區相符，C 區未支持"),
            ("Policy value 與反事實模型", "第 17 頁　依規則 81.1%，全部切除 79.4%"),
            ("效用函數規則", "第 16 頁　打平點 NTR 21%"),
            ("MVI 當中介標籤", "第 18 頁　有根據，目前的預測不夠準"),
            ("DeepSurv、Fine–Gray 類模型", "第 17 頁　沒有比 Cox 好")]),
        ("還缺資料", "拿到資料後，同一套流程可以重跑", C["muted"], [
            ("P3 移植後復發", "第 15 頁　需要移植後的復發資料"),
            ("P4 切除後肝衰竭", "第 18 頁　需要 ISGLS 分級"),
            ("Radiomics、周邊 5 mm、肌肉量", "第 18 頁與影片　需要完整 CT"),
            ("PIVKA-II、病毒量、MELD、門脈高壓", "第 15、18 頁　切除組的資料裡沒有"),
            ("他院外部驗證", "第 19 頁　需要其他醫院的資料"),
            ("惡性度上限 τ（D 區）", "第 13 頁　Milan 內無法檢驗")])]
    for k, (ttl, sub_, col, items) in enumerate(groups):
        x = MX + k * (cw + cg)
        text(s, x, 1.68, 0.75, 0.9, [[num(str(len(items)), 44, col)]], anchor=MSO_ANCHOR.MIDDLE, name=f"{ttl} 項數")
        text(s, x + 0.72, 1.68, cw - 0.72, 0.9, [{"runs": [(ttl, {"size": 19, "bold": True, "color": col})], "after": 1},
                                                 (sub_, {"size": 12.5, "color": C["muted"]})], anchor=MSO_ANCHOR.MIDDLE, name=ttl)
        y = 2.68
        for a, b in items:
            rule(s, x, y, cw, (T.ACCENT_5, 0.5), 0.5)
            text(s, x, y + 0.05, cw, 0.56, [{"runs": [(a, {"size": 14.5, "bold": True})], "after": 0},
                                            (b, {"size": 12, "color": C["muted"]})], anchor=MSO_ANCHOR.MIDDLE, name=a)
            y += 0.61
    text(s, MX, 6.42, WW, 0.3, "沒有做：causal forest、雙重穩健估計（移植組只有 45 人）；ComBat、IBSI 特徵（需要原始 CT）；衛星結節當中介標籤。",
         size=12, color=C["muted"], anchor=MSO_ANCHOR.MIDDLE, name="沒有做的方法")

    s = D.wide("要再進步，需要的是新資料", src="outputs/final_report.md 第 3.10、3.11、6 節；data_clean/lr_clean.csv、lt_clean.csv 的欄位",
               notes=(
                   "所以要再進步，靠的不是演算法，而是新的資料。這張表列出六項，以及每一項可以解開什麼。"
                   "最重要的是第一項：更多的移植病人和移植後的復發資料。前面所有切除對移植的比較，信賴區間都包含 0，原因就是主分析只有 45 位移植病人。"
                   "李醫師提過清理後的資料會有兩百多位，拿到之後同一套程式可以直接重跑。"
                   "第二、三項是影像：完整的 CT 可以做 radiomics、腫瘤周邊和肌肉量；醫師確認過的邊界，可以讓邊緣形狀這個目前唯一看到訊號的特徵真正派上用場。"
                   "第四項是病理：如果切除病人都有 MVI，就能訓練中介標籤，也能檢驗 C 區。"
                   "第五項是李醫師簡報列出、但切除組資料裡沒有的血液和臨床變項。"
                   "第六項是切除後肝衰竭的正式分級，以及較早年代那 119 位不知道復發型態的病人。"))
    table(s, MX, 1.85, [3.55, 4.75, 4.03], [
        ["需要的資料", "可以解開什麼", "目前的狀況"],
        ["更多移植病人、移植後的復發資料", ["效益曲線、兩軸分區、policy value 的信賴區間", "P3 移植後復發"],
         ["主分析只有 45 位移植病人、13 人死亡", "移植組沒有復發資料"]],
        ["完整的 CT（DICOM）", "Radiomics、腫瘤周邊 5 mm、肌肉量、肝臟特徵", "單張 JPG 截圖，沒有 HU 值與像素間距"],
        ["醫師確認過邊界的腫瘤標註", "邊緣形狀 → MVI 預測 → NTR 預測", ["現有標註的邊界未經醫師確認", "自動分割的邊緣形狀不可靠"]],
        ["切除病人的病理（MVI、衛星結節）", ["訓練中介標籤", "檢驗「肝功能好但較惡性」的 C 區"], "只有影像組 167 人有 MVI 結果"],
        [["PIVKA-II、病毒量、MELD、", "門脈高壓、BMI"], "P2 的新資訊（現有欄位的排序能力已到上限）", "切除組的資料裡沒有這些欄位"],
        [["切除後肝衰竭（ISGLS）", "119 位復發型態不明的病人"], ["P4 的正式標籤", "釐清兩個年代的差異"], "肝衰竭目前用 90 天內死亡代替"]],
        row_hs=[0.44] + [0.72] * 6, size=14.5, aligns=["l", "l", "l"], bold_cols=(0,), hi_rows=(1,), name="需要的資料")

    s = D.prs.slides.add_slide(D.lay["close"])
    D._common(s, "更新後的結論", None, None, (
        "總結這一輪。第一，用現有的資料，排序能力已經到上限。P2 再試了 14 種做法，C-index 還是 0.63 左右，而且只用四個變項就夠；"
        "影像特徵的瓶頸在邊界的形狀，不在特徵怎麼算。"
        "第二，風險的絕對值可以修正，高估從 44% 降到 4% 以內，但門檻要改用相對位置。"
        "第三，李醫師的構想，方向大致成立：風險越高，移植相對越有利；依風險分配器官，平均存活略高。"
        "但比較細的地方有出入：移植的好處集中在肝功能較差的人，而不是肝功能好但腫瘤較惡性的那一群。"
        "所有的比較都還不顯著，因為移植組只有 45 人。"
        "接下來最重要的是拿到更大的移植組，同一套流程可以直接重跑；影像方面需要完整的 CT 和醫師確認的邊界；"
        "另外，除了五年存活，十年存活也應該一起看。謝謝大家。"))
    y = 1.95
    for k, (ttl, body) in enumerate([
        ("現有資料的排序能力已到上限", "再試 14 種做法，C-index 仍約 0.63；影像特徵卡在邊界形狀"),
        ("風險的絕對值可以修正", "預測 ÷ 實際由 1.44 降到 0.96；門檻 θ 改用相對位置"),
        ("構想的方向大致成立，但還不顯著", "風險越高移植越有利，集中在肝功能較差的人；移植組只有 45 人")]):
        text(s, MX + 0.15, y - 0.12, 0.8, 1.1, [[num(str(k + 1), 48, C["amber"])]], name=f"結論 {k + 1}")
        text(s, MX + 1.0, y, 6.9, 1.3, [{"runs": [(ttl, {"size": 21, "bold": True, "color": C["white"]})], "after": 5},
                                        (body, {"size": 15, "color": C["soft"]})], name=f"結論 {k + 1} 內容")
        y += 1.55
    text(s, 9.0, 1.98, 3.85, 0.4, [("接下來", {"size": 17, "bold": True, "color": C["amber"]})], name="接下來")
    text(s, 9.0, 2.5, 3.83, 4.0, [{"runs": [t], "after": 14, "line": 1.12, "bullet": C["amber"]} for t in (
        "用更大的移植組（210–220 人）\n重跑效益曲線與 policy value", "取得完整 CT 與醫師確認的邊界，\n重做 MVI 預測",
        "補上移植後復發、切除後肝衰竭\n的正式標籤", "除了 5 年存活，也看 10 年存活")],
        size=16, color=C["white"], name="下一步")

    for sl in D.prs.slides:
        breaks(sl._element)
    D.save(out_path)
    return out_path


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else OUT
    if "課程簡報" in target.name:
        raise SystemExit("輸出檔名不可以是課程簡報本身。")
    out = build(target)
    print(f"已輸出：{out}（{out.stat().st_size / 1e6:.1f} MB）")
