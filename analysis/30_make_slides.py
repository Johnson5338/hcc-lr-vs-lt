"""
30_make_slides.py — 期末簡報（PowerPoint，16:9）。

圖全部是分析程式輸出的 outputs/figures/01–17（17 張都用到）；沒有對應圖的數字以原生圖表或表格呈現，
數字取自 outputs/ 內的分析報告。每頁頁尾註明該頁的圖或數字來自哪個輸出檔與程式。

輸出：HCC_LR_vs_LT_期末簡報_<日期>.pptx（專案根目錄）
中間檔：outputs/slide_assets/（圖示）
"""
import datetime as dt
import sys
import uuid
from xml.sax.saxutils import escape
from pathlib import Path

from lxml import etree
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_THEME_COLOR as T
from pptx.enum.shapes import MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "outputs" / "figures"
ASSET = ROOT / "outputs" / "slide_assets"
OUT = ROOT / f"HCC_LR_vs_LT_期末簡報_{dt.date.today():%Y%m%d}.pptx"

W, H, M = 13.333, 7.5, 0.6          # 投影片寬、高、左右邊界（英吋）
CW = W - 2 * M                       # 內容寬度
Y0, YB = 1.9, 6.75                   # 內容區上緣、下緣
FOOTER = "可切除也可移植的肝癌：LR vs LT｜期末報告"

THEME = {"name": "HCC LR vs LT", "font": "Microsoft JhengHei",
         "colors": {"dk1": "1C1F26", "lt1": "FFFFFF", "dk2": "152033", "lt2": "F2F4F7",
                    "accent1": "257DE0",   # 切除 LR（與分析圖相同）
                    "accent2": "E4682A",   # 移植 LT
                    "accent3": "00997A",   # 輔助色（可移植復發、分割）
                    "accent4": "B4233C",   # 不可移植復發 NTR
                    "accent5": "66758A",   # 中性灰藍
                    "accent6": "7656C9",   # 強調（C′、特例）
                    "hlink": "257DE0", "folHlink": "7656C9"}}
C = {"tx": (T.TEXT_1, 0), "muted": (T.TEXT_1, 0.38), "ink": (T.TEXT_2, 0), "white": (T.BACKGROUND_1, 0),
     "light": (T.BACKGROUND_1, -0.22), "panel": (T.BACKGROUND_2, 0), "lr": (T.ACCENT_1, 0), "lt": (T.ACCENT_2, 0),
     "teal": (T.ACCENT_3, 0), "teal_on_dark": (T.ACCENT_3, 0.35), "ntr": (T.ACCENT_4, 0), "slate": (T.ACCENT_5, 0),
     "violet": (T.ACCENT_6, 0)}
GRID = RGBColor(0xE3, 0xE6, 0xEA)    # 圖表格線（hex 欄位）
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def I(v: float) -> int:
    return int(Inches(v))


# ---------------------------------------------------------------- 圖示與影像素材
ICONS = {"cut": 0xE8C6, "pulse": 0xE95E, "people": 0xE716, "warning": 0xE7BA, "checklist": 0xE9D5, "timer": 0xE916,
         "chart": 0xE9D2, "image": 0xE91B, "bulb": 0xEA80, "sliders": 0xE9E9, "robot": 0xE99A, "swap": 0xE8AB,
         "layers": 0xE81E, "person": 0xE77B, "info": 0xE946, "report": 0xE9F9, "clipboard": 0xEADF,
         "clock": 0xE823, "flag": 0xE7C1, "grid": 0xF0E2, "doc": 0xF000, "search": 0xE721}


def make_icons() -> dict:
    font = ImageFont.truetype("C:/Windows/Fonts/SegoeIcons.ttf", 200)
    out = {}
    for k, cp in ICONS.items():
        im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        bb = d.textbbox((0, 0), chr(cp), font=font)
        d.text(((256 - (bb[2] - bb[0])) / 2 - bb[0], (256 - (bb[3] - bb[1])) / 2 - bb[1]), chr(cp), font=font,
               fill=(255, 255, 255, 255))
        out[k] = ASSET / f"icon_{k}.png"
        im.save(out[k])
    return out


# ---------------------------------------------------------------- 主題、版面配置
def apply_theme(prs: Presentation) -> None:
    part = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(part.blob)
    ns = {"a": A_NS}
    root.set("name", THEME["name"])
    cs = root.find(".//a:clrScheme", ns)
    cs.set("name", THEME["name"])
    for tag, hexv in THEME["colors"].items():
        el = cs.find(f"a:{tag}", ns)
        for c in list(el):
            el.remove(c)
        etree.SubElement(el, f"{{{A_NS}}}srgbClr", val=hexv)
    fs = root.find(".//a:fontScheme", ns)
    fs.set("name", THEME["name"])
    for which in ("a:majorFont", "a:minorFont"):
        f = fs.find(which, ns)
        f.find("a:latin", ns).set("typeface", THEME["font"])
        f.find("a:ea", ns).set("typeface", THEME["font"])
        for sf in f.findall("a:font", ns):
            if sf.get("script") in ("Hant", "Hans"):
                sf.set("typeface", THEME["font"])
    # 預設不帶陰影：效果樣式清空，需要陰影的形狀自己加
    for es in root.findall(".//a:effectStyleLst/a:effectStyle", ns):
        for c in list(es):
            es.remove(c)
        etree.SubElement(es, f"{{{A_NS}}}effectLst")
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def ph_style(ph, size: int, bold: bool = False, color: str = "tx1", lum: int | None = None, algn: str = "l",
             anchor: str | None = None) -> None:
    """在版面配置的 placeholder 上設定文字樣式（lstStyle）。"""
    tx = ph._element.txBody
    lst = tx.find(qn("a:lstStyle"))
    for c in list(lst):
        lst.remove(c)
    lvl = etree.SubElement(lst, qn("a:lvl1pPr"), algn=algn, marL="0", indent="0")
    etree.SubElement(lvl, qn("a:buNone"))
    d = etree.SubElement(lvl, qn("a:defRPr"), sz=str(size * 100), b="1" if bold else "0")
    sc = etree.SubElement(etree.SubElement(d, qn("a:solidFill")), qn("a:schemeClr"), val=color)
    if lum:
        etree.SubElement(sc, qn("a:lumMod"), val=str(lum))
    if anchor:
        tx.find(qn("a:bodyPr")).set("anchor", anchor)


def place(shape, x, y, w, h) -> None:
    shape.left, shape.top, shape.width, shape.height = I(x), I(y), I(w), I(h)
    if shape.has_text_frame:
        bp = shape.text_frame._bodyPr
        bp.set("lIns", "0")
        bp.set("rIns", "0")


def setup_layouts(prs: Presentation) -> dict:
    prs.slide_width, prs.slide_height = I(W), I(H)
    for owner in [prs.slide_master, *prs.slide_layouts]:      # 4:3 範本 → 16:9：水平方向等比放大
        for shp in owner.shapes:
            if shp.left is not None:
                shp.left, shp.width = int(shp.left * W / 10), int(shp.width * W / 10)
    ts = prs.slide_master._element.find(qn("p:txStyles")).find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
    ts.set("algn", "l")
    ts.find(qn("a:defRPr")).set("sz", "3600")
    ts.find(qn("a:defRPr")).set("b", "1")

    lay = {"title": prs.slide_layouts[0], "section": prs.slide_layouts[2], "content": prs.slide_layouts[5]}
    names = {"title": "標題（深色）", "section": "章節（深色）", "content": "內容（標題＋頁尾）"}
    for k, L in lay.items():
        L._element.find(qn("p:cSld")).set("name", names[k])

    L = lay["content"]
    for ph in L.placeholders:
        t = ph.placeholder_format.type
        if t == PP_PLACEHOLDER.TITLE:
            place(ph, M, 0.38, CW, 0.82)
            ph.text_frame._bodyPr.set("anchor", "ctr")
        elif t == PP_PLACEHOLDER.FOOTER:
            place(ph, M, 6.98, 10.3, 0.32)
            ph_style(ph, 10, color="tx1", lum=55000)
        elif t == PP_PLACEHOLDER.SLIDE_NUMBER:
            place(ph, W - M - 1.0, 6.98, 1.0, 0.32)
            ph_style(ph, 10, color="tx1", lum=55000, algn="r")
        elif t == PP_PLACEHOLDER.DATE:
            place(ph, W - M - 3.2, 6.98, 2.0, 0.32)

    for k in ("title", "section"):
        L = lay[k]
        L.background.fill.solid()
        L.background.fill.fore_color.theme_color = T.TEXT_2
    for ph in lay["title"].placeholders:
        t = ph.placeholder_format.type
        if t in (PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.TITLE):
            place(ph, 0.8, 1.55, 7.4, 2.15)
            ph_style(ph, 40, bold=True, color="bg1", anchor="b")
        elif t == PP_PLACEHOLDER.SUBTITLE:
            place(ph, 0.8, 3.9, 7.4, 1.1)
            ph_style(ph, 18, color="bg1", lum=78000, anchor="t")
    for ph in lay["section"].placeholders:
        t = ph.placeholder_format.type
        if t == PP_PLACEHOLDER.TITLE:
            place(ph, 0.9, 2.75, 11.5, 1.1)
            ph_style(ph, 40, bold=True, color="bg1", anchor="b")
        elif t == PP_PLACEHOLDER.BODY:
            place(ph, 0.9, 3.95, 11.5, 0.9)
            ph_style(ph, 18, color="bg1", lum=78000, anchor="t")
    return lay


# ---------------------------------------------------------------- 繪圖小工具
def set_color(cf, c) -> None:
    cf.theme_color = c[0]
    if c[1]:
        cf.brightness = c[1]


def fill(shape, c) -> None:
    if c is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        set_color(shape.fill.fore_color, c)


def alpha(shape, pct: int) -> None:
    clr = shape._element.spPr.find(qn("a:solidFill"))[0]
    etree.SubElement(clr, qn("a:alpha"), val=str(pct * 1000))


def shadow(shape) -> None:
    sp = shape._element.spPr
    eff = sp.find(qn("a:effectLst"))
    if eff is None:
        eff = etree.SubElement(sp, qn("a:effectLst"))
    sh = etree.SubElement(eff, qn("a:outerShdw"), blurRad="114300", dist="25400", dir="5400000", algn="t",
                          rotWithShape="0")
    etree.SubElement(etree.SubElement(sh, qn("a:srgbClr"), val="1C1F26"), qn("a:alpha"), val="13000")


def box(slide, x, y, w, h, color, radius: float | None = 0.12, name=None, line=None, shade=False,
        shape=None):
    kind = shape or (MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE)
    s = slide.shapes.add_shape(kind, I(x), I(y), I(w), I(h))
    if radius and kind == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = min(0.5, radius / min(w, h))
    fill(s, color)
    if line:
        s.line.width = Pt(1)
        set_color(s.line.color, line)
    else:
        s.line.fill.background()
    if shade:
        shadow(s)
    if name:
        s.name = name
    return s


def card(slide, x, y, w, h, name=None, color=None):
    return box(slide, x, y, w, h, color or C["white"], radius=0.12, name=name, shade=color is None)


def add_bullet(p, color=None, mar=0.22) -> None:
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(I(mar)))
    pPr.set("indent", str(-I(mar)))
    if color:
        bc = etree.SubElement(pPr, qn("a:buClr"))
        sc = etree.SubElement(bc, qn("a:schemeClr"), val={T.ACCENT_1: "accent1", T.ACCENT_2: "accent2",
                                                          T.ACCENT_3: "accent3", T.ACCENT_4: "accent4",
                                                          T.ACCENT_5: "accent5", T.ACCENT_6: "accent6",
                                                          T.TEXT_2: "tx2", T.TEXT_1: "tx1"}[color[0]])
    etree.SubElement(pPr, qn("a:buFont"), typeface="Arial")
    etree.SubElement(pPr, qn("a:buChar"), char="•")


def fill_text(tf, paras, size=14, color=C["tx"], bold=False, align=PP_ALIGN.LEFT, line_spacing=None) -> None:
    if isinstance(paras, (str, tuple)):
        paras = [paras]
    for i, spec in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if isinstance(spec, str):
            spec = {"runs": [spec]}
        elif isinstance(spec, tuple):
            spec = {"runs": [spec]}
        elif isinstance(spec, list):
            spec = {"runs": spec}
        p.alignment = spec.get("align", align)
        ls = spec.get("line_spacing", line_spacing)
        if ls:
            p.line_spacing = ls
        if "after" in spec:
            p.space_after = Pt(spec["after"])
        if "before" in spec:
            p.space_before = Pt(spec["before"])
        if spec.get("bullet"):
            add_bullet(p, spec.get("bullet_color"))
        for item in spec["runs"]:
            text, o = (item, {}) if isinstance(item, str) else item
            r = p.add_run()
            r.text = text
            f = r.font
            f.size = Pt(o.get("size", spec.get("size", size)))
            f.bold = o.get("bold", spec.get("bold", bold))
            set_color(f.color, o.get("color", spec.get("color", color)))


def text(slide, x, y, w, h, paras, size=14, color=C["tx"], bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, name=None, line_spacing=None, margin=0.0):
    tb = slide.shapes.add_textbox(I(x), I(y), I(w), I(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = I(margin)
    tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    fill_text(tf, paras, size, color, bold, align, line_spacing)
    if name:
        tb.name = name
    return tb


def shape_text(shape, paras, size=14, color=C["white"], bold=False, align=PP_ALIGN.CENTER,
               anchor=MSO_ANCHOR.MIDDLE, margin=0.05) -> None:
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = I(margin)
    tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    fill_text(tf, paras, size, color, bold, align)


def icon(slide, key, x, y, d, color, name=None):
    c = box(slide, x, y, d, d, color, radius=None, shape=MSO_SHAPE.OVAL, name=name or f"圖示底：{key}")
    pad = d * 0.25
    pic = slide.shapes.add_picture(str(ICON[key]), I(x + pad), I(y + pad), I(d - 2 * pad), I(d - 2 * pad))
    pic.name = f"圖示：{key}"
    pic._element.nvPicPr.cNvPr.set("descr", "")
    return c


def badge(slide, x, y, d, label, color, size=16, name=None):
    c = box(slide, x, y, d, d, color, radius=None, shape=MSO_SHAPE.OVAL, name=name or f"編號：{label}")
    shape_text(c, label, size=size, bold=True, margin=0)
    return c


def pill(slide, x, y, w, h, label, color, size=13, txt=C["white"], name=None):
    s = box(slide, x, y, w, h, color, radius=h / 2, name=name or f"標籤：{label}")
    shape_text(s, label, size=size, bold=True, color=txt, margin=0.04)
    return s


def picture(slide, path, x, y, w=None, h=None, name=None, descr="", rounded=False):
    pic = slide.shapes.add_picture(str(path), I(x), I(y), I(w) if w else None, I(h) if h else None)
    pic.name = name or Path(path).stem
    pic._element.nvPicPr.cNvPr.set("descr", descr)
    if rounded:
        geom = pic._element.spPr.find(qn("a:prstGeom"))
        geom.set("prst", "roundRect")
        av = geom.find(qn("a:avLst"))
        if av is None:
            av = etree.SubElement(geom, qn("a:avLst"))
        etree.SubElement(av, qn("a:gd"), name="adj", fmla="val 6000")
    return pic


def img_size(path, w=None, h=None):
    iw, ih = Image.open(path).size
    return (w, w * ih / iw) if w else (h * iw / ih, h)


def fig_row(slide, figs, y, max_h, gap=0.35):
    """把幾張輸出圖排成一列：等高、總寬不超過內容寬度、水平置中。回傳各圖的 x、寬與共同高度。"""
    ratios = [img_size(f, h=1)[0] for f, _ in figs]
    h = min(max_h, (CW - gap * (len(figs) - 1)) / sum(ratios))
    x = M + (CW - h * sum(ratios) - gap * (len(figs) - 1)) / 2
    xs, ws = [], []
    for (f, descr), r in zip(figs, ratios):
        picture(slide, f, x, y, h=h, name=f"圖 {f.name[:2]}", descr=descr)
        xs.append(x)
        ws.append(r * h)
        x += r * h + gap
    return xs, ws, h


def caption_cards(slide, xs, ws, y, yb, items) -> None:
    for x, w, (ttl, body) in zip(xs, ws, items):
        card(slide, x, y, w, yb - y, name=f"{ttl} 說明卡")
        text(slide, x + 0.25, y, w - 0.5, yb - y, [[(ttl + "：", {"bold": True}), (body, {})]], size=12.5,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.12, name=f"{ttl} 說明")


def caption_lines(slide, xs, ws, y, items) -> None:
    for x, w, body in zip(xs, ws, items):
        text(slide, x, y, w, YB - y, body, size=12.5, color=C["muted"], line_spacing=1.1, name="圖說")


# ---------------------------------------------------------------- 圖表
def chart(slide, kind, x, y, w, h, cats, series, fmt="0%", vmin=None, vmax=None, legend=True, labels=True,
          gap=70, overlap=-12, label_size=12, axis_size=12, name=None, cross_at=None, low_labels=False,
          gridlines=True, series_fmt=None, point_colors=None, value_axis_visible=True):
    cd = CategoryChartData()
    cd.categories = cats
    for nm, vals, _ in series:
        cd.add_series(nm, vals)
    gf = slide.shapes.add_chart(kind, I(x), I(y), I(w), I(h), cd)
    gf.name = name or "圖表"
    ch = gf.chart
    ch.font.size = Pt(axis_size)
    set_color(ch.font.color, C["muted"])
    dr = ch._chartSpace.find(qn("c:txPr")).find(".//" + qn("a:defRPr"))
    etree.SubElement(dr, qn("a:latin"), typeface="+mn-lt")
    etree.SubElement(dr, qn("a:ea"), typeface="+mn-ea")
    ch.has_title = False
    ch.has_legend = legend and len(series) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(axis_size)
    va, ca = ch.value_axis, ch.category_axis
    va.has_major_gridlines = gridlines
    if gridlines:
        va.major_gridlines.format.line.color.rgb = GRID
        va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    va.major_tick_mark = XL_TICK_MARK.NONE
    va.tick_labels.number_format = fmt
    va.tick_labels.number_format_is_linked = False
    va.visible = value_axis_visible
    if vmin is not None:
        va.minimum_scale = vmin
    if vmax is not None:
        va.maximum_scale = vmax
    if cross_at is not None:
        va.crosses_at = cross_at
    ca.format.line.color.rgb = RGBColor(0xC9, 0xCE, 0xD6)
    ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.has_major_gridlines = False
    if low_labels:
        ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    pl = ch.plots[0]
    pl.gap_width = gap
    pl.overlap = overlap if len(series) > 1 else 0
    for i, (nm, vals, col) in enumerate(series):
        s = pl.series[i]
        s.format.fill.solid()
        set_color(s.format.fill.fore_color, col)
        s.format.line.fill.background()
        s.invert_if_negative = False
        if point_colors and i == 0:
            for j, pc in enumerate(point_colors):
                pt = s.points[j]
                pt.format.fill.solid()
                set_color(pt.format.fill.fore_color, pc)
        if labels:
            dl = s.data_labels
            dl.show_value = True
            dl.number_format = (series_fmt or {}).get(nm, fmt)
            dl.number_format_is_linked = False
            dl.position = XL_LABEL_POSITION.OUTSIDE_END
            dl.font.size = Pt(label_size)
            dl.font.bold = True
            set_color(dl.font.color, C["tx"])
    return ch


def table(slide, x, y, w, col_w, rows, size=12, row_h=0.36, header_color=C["ink"], bold_rows=(),
          highlight=None, name="表格", left_cols=(0,)):
    gt = slide.shapes.add_table(len(rows), len(col_w), I(x), I(y), I(w), I(row_h * len(rows)))
    gt.name = name
    tb = gt.table
    tb.horz_banding = False
    tb.first_row = True
    for j, cw in enumerate(col_w):
        tb.columns[j].width = I(cw)
    for i, row in enumerate(rows):
        tb.rows[i].height = I(row_h)
        for j, val in enumerate(row):
            cell = tb.cell(i, j)
            cell.margin_left = cell.margin_right = I(0.08)
            cell.margin_top = cell.margin_bottom = I(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            if i == 0:
                cell.fill.solid()
                set_color(cell.fill.fore_color, header_color)
            else:
                cell.fill.solid()
                set_color(cell.fill.fore_color, C["panel"] if i % 2 == 0 else C["white"])
            col = C["white"] if i == 0 else C["tx"]
            if highlight and (i, j) in highlight:
                col = highlight[(i, j)]
            fill_text(cell.text_frame, [{"runs": [(str(val), {})],
                                         "align": PP_ALIGN.LEFT if j in left_cols else PP_ALIGN.CENTER}],
                      size=size, color=col, bold=(i == 0 or i in bold_rows))
    return tb


# ---------------------------------------------------------------- 投影片框架
class Deck:
    def __init__(self):
        self.prs = Presentation()
        apply_theme(self.prs)
        self.lay = setup_layouts(self.prs)
        self.sections: list[tuple[str, int]] = []
        p = self.prs.core_properties
        p.title = "可切除也可移植的肝癌：先切除，還是直接移植？"
        p.subject = "HCC 切除 vs 移植決策：期末報告"
        p.author = "HCC LR vs LT 專題"
        p.last_modified_by = "HCC LR vs LT 專題"
        p.keywords = "HCC; liver resection; liver transplantation; competing risk; SegFormer"

    def section(self, title: str) -> None:
        self.sections.append((title, len(self.prs.slides)))

    def _footer(self, slide, dark: bool = False, src: str | None = None) -> None:
        ftxt = escape(FOOTER + (f"｜來源：{src}" if src else ""))
        rpr = ('<a:rPr lang="zh-TW" altLang="en-US"><a:solidFill><a:schemeClr val="bg1"><a:lumMod val="70000"/>'
               '</a:schemeClr></a:solidFill></a:rPr>') if dark else '<a:rPr lang="zh-TW" altLang="en-US"/>'

        L = slide.slide_layout
        nxt = max(int(e.get("id")) for e in slide.shapes._spTree.iter(qn("p:cNvPr"))) + 1
        for ph in L.placeholders:
            t = ph.placeholder_format.type
            if t == PP_PLACEHOLDER.FOOTER:
                typ, body = "ftr", f'<a:r>{rpr}<a:t>{ftxt}</a:t></a:r>'
            elif t == PP_PLACEHOLDER.SLIDE_NUMBER:
                typ = "sldNum"
                body = (f'<a:fld id="{{{str(uuid.uuid4()).upper()}}}" type="slidenum">{rpr}'
                        f'<a:t>{len(self.prs.slides)}</a:t></a:fld>')
            else:
                continue
            idx = ph.placeholder_format.idx
            nm = "頁尾" if typ == "ftr" else "投影片編號"
            sp = etree.fromstring(
                f'<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="{A_NS}">'
                f'<p:nvSpPr><p:cNvPr id="{nxt}" name="{nm}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                f'<p:nvPr><p:ph type="{typ}" sz="quarter" idx="{idx}"/></p:nvPr></p:nvSpPr><p:spPr/>'
                f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p>{body}</a:p></p:txBody></p:sp>')
            slide.shapes._spTree.append(sp)
            nxt += 1

    def content(self, title: str, sub: str | None = None, notes: str = "", dark: bool = False, src: str | None = None):
        s = self.prs.slides.add_slide(self.lay["content"])
        s.shapes.title.text = title
        if dark:
            s.background.fill.solid()
            s.background.fill.fore_color.theme_color = T.TEXT_2
            for r in s.shapes.title.text_frame.paragraphs[0].runs:
                set_color(r.font.color, C["white"])
        if sub:
            text(s, M, 1.2, CW, 0.45, sub, size=15, color=C["muted"], name="副標")
        self._footer(s, dark, src)
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def divider(self, num: str, title: str, desc: str, current: int, notes: str = ""):
        s = self.prs.slides.add_slide(self.lay["section"])
        s.shapes.title.text = title
        s.placeholders[1].text = desc
        text(s, 0.9, 1.45, 3.0, 1.3, num, size=72, bold=True, color=C["teal_on_dark"], name="章節編號",
             anchor=MSO_ANCHOR.BOTTOM)
        parts = ["問題與資料", "臨床預測結果", "影像分析", "模型上限與下一步"]
        pw, gap = 2.75, 0.2
        for i, nm in enumerate(parts):
            x = 0.9 + i * (pw + gap)
            on = i == current
            b = box(s, x, 5.75, pw, 0.5, C["teal"] if on else (T.TEXT_2, 0.15), radius=0.25,
                    name=f"章節導覽：{nm}")
            shape_text(b, f"{i + 1:02d}  {nm}", size=13, bold=on, color=C["white"] if on else C["light"])
        if notes:
            s.notes_slide.notes_text_frame.text = notes
        return s

    def save(self, path: Path) -> None:
        pres = self.prs.part._element
        ids = [e.get("id") for e in pres.find(qn("p:sldIdLst"))]
        P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
        ext_lst = pres.find(qn("p:extLst"))
        if ext_lst is None:
            ext_lst = etree.SubElement(pres, qn("p:extLst"))
        ext = etree.SubElement(ext_lst, qn("p:ext"), uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}")
        sl = etree.SubElement(ext, f"{{{P14}}}sectionLst", nsmap={"p14": P14})
        bounds = self.sections + [("", len(ids))]
        for (nm, a), (_, b) in zip(bounds[:-1], bounds[1:]):
            sec = etree.SubElement(sl, f"{{{P14}}}section", name=nm, id="{" + str(uuid.uuid4()).upper() + "}")
            lst = etree.SubElement(sec, f"{{{P14}}}sldIdLst")
            for i in ids[a:b]:
                etree.SubElement(lst, f"{{{P14}}}sldId", id=i)
        self.prs.save(path)


# ================================================================ 內容
def build() -> Path:
    D = Deck()

    # ---------------------------------------------------------- 1 標題
    D.section("開場")
    s = D.prs.slides.add_slide(D.lay["title"])
    s.shapes.title.text = "可切除也可移植的肝癌：\v先切除，還是直接移植？"
    s.placeholders[1].text = "以術前臨床資料與 CT 影像預測「切除後不可移植復發」，\v輔助 LR／LT 治療選擇"
    text(s, 0.8, 1.0, 7.0, 0.4, "期末專題報告", size=15, bold=True, color=C["teal_on_dark"], name="標題上方標籤")
    text(s, 0.8, 5.45, 7.6, 1.3, [
        {"runs": ["資料：林口長庚 HCC 切除組 2,539 人・移植組 162 人・影像 175 人"], "after": 4},
        {"runs": ["課程指導：Po-Chih Kuo｜臨床指導：Jin-Chiao Lee, MD（林口長庚 肝臟移植暨外科）"], "after": 4},
        "2026 年 12 月 11 日"], size=13, color=C["light"], name="資料與指導")
    c1 = box(s, 8.55, 1.35, 2.85, 2.85, C["lr"], radius=None, shape=MSO_SHAPE.OVAL, name="LR 圓")
    alpha(c1, 88)
    c2 = box(s, 9.85, 2.95, 2.85, 2.85, C["lt"], radius=None, shape=MSO_SHAPE.OVAL, name="LT 圓")
    alpha(c2, 88)
    text(s, 8.85, 1.95, 1.9, 1.0, [{"runs": [("肝切除", {"size": 18})]}, {"runs": [("LR", {"size": 30})]}],
         bold=True, color=C["white"], name="LR 文字")
    text(s, 10.8, 4.35, 1.7, 1.0, [{"runs": [("肝移植", {"size": 18})], "align": PP_ALIGN.RIGHT},
                                   {"runs": [("LT", {"size": 30})], "align": PP_ALIGN.RIGHT}],
         bold=True, color=C["white"], name="LT 文字")
    q = box(s, 10.62, 3.47, 0.8, 0.8, C["white"], radius=None, shape=MSO_SHAPE.OVAL, name="問號")
    shape_text(q, "?", size=30, bold=True, color=C["ink"], margin=0)
    s.notes_slide.notes_text_frame.text = (
        "這份報告處理一個肝膽外科的兩難：腫瘤同時符合可切除與 Milan 移植標準時，應該先切除，還是直接移植。"
        "我們用林口長庚的去識別化資料，建立術前就能使用的預測模型，核心是預測「如果切除，之後會不會發生超出移植標準的復發」。"
        "全篇以藍色代表肝切除（LR）、橘色代表肝移植（LT），和分析圖一致。")

    # ---------------------------------------------------------- 2 重點摘要
    s = D.content("重點摘要",
                  "Milan 內、可切除的 HCC：用術前資料估計「如果切除，5 年內發生不可移植復發」的機率",
                  src="outputs/final_report.md", notes=(
                      "先看結論。切除後 5 年有 16% 的人發生不可移植復發（NTR），而且大多在 2 年內。"
                      "P2 模型的區辨力中等（C 約 0.63），但校準很好，預測的絕對風險可以直接使用。"
                      "高 NTR 風險的病人，移植的 5 年存活比切除多 18 個百分點，不過信賴區間跨過 0，還不能下結論。"
                      "依決策規則，約 22% 的切除病人會被建議移植，約每 4 個移植可以避免 1 次 NTR。"
                      "影像分割已達團隊目標，但要再提升預測，需要的是新資料而不是更強的演算法。"))
    stats = [
        ("16", "%", C["ntr"], "切除後 5 年 NTR 累積發生率", "1,479 人；72% 發生在術後 2 年內，復發後 5 年存活僅 33%"),
        ("0.63", "", C["ink"], "P2 模型區辨力（C-index）", "交叉驗證；5 年平均預測 16.7%、觀察 16.3%，校準良好"),
        ("+18", " 百分點", C["lt"], "高風險層：移植多出的 5 年存活", "83% vs 65%；95% CI −4 至 +38，移植組僅 19 人"),
        ("22", "%", C["lt"], "被建議移植的切除病人", "θ = 20%；這群人實際 5 年 NTR 24%，建議切除者 14%"),
        ("0.90", "", C["teal"], "腫瘤分割 Dice 中位數", "SegFormer-B2，病人層級 5-fold；代表切片偵測率 95%"),
        ("≈ 0.01", "", C["slate"], "換強演算法的 C-index 增益", "RSF、梯度提升、集成都相近；瓶頸在資料的資訊量"),
    ]
    cw, chh, g = (CW - 0.6) / 3, (YB - Y0 - 0.3) / 2, 0.3
    for i, (num, unit, col, lab, det) in enumerate(stats):
        x, y = M + (i % 3) * (cw + g), Y0 + (i // 3) * (chh + g)
        card(s, x, y, cw, chh, name=f"摘要卡 {i + 1}")
        text(s, x + 0.3, y + 0.22, cw - 0.6, 0.8, [[(num, {"size": 40}), (unit, {"size": 18})]], bold=True,
             color=col, anchor=MSO_ANCHOR.BOTTOM, name=f"摘要數字 {i + 1}")
        text(s, x + 0.3, y + 1.1, cw - 0.6, 0.4, lab, size=15, bold=True, name=f"摘要標題 {i + 1}")
        text(s, x + 0.3, y + 1.5, cw - 0.6, 0.65, det, size=12, color=C["muted"], line_spacing=1.1,
             name=f"摘要說明 {i + 1}")

    # ---------------------------------------------------------- 3 章節：問題與資料
    D.section("問題與資料")
    D.divider("01", "問題與資料", "臨床問題、四個預測頭與決策規則、三份資料與分析方法", 0,
              notes="第一部分說明臨床問題，以及我們怎麼把它轉成可以用資料回答的預測問題。")

    # ---------------------------------------------------------- 4 臨床問題
    s = D.content("同一位病人，兩條路都走得通", "腫瘤可切除、肝功能可承受手術，且符合 Milan 移植標準",
                  notes=(
                      "這是真實存在的兩難，沒有隨機試驗回答誰該切、誰該換。"
                      "切除保留器官，但病肝還在，本資料 5 年累積復發 49%。"
                      "如果復發時仍在 Milan 內，還可以做補救性移植；但如果已經超出 Milan，也就是 NTR，就失去移植機會。"
                      "所以整個研究的核心，是在第一次手術前預測誰會發生 NTR。"))
    pw = (CW - 0.9) / 2
    for i, (col, ic, head, items) in enumerate([
        (C["lr"], "cut", "路徑一：肝切除（LR）",
         ["切掉腫瘤所在的肝臟區段，保留其餘肝臟", "不用捐贈器官、不需終身免疫抑制", "但病肝仍在：5 年累積復發 49%（本資料）",
          "本資料：Milan 內切除 1,479 人"]),
        (C["lt"], "swap", "路徑二：肝移植（LT）",
         ["整個病肝換掉，同時移除腫瘤與致癌環境", "復發率低，但器官稀少、需終身抗排斥藥", "本院以活體捐肝為主，等待脫落較少",
          "本資料：移植 162 人（Milan 內 76 人）"])]):
        x = M + i * (pw + 0.9)
        card(s, x, Y0, pw, 3.05, name=f"路徑卡 {i + 1}")
        icon(s, ic, x + 0.35, Y0 + 0.35, 0.75, col)
        text(s, x + 1.3, Y0 + 0.35, pw - 1.6, 0.75, head, size=21, bold=True, color=col, anchor=MSO_ANCHOR.MIDDLE,
             name=f"路徑標題 {i + 1}")
        text(s, x + 0.4, Y0 + 1.35, pw - 0.75, 1.9,
             [{"runs": [it], "bullet": True, "bullet_color": col, "after": 6} for it in items], size=15.5,
             name=f"路徑說明 {i + 1}")
    vs = box(s, W / 2 - 0.38, Y0 + 1.15, 0.76, 0.76, C["ink"], radius=None, shape=MSO_SHAPE.OVAL, name="vs")
    shape_text(vs, "vs", size=16, bold=True, margin=0)
    box(s, M, 5.3, CW, 1.45, (T.ACCENT_4, 0.88), radius=0.12, name="關鍵提示底")
    icon(s, "warning", M + 0.3, 5.65, 0.75, C["ntr"])
    text(s, M + 1.3, 5.3, CW - 1.6, 1.45, [
        [("關鍵在 NTR（不可移植復發）：", {"bold": True, "color": C["ntr"]}),
         ("切除後若復發已超出 Milan，就失去補救性移植的機會。", {})],
        [("我們要在第一次手術前，預測誰會發生 NTR。", {"bold": True})]], size=16, anchor=MSO_ANCHOR.MIDDLE,
         line_spacing=1.15, name="關鍵提示")

    # ---------------------------------------------------------- 5 四個預測頭與決策規則
    s = D.content("把治療選擇拆成四個預測與一條規則", "依課程簡報的架構：P1–P4 為時間到事件預測，最後套用決策規則",
                  notes=(
                      "簡報把問題拆成四個預測頭。P2，也就是切除後的不可移植復發，是文獻最少、也最關鍵的輸出。"
                      "P3 和 P4 在目前資料中沒有正式標籤，所以先用替代條件：P3 用 Metroticket 2.0，P4 用肝功能條件。"
                      "右邊是第 16 頁的決策規則：先看移植後復發風險是否過高，再看切除後是否容易失去移植機會或肝功能不足，其餘建議切除。"
                      "θ 等閾值是價值判斷，不完全是統計問題；我們先用 θ = 20%。"))
    heads = [
        ("P1", "任何復發", "切除後是否復發（不論能否移植）", "本研究：競爭風險模型，C 0.61", C["slate"]),
        ("P2", "不可移植復發（NTR）★ 最關鍵", "復發時已超出 Milan，失去補救移植的機會", "本研究：競爭風險模型（MT），C 0.63", C["ntr"]),
        ("P3", "移植後復發", "移植後癌症再復發的風險", "暫以 Metroticket 2.0 替代（移植組無復發資料）", C["lt"]),
        ("P4", "切除後肝衰竭", "切除後剩餘肝臟無法負荷", "暫以 Child-Pugh、ALBI、ICG 條件替代", C["lr"]),
    ]
    rh, rg = 1.0, 0.28
    for i, (tag, ttl, desc, how, col) in enumerate(heads):
        y = Y0 + i * (rh + rg)
        badge(s, M, y + 0.1, 0.8, tag, col, size=18)
        text(s, M + 1.05, y, 5.2, rh, [
            {"runs": [(ttl, {"size": 17, "bold": True, "color": col if tag == "P2" else C["tx"]})], "after": 2},
            {"runs": [(desc, {"size": 13})], "after": 1},
            {"runs": [(how, {"size": 13, "color": C["muted"]})]}], name=f"{tag} 說明")
    px, pw2 = 7.05, W - M - 7.05
    box(s, px, Y0, pw2, YB - Y0, C["panel"], radius=0.15, name="決策規則底")
    text(s, px + 0.3, Y0 + 0.2, pw2 - 0.6, 0.4, "決策規則（課程簡報第 16 頁）", size=16, bold=True, name="規則標題")
    steps = [
        ("1", "P3 > τ：移植後復發風險過高", "設定：不符合 Metroticket 2.0", "LR／其他", C["slate"], 2.65),
        ("2", "P2 > θ，或 P4 ≥ λ", "設定：5 年 NTR ≥ 20%\v或 Child-Pugh ≥ 7、ALBI 3 級、ICG > 20%", "LT", C["lt"],
         4.0),
        ("3", "其他情況", "復發時再評估補救性移植", "LR", C["lr"], 5.35)]
    for n, cond, setv, res, col, y in steps:
        hh = 1.1 if n != "3" else 0.95
        card(s, px + 0.3, y, pw2 - 0.6, hh, name=f"規則步驟 {n}")
        badge(s, px + 0.5, y + (hh - 0.45) / 2, 0.45, n, C["ink"], size=14)
        text(s, px + 1.1, y + 0.08, pw2 - 2.6, hh - 0.16,
             [{"runs": [(cond, {"bold": True, "size": 14})], "after": 3}] +
             [{"runs": [(ln_, {"size": 11, "color": C["muted"]})]} for ln_ in setv.split("\v")],
             anchor=MSO_ANCHOR.MIDDLE,
             name=f"規則條件 {n}")
        pill(s, px + pw2 - 1.45, y + (hh - 0.46) / 2, 0.95, 0.46, res, col, size=14 if len(res) < 4 else 12)
    for y in (3.75, 5.1):
        text(s, px + 0.55, y, 2.0, 0.25, "否 ↓", size=11, color=C["muted"], name="流程箭頭")
    text(s, px + 0.3, 6.38, pw2 - 0.6, 0.3, "步驟 1：P4 < λ 建議 LR，否則建議其他治療", size=11, color=C["muted"],
         name="規則註解")

    # ---------------------------------------------------------- 6 資料
    s = D.content("三份資料，只用術前變項", "林口長庚去識別化資料；P1、P2 另做時間外驗證",
                  src="outputs/eda_summary.md、cleaning_log_lt.md", notes=(
                      "切除組 2,539 人，術前符合 Milan 的 1,603 人；排除復發型態不明與存活時間無效後，P2 主分析 1,479 人。"
                      "P1 不需要知道復發是否超出 Milan，所以用 1,598 人。"
                      "移植組 162 人，Initial CT 符合 Milan 且先前沒切過的 76 人；和切除組年代重疊的 2005–2018 年剩 45 人。"
                      "影像有 175 位病人，分割用 169 人、568 張；MVI pilot 167 人。"
                      "時間外驗證把較早的資料來源當訓練、較新的當測試，模擬模型用在未來病人的情況。"))
    cols = [
        ("切除組", "people", C["lr"], [("2,539", "切除組全部"), ("1,603", "術前符合 Milan"),
                                     ("1,479", "P2 主分析（P1 為 1,598）")]),
        ("移植組", "swap", C["lt"], [("162", "移植組全部"), ("76", "Milan 內、未曾切除"), ("45", "年代重疊：2005–2018")]),
        ("影像", "image", C["teal"], [("175", "影像病人"), ("568 張", "分割切片（169 人）"), ("167", "MVI pilot（陽性 49%）")]),
    ]
    cw3, g3 = (CW - 0.7) / 3, 0.35
    for i, (ttl, ic, col, steps) in enumerate(cols):
        x = M + i * (cw3 + g3)
        icon(s, ic, x, Y0 + 0.02, 0.6, col)
        text(s, x + 0.78, Y0 + 0.02, cw3 - 0.8, 0.6, ttl, size=19, bold=True, anchor=MSO_ANCHOR.MIDDLE,
             name=f"{ttl} 標題")
        for j, (num, lab) in enumerate(steps):
            bw = cw3 - j * 0.42
            bx = x + (cw3 - bw) / 2
            by = Y0 + 0.75 + j * 0.7
            b = box(s, bx, by, bw, 0.6, col, radius=0.1, name=f"{ttl} 第 {j + 1} 層")
            if j < 2:
                alpha(b, (18, 38)[j])
            tc = C["white"] if j == 2 else C["tx"]
            shape_text(b, [[(num + "  ", {"size": 17, "bold": True}), (lab, {"size": 12.5})]], color=tc)
    text(s, M, 4.8, CW, 0.4, "時間外驗證（P1、P2）", size=15, bold=True, name="時間外驗證標題")
    xw = CW * 13 / 19
    b = box(s, M, 5.22, xw - 0.04, 0.58, C["slate"], radius=0.1, name="來源 X")
    alpha(b, 22)
    shape_text(b, [[("來源 X：2000–2012 年手術  ", {"bold": True}), ("訓練 829 人", {})]], size=14, color=C["tx"])
    b = box(s, M + xw + 0.04, 5.22, CW - xw - 0.04, 0.58, C["ink"], radius=0.1, name="來源 Y")
    shape_text(b, [[("來源 Y：2013–2018  ", {"bold": True}), ("測試 650 人", {})]], size=14)
    text(s, M, 6.0, CW, 0.75, [
        {"runs": ["另以重複 5-fold 交叉驗證（3 次）評估區辨力與校準。"], "bullet": True, "bullet_color": C["slate"], "after": 4},
        {"runs": ["所有模型只用術前可得的變項：腫瘤大小與顆數、AFP、肝功能（ALBI、Child-Pugh、ICG）、病毒性肝炎、血液檢驗。"],
         "bullet": True, "bullet_color": C["slate"]}], size=13, color=C["muted"], name="驗證說明")

    # ---------------------------------------------------------- 7 方法
    s = D.content("分析方法：競爭風險、因果加權、交叉驗證", "每位病人只接受一種治療，結局有設限與競爭事件",
                  notes=(
                      "這不是一般的分類問題。首先，復發的人如果先死亡，就觀察不到復發，所以用競爭風險模型。"
                      "我們用三個 cause-specific Cox 模型組合成 NTR 的累積發生率，輸出「5 年內發生 NTR 的機率」，可以直接解讀。"
                      "比較切除和移植時，兩組病人本來就不同，用傾向分數 overlap weights 校正。"
                      "影像部分用 SegFormer-B2 做腫瘤分割，並以病人層級交叉驗證避免資料外洩。"))
    meth = [
        ("chart", C["ntr"], "競爭風險模型",
         ["首次事件分三類：NTR、可移植復發、無復發死亡", "三個 cause-specific Cox 組合成「5 年 NTR 機率」",
          "ridge 正則化（α = 100），輸出可直接解讀的絕對風險"]),
        ("checklist", C["ink"], "驗證與評估",
         ["重複 5-fold 交叉驗證 × 3：C-index、時間依存 AUC", "時間外驗證：2000–2012 訓練 → 2013–2018 測試",
          "十分位校準、decision curve、bootstrap 95% CI"]),
        ("swap", C["lt"], "LR vs LT 比較（兩階段）",
         ["傾向分數 overlap weights 校正兩組病人差異", "依 NTR 風險三分層，比較加權 Kaplan–Meier 5 年 OS",
          "治療 × 風險交互作用；納入全部年代做敏感度分析"]),
        ("image", C["teal"], "影像",
         ["SegFormer-B2 腫瘤分割，病人層級 5-fold 交叉驗證", "MVI pilot：形狀／強度手工特徵＋深度特徵",
          "L2 logistic，重複 5-fold × 20 估計 AUC"]),
    ]
    cw2, ch2 = (CW - 0.3) / 2, (YB - Y0 - 0.3) / 2
    for i, (ic, col, ttl, items) in enumerate(meth):
        x, y = M + (i % 2) * (cw2 + 0.3), Y0 + (i // 2) * (ch2 + 0.3)
        card(s, x, y, cw2, ch2, name=f"方法卡 {i + 1}")
        icon(s, ic, x + 0.3, y + 0.28, 0.62, col)
        text(s, x + 1.1, y + 0.28, cw2 - 1.4, 0.62, ttl, size=18, bold=True, anchor=MSO_ANCHOR.MIDDLE,
             name=f"方法標題 {i + 1}")
        text(s, x + 0.35, y + 1.08, cw2 - 0.65, ch2 - 1.15,
             [{"runs": [it], "bullet": True, "bullet_color": col, "after": 5} for it in items], size=14,
             name=f"方法說明 {i + 1}")

    # ---------------------------------------------------------- 8 章節：臨床預測
    D.section("臨床預測結果")
    D.divider("02", "臨床預測結果", "復發型態、P1、P2、兩階段 LR vs LT 比較、決策規則、P3／P4 替代分析", 1,
              notes="第二部分是臨床資料的結果，從復發的型態開始，最後套用決策規則。")

    # ---------------------------------------------------------- 9 復發型態（圖 01、03：02_eda_lr.py）
    s = D.content("NTR 來得早：72% 發生在術後 2 年內", "Milan 內切除病人 1,479 人，追蹤中位數 98 個月；首次事件分三類",
                  src="圖 01、03，analysis/02_eda_lr.py",
                  notes=(
                      "左圖是首次事件的累積發生率，已考慮競爭風險。NTR 5 年 16.3%，之後幾乎不再增加；可移植復發則持續上升到 10 年 41.5%。"
                      "右圖是復發時間的分布：NTR 集中在術後早期，中位 14 個月，72% 在 2 年內；可移植復發中位 32 個月。"
                      "這和「早期復發反映腫瘤、晚期復發反映病肝」一致。這兩張圖裡藍色是 NTR、橘色是可移植復發，請以圖例為準。"))
    fa, fb = FIG / "01_cif_competing_events.png", FIG / "03_recurrence_timing.png"
    xs, ws, hh = fig_row(s, [(fa, "首次事件累積發生率：NTR 5 年 16.3%、可移植復發 10 年 41.5%、無復發死亡 6.2%"),
                             (fb, "復發時間分布：NTR 集中在術後 24 個月內，可移植復發分布較晚")], Y0, 3.75)
    caption_cards(s, xs, ws, Y0 + hh + 0.25, YB, [
        ("累積發生率", "NTR 5 年 16.3%，之後幾乎不再增加；可移植復發持續上升到 10 年 41.5%。"),
        ("復發時間", "NTR 中位 14 個月，72% 在 2 年內；可移植復發中位 32 個月。")])

    # ---------------------------------------------------------- 9b 復發後存活（圖 02：02_eda_lr.py）
    s = D.content("NTR 的後果：復發後 5 年存活只有 33%", "復發後整體存活：不可移植復發 252 人 vs 可移植復發 571 人",
                  src="圖 02，analysis/02_eda_lr.py",
                  notes=(
                      "這張說明為什麼 P2 重要。發生 NTR 的病人，復發後 5 年存活只有 33%，中位存活 36 個月；"
                      "可移植復發的病人 5 年存活 68%，中位 99 個月，兩者差異非常顯著。"
                      "要注意：可移植復發組的存活包含部分病人接受補救性移植或其他根治治療的效果，資料中沒有復發後治療欄位。"))
    f2 = FIG / "02_os_after_recurrence.png"
    w2, h2 = img_size(f2, h=YB - Y0)
    picture(s, f2, M, Y0, h=h2, name="圖 02 復發後存活",
            descr="復發後整體存活 Kaplan–Meier：不可移植復發明顯較差，log-rank p = 8.7e-24")
    rx = M + w2 + 0.4
    rw = W - M - rx
    for i, (lab, a, b, la, lb) in enumerate([("復發後 5 年存活", "33%", "68%", "NTR", "可移植復發"),
                                             ("復發後中位存活", "36", "99", "NTR（月）", "可移植復發（月）")]):
        y = Y0 + i * 1.75
        card(s, rx, y, rw, 1.55, name=f"復發後存活卡 {i + 1}")
        text(s, rx + 0.3, y + 0.15, rw - 0.6, 0.35, lab, size=14, bold=True, name=f"復發後存活標題 {i + 1}")
        hw_ = (rw - 0.6) / 2
        for j, (num, cap, col) in enumerate([(a, la, C["ink"]), (b, lb, C["slate"])]):
            text(s, rx + 0.3 + j * hw_, y + 0.5, hw_, 0.6, num, size=32, bold=True, color=col,
                 anchor=MSO_ANCHOR.MIDDLE, name=f"復發後存活數字 {i + 1}-{j + 1}")
            text(s, rx + 0.3 + j * hw_, y + 1.1, hw_, 0.35, cap, size=12, color=C["muted"],
                 name=f"復發後存活標籤 {i + 1}-{j + 1}")
    yb = Y0 + 3.5
    box(s, rx, yb, rw, YB - yb, C["panel"], radius=0.12, name="復發後存活註解底")
    text(s, rx + 0.3, yb, rw - 0.6, YB - yb, [
        {"runs": [("log-rank p = 8.7 × 10⁻²⁴", {"bold": True})], "after": 4},
        {"runs": [("可移植復發組包含部分補救性移植的效果；資料中沒有復發後治療欄位。", {"color": C["muted"]})]}],
         size=12.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.12, name="復發後存活註解")

    # ---------------------------------------------------------- 10 P1（圖 15、16：08_p1_recurrence.py）
    s = D.content("P1 任何復發：早期看腫瘤，晚期看病肝", "1,598 人、942 次復發；以 24 個月為 landmark 比較預測因子",
                  src="圖 15、16，analysis/08_p1_recurrence.py",
                  notes=(
                      "左圖是早期與晚期復發的風險比，實心點代表 p < 0.05。藍色是早期（2 年內），橘色是晚期（2 年後）。"
                      "早期復發主要由多顆腫瘤、AFP、ALBI、ICG 帶動；晚期復發主要由 C 肝、年齡、低血小板帶動，代表肝硬化和門脈高壓。"
                      "右圖是 P1 模型分三組的累積復發率，10 年分別 47%、64%、76%，模型 C 約 0.61，校準斜率 0.97。"
                      "但 P1 高低不影響復發後能不能移植，三組的復發中 NTR 都約占 30%，所以決策需要專門的 P2。"))
    f16, f15 = FIG / "16_p1_early_vs_late.png", FIG / "15_p1_cif_by_risk.png"
    w16, h16 = img_size(f16, h=YB - Y0)
    picture(s, f16, M, Y0, h=h16, name="圖 16 早晚期復發因子",
            descr="早期與晚期復發的多變項風險比森林圖，實心點 p < 0.05")
    rx = M + w16 + 0.35
    rw = W - M - rx
    w15, h15 = img_size(f15, w=rw)
    picture(s, f15, rx, Y0, w=rw, name="圖 15 P1 風險分組",
            descr="P1 模型三組累積復發率：10 年 47%、64%、76%")
    yb = Y0 + h15 + 0.2
    box(s, rx, yb, rw, YB - yb, (T.ACCENT_3, 0.88), radius=0.12, name="P1 洞見底")
    text(s, rx + 0.3, yb, rw - 0.6, YB - yb, [
        [("5 年累積復發 49%；C 0.61，校準斜率 0.97。", {"bold": True})],
        [("三組的復發中 NTR 都約占 30%：P1 高低不影響能不能移植，決策需要專門的 P2。", {})]],
         size=12.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.12, name="P1 洞見")

    # ---------------------------------------------------------- 11 P2 表現（outputs/p2_competing.md）
    s = D.content("P2 不可移植復發：區辨力中等", "切除後 5 年 NTR 絕對風險；交叉驗證（3 × 5-fold）與時間外驗證（2013–2018）",
                  src="outputs/p2_competing.md，analysis/05_p2_competing.py",
                  notes=(
                      "P2 是核心模型。三個版本：M0 只用腫瘤大小、顆數和 AFP；MT 只用移植組也有的變項；M1 用全部臨床特徵。"
                      "交叉驗證 C 在 0.61 到 0.64 之間，MT 和 M1 差不多，所以拿掉 ICG、AST、ALT 幾乎不掉分。"
                      "時間外驗證時，簡單的 M0 反而最好，而且三個模型都高估新年代的風險，可能是兩個資料來源的檢驗值不一致，需要和李醫師確認。"
                      "這頁的數字都來自 p2_competing.md 的表格。"))
    text(s, M, Y0, 6.4, 0.4, "三個模型的 C-index", size=14, bold=True, name="圖表標題")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, M, Y0 + 0.4, 6.4, 3.85, ["M0 腫瘤＋AFP", "MT 可轉移模型", "M1 全部臨床"],
          [("交叉驗證", [0.607, 0.631, 0.638], C["ink"]), ("時間外驗證", [0.656, 0.626, 0.616], C["slate"])],
          fmt="0.00", vmin=0.5, vmax=0.7, series_fmt={"交叉驗證": "0.000", "時間外驗證": "0.000"},
          name="P2 C-index")
    text(s, M, 6.25, 6.4, 0.5, "C-index 0.5 = 隨機猜測，1.0 = 完美區辨。MT 拿掉 ICG、AST、ALT，區辨力幾乎沒有下降。",
         size=12, color=C["muted"], line_spacing=1.1, name="C-index 註解")
    rx, rw = 7.35, W - M - 7.35
    text(s, rx, Y0, rw, 0.35, "時間依存 AUC（交叉驗證／時間外驗證）", size=14, bold=True, name="AUC 表標題")
    table(s, rx, Y0 + 0.42, rw, [1.5, (rw - 1.5) / 2, (rw - 1.5) / 2],
          [["模型", "AUC 24 個月", "AUC 60 個月"], ["M0", "0.625／0.684", "0.620／0.668"],
           ["MT", "0.661／0.640", "0.668／0.639"], ["M1", "0.673／0.634", "0.684／0.645"]],
          size=12, row_h=0.36, name="AUC 表")
    y2 = Y0 + 0.42 + 1.44 + 0.3
    text(s, rx, y2, rw, 0.35, "時間外驗證的校準：5 年 NTR", size=14, bold=True, name="校準表標題")
    table(s, rx, y2 + 0.42, rw, [1.5, (rw - 1.5) / 2, (rw - 1.5) / 2],
          [["模型", "平均預測", "實際觀察"], ["M0", "19.3%", "12.2%"], ["MT", "17.9%", "12.2%"], ["M1", "18.3%", "12.2%"]],
          size=12, row_h=0.36, name="時間外校準表", highlight={(1, 1): C["ntr"], (2, 1): C["ntr"], (3, 1): C["ntr"]})
    text(s, rx, y2 + 0.42 + 1.44 + 0.12, rw, 0.4, "新年代的病人實際 NTR 較少，模型高估約 6 個百分點。", size=12,
         color=C["muted"], name="校準表註解")

    # ---------------------------------------------------------- 11b P2 因子與分層（圖 04、05：03_baseline_p2.py）
    s = D.content("P2 的主要因子：多顆腫瘤與肝功能", "基準模型（M1 Cox，競爭事件視為設限）：多變項風險比與三組 NTR 累積發生率",
                  src="圖 04、05，analysis/03_baseline_p2.py",
                  notes=(
                      "這兩張來自第一版的基準模型，把可移植復發和死亡當成設限。"
                      "左圖是 NTR 的多變項 Cox，實心點代表 p < 0.05：多顆腫瘤和 ALBI 分數達顯著，腫瘤體積、C 肝、AST 方向一致但不顯著。"
                      "右圖是用模型 out-of-fold 預測分成三組，5 年 NTR 分別是 10.2%、16.5%、22.3%，高風險組約是低風險組的 2 倍。"
                      "後來的競爭風險 MT 模型係數也顯示 ALBI 和腫瘤負荷最重要，方向一致。"))
    fa, fb = FIG / "04_forest_ntr_cox.png", FIG / "05_ntr_cif_by_risk_group.png"
    xs, ws, hh = fig_row(s, [(fa, "NTR 多變項 Cox 森林圖：多顆腫瘤與 ALBI 分數 p < 0.05"),
                             (fb, "M1 模型三組 NTR 累積發生率：5 年 10.2%、16.5%、22.3%")], Y0, 4.2)
    caption_lines(s, xs, ws, Y0 + hh + 0.15, [
        "實心點 p < 0.05：多顆腫瘤、ALBI 分數（連續變項每 1 SD）。",
        "低／中／高風險組 5 年 NTR：10.2%、16.5%、22.3%（各 493 人）。"])

    # ---------------------------------------------------------- 12 校準與 decision curve
    s = D.content("P2 的預測機率可信，θ 在 10–23% 時有淨效益",
                  "MT 模型 out-of-fold 預測；θ 代表願意為避免一次 NTR 付出多少器官成本",
                  src="圖 06、07，analysis/05_p2_competing.py", notes=(
                      "左圖是校準：把病人依預測機率分成十組，比較預測和實際觀察。點大致落在對角線上，5 年平均預測 16.7%、觀察 16.3%。"
                      "但在新年代測試時，模型高估了約 6 個百分點，因為新年代的病人實際 NTR 較少。"
                      "右圖是 decision curve：θ 約 10–23% 時，依模型建議移植比全部移植或全部切除有更高的淨效益。"
                      "θ = 20% 的意思是：願意用 4 個不必要的移植，換 1 次避免的 NTR。"))
    r1 = img_size(FIG / "06_p2_calibration.png", h=1)[0]
    r2 = img_size(FIG / "07_p2_decision_curve.png", h=1)[0]
    hh_ = (CW - 0.35) / (r1 + r2)
    w1, h1 = r1 * hh_, hh_
    picture(s, FIG / "06_p2_calibration.png", M, Y0, w=w1, name="校準圖",
            descr="MT 模型 2 年與 5 年十分位校準圖：預測 NTR 機率 vs 觀察值，點大致沿對角線")
    w2, h2 = img_size(FIG / "07_p2_decision_curve.png", h=h1)
    picture(s, FIG / "07_p2_decision_curve.png", W - M - w2, Y0, h=h2, name="Decision curve",
            descr="Decision curve：θ 約 10–23% 時模型淨效益高於全部移植與全部切除")
    yb = Y0 + h1 + 0.3
    for x, w, ttl, body in [
        (M, w1, "校準", "5 年平均預測 16.7%、觀察 16.3%，十分位斜率 0.89。新年代測試則高估：預測 17.9%，觀察 12.2%。"),
        (W - M - w2, w2, "Decision curve", "θ = 20% 時建議 23% 的人移植，淨效益每 100 人 +0.96；全部移植為 −4.62。")]:
        card(s, x, yb, w, YB - yb, name=f"{ttl} 說明卡")
        text(s, x + 0.3, yb + 0.12, w - 0.6, YB - yb - 0.24,
             [[(ttl + "：", {"bold": True}), (body, {})]], size=13, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.15,
             name=f"{ttl} 說明")

    # ---------------------------------------------------------- 13 兩階段（lr_vs_lt.md）
    s = D.content("兩階段分析：高 NTR 風險層移植存活較好", "2005–2018 年切除 1,354 人 vs 移植 45 人；overlap 加權後比較整體存活",
                  src="圖 08，analysis/06_lr_vs_lt.py", notes=(
                      "這是 12-01 會議決定的兩階段分析：先用切除組建立 NTR 風險分層，再把同一組切點套到移植組，在每一層比較兩種治療。"
                      "加權後兩組在傾向分數模型內所有共變項的 SMD 都是 0。"
                      "低風險層兩者相近；高風險層移植的 5 年存活比切除高 18 個百分點，方向符合「移植效益集中在切除後容易失去移植機會的人」。"
                      "但每層只有 11 到 19 位移植病人、2 到 6 位死亡，信賴區間很寬，交互作用也不顯著，還不能下結論。"
                      "中風險層移植較差，但只有 15 人，很可能是隨機波動。"))
    w8, h8 = img_size(FIG / "08_os_lr_vs_lt_by_stratum.png", w=CW)
    picture(s, FIG / "08_os_lr_vs_lt_by_stratum.png", M, 1.72, w=CW, name="分層存活曲線",
            descr="依 NTR 風險分層的加權 Kaplan–Meier：全部 79% vs 79%，低 93% vs 90%，中 84% vs 66%，高 65% vs 83%")
    ty = 1.72 + h8 + 0.15
    rows = [["NTR 風險層", "LR / LT 人數", "5 年 OS：LR", "5 年 OS：LT", "差異（95% CI）"],
            ["全部", "1,354 / 45", "79%", "79%", "0（−15 至 +13）"],
            ["低（< 13.5%）", "462 / 11", "93%", "90%", "−3（−25 至 +10）"],
            ["中", "456 / 15", "84%", "66%", "−18（−44 至 +6）"],
            ["高（≥ 18.0%）", "436 / 19", "65%", "83%", "+18（−4 至 +38）"]]
    rh_ = (YB - ty) / 5
    table(s, M, ty, 8.1, [1.75, 1.45, 1.35, 1.35, 2.2], rows, size=12, row_h=rh_, bold_rows=(4,),
          highlight={(4, 4): C["lt"], (4, 3): C["lt"], (4, 2): C["lr"]}, name="分層存活表")
    rx = M + 8.1 + 0.3
    rw = W - M - rx
    card(s, rx, ty, rw, YB - ty, name="分層說明卡")
    text(s, rx + 0.25, ty + 0.1, rw - 0.5, YB - ty - 0.2, [
        {"runs": [("交互作用：", {"bold": True}), ("NTR 每增加 10 個百分點，HR 乘以 0.74，p = 0.50", {})], "after": 6},
        {"runs": [("敏感度：", {"bold": True}), ("納入全部 76 位移植，高風險層 +21（+3 至 +40）", {})]}],
         size=12.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.1, name="分層說明")

    # ---------------------------------------------------------- 14 決策規則（decision_rule.md）
    s = D.content("決策規則：22% 的切除病人會被建議移植",
                  "θ = 20%：切除組 1,479 人中，1,142 人建議切除、322 人建議移植、15 人建議其他治療",
                  src="圖 09、outputs/decision_rule.md，analysis/07_decision_rule.py", notes=(
                      "左圖是課程簡報的兩軸決策圖，套上真實病人：橫軸是預測的 5 年 NTR，縱軸是肝功能 ALBI。"
                      "右上是切除組依規則分組後的實際結局：被建議移植的人，實際切除後 5 年 NTR 24%，被建議切除的人 14%。"
                      "換算約每 4.2 個移植可以避免 1 次 NTR。"
                      "合併兩組看：被建議移植的人，實際做移植的加權 5 年 OS 81%，做切除的 64%；被建議切除的人則是切除較好。"
                      "這個方向符合規則的設計，但移植組人數少，需要新資料驗證。"))
    w9, h9 = img_size(FIG / "09_decision_map.png", h=YB - Y0 + 0.05)
    picture(s, FIG / "09_decision_map.png", M, Y0 - 0.05, h=h9, name="決策地圖",
            descr="兩軸決策圖：橫軸預測 5 年 NTR，縱軸 ALBI；θ = 20% 虛線；切除與移植病人散點")
    rx = M + w9 + 0.35
    rw = W - M - rx
    text(s, rx, Y0, rw, 0.4, "切除病人依建議分組的實際結局", size=14, bold=True, name="圖表標題")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, rx, Y0 + 0.4, rw, 2.75,
          ["建議 LR（1,142）", "建議 LT（322）", "其他（15）"],
          [("實際 5 年 NTR", [0.14, 0.24, 0.27], C["ntr"]), ("實際 5 年 OS", [0.84, 0.72, 0.51], C["slate"])],
          fmt="0%", vmin=0, vmax=1.0, gap=60, label_size=11, axis_size=11, name="依建議分組結局")
    yb = Y0 + 3.4
    aw = 2.15
    card(s, rx, yb, aw, YB - yb, name="NNT 卡")
    text(s, rx + 0.2, yb + 0.15, aw - 0.4, 0.8, [[("≈ 4", {"size": 40})]], bold=True, color=C["lt"],
         anchor=MSO_ANCHOR.MIDDLE, name="NNT 數字")
    text(s, rx + 0.2, yb + 0.98, aw - 0.4, YB - yb - 1.05, ["個移植可避免", "1 次 NTR（4.2）"], size=12.5,
         color=C["muted"], line_spacing=1.1, name="NNT 說明")
    bx, bw = rx + aw + 0.25, rw - aw - 0.25
    card(s, bx, yb, bw, YB - yb, name="加權 OS 卡")
    text(s, bx + 0.25, yb + 0.15, bw - 0.5, YB - yb - 0.3, [
        {"runs": [("加權 5 年 OS（兩組合併）", {"bold": True})], "after": 8},
        {"runs": [("建議移植者", {"bold": True})], "after": 1},
        {"runs": [("LT ", {"color": C["lt"], "bold": True}), ("81%  vs  ", {}), ("LR ", {"color": C["lr"], "bold": True}),
                  ("64%", {})], "after": 8},
        {"runs": [("建議切除者", {"bold": True})], "after": 1},
        {"runs": [("LT ", {"color": C["lt"], "bold": True}), ("78%  vs  ", {}), ("LR ", {"color": C["lr"], "bold": True}),
                  ("87%", {})]}], size=12.5, anchor=MSO_ANCHOR.MIDDLE, name="加權 OS")

    # ---------------------------------------------------------- 15 P4（outputs/p3_p4_proxy.md）
    s = D.content("P4 替代：肝功能越差，切除後 90 天死亡越高", "沒有肝衰竭標籤，以切除後 90 天內死亡代替（2,534 人，死亡 43 人）",
                  src="outputs/p3_p4_proxy.md，analysis/09_p3_p4_proxy.py",
                  notes=(
                      "P4 是切除後肝衰竭，資料中沒有這個標籤，所以先用 90 天內死亡代替。2,534 位切除病人中 43 人在 90 天內死亡。"
                      "肝功能越差，90 天死亡越高：Child-Pugh 7 分以上 15%。符合決策規則肝功能條件的人 6.3%，其他人 1.3%。"
                      "ALBI 單獨的 AUC 0.74，比 Child-Pugh 和 ICG 好。這頁的數字來自 p3_p4_proxy.md 的表格。"))
    text(s, M, Y0, 7.6, 0.4, "切除後 90 天死亡率，依肝功能指標分組", size=14, bold=True, name="圖表標題")
    cats = ["ALBI 1", "ALBI 2", "CP 5", "CP 6", "CP ≥ 7", "ICG < 10", "ICG 10–20", "ICG > 20"]
    vals = [0.009, 0.036, 0.008, 0.048, 0.150, 0.011, 0.017, 0.053]
    pcs = [C["teal"]] * 2 + [C["ink"]] * 3 + [C["violet"]] * 3
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, M, Y0 + 0.4, 7.6, 4.0, cats, [("90 天死亡率", vals, C["ink"])],
          fmt="0%", vmin=0, vmax=0.18, gap=45, label_size=11, axis_size=11, point_colors=pcs,
          series_fmt={"90 天死亡率": "0.0%"}, name="90 天死亡率")
    text(s, M, 6.4, 7.6, 0.35,
         [[("■ ", {"color": C["teal"]}), ("ALBI 分級     ", {}), ("■ ", {"color": C["ink"]}), ("Child-Pugh 分數     ", {}),
           ("■ ", {"color": C["violet"]}), ("ICG R15（%）", {})]], size=12, color=C["muted"], name="P4 圖例")
    rx, rw = 8.6, W - M - 8.6
    card(s, rx, Y0, rw, 2.3, name="P4 規則條件卡")
    text(s, rx + 0.3, Y0 + 0.2, rw - 0.6, 0.4, "決策規則的肝功能條件", size=14, bold=True, name="P4 規則標題")
    text(s, rx + 0.3, Y0 + 0.65, rw - 0.6, 0.75,
         [[("6.3%", {"color": C["ntr"]}), (" vs ", {"size": 18, "color": C["muted"]}), ("1.3%", {"color": C["teal"]})]],
         size=34, bold=True, anchor=MSO_ANCHOR.MIDDLE, name="P4 規則數字")
    text(s, rx + 0.3, Y0 + 1.45, rw - 0.6, 0.75, "符合 vs 不符合（Child-Pugh ≥ 7、ALBI 3 級或 ICG R15 > 20%）",
         size=12, color=C["muted"], line_spacing=1.1, name="P4 規則說明")
    card(s, rx, Y0 + 2.55, rw, YB - Y0 - 2.55, name="P4 AUC 卡")
    text(s, rx + 0.3, Y0 + 2.75, rw - 0.6, 0.4, "單獨區辨 90 天死亡的 AUC", size=14, bold=True, name="P4 AUC 標題")
    table(s, rx + 0.3, Y0 + 3.25, rw - 0.6, [(rw - 0.6) * 0.6, (rw - 0.6) * 0.4],
          [["指標", "AUC"], ["ALBI 分數", "0.74"], ["Child-Pugh", "0.67"], ["ICG R15", "0.64"]],
          size=12, row_h=0.33, name="P4 AUC 表", bold_rows=(1,))

    # ---------------------------------------------------------- 15b P3（圖 17：09_p3_p4_proxy.py）
    s = D.content("P3 替代：移植後存活，依 Milan 與 Metroticket 2.0", "移植組 162 人、死亡 43 人；沒有復發日期，以移植後死亡代替",
                  src="圖 17，analysis/09_p3_p4_proxy.py",
                  notes=(
                      "P3 是移植後復發。移植組沒有復發日期，只能看死亡。"
                      "左圖依 Milan 標準分組，Milan 內和超出的 5 年存活都是 81%；右圖依 Metroticket 2.0，也就是決策規則中 P3 > τ 的替代條件。"
                      "不符合 Metroticket 2.0 的人 5 年存活 78%，符合的人 82%，HR 1.58，方向合理但不顯著。"
                      "虛線是腫瘤資料不明的 42 人。樣本小，而且死亡不等於復發，所以只能說方向合理。"))
    f17 = FIG / "17_lt_os_by_criteria.png"
    w17, h17 = img_size(f17, h=3.8)
    picture(s, f17, M + (CW - w17) / 2, Y0, h=h17, name="圖 17 移植後存活",
            descr="移植後整體存活：依 Milan 標準與依 Metroticket 2.0 分組的 Kaplan–Meier")
    yb = Y0 + h17 + 0.2
    cw3_ = (CW - 0.6) / 3
    for i, (ttl, body) in enumerate([("符合 vs 不符合 Metroticket 2.0", "5 年 OS：82% vs 78%（91／29 人）"),
                                     ("不符合者的死亡風險", "HR 1.58（0.71–3.49），未達顯著"),
                                     ("Milan 內 vs 超出", "5 年 OS：81% vs 81%（76／44 人）")]):
        x = M + i * (cw3_ + 0.3)
        card(s, x, yb, cw3_, YB - yb, name=f"P3 說明卡 {i + 1}")
        text(s, x + 0.25, yb, cw3_ - 0.5, YB - yb, [{"runs": [(ttl, {"bold": True})], "after": 2}, body],
             size=12.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.08, name=f"P3 說明 {i + 1}")

    # ---------------------------------------------------------- 16 章節：影像
    D.section("影像分析")
    D.divider("03", "影像分析", "舊分割結果盤點、SegFormer-B2 腫瘤分割（病人層級交叉驗證）、MVI 影像 pilot", 2,
              notes="第三部分是影像。先盤點舊的分割結果，再看重新訓練的 SegFormer-B2 的真實表現，最後是 MVI 的影像 pilot。")

    # ---------------------------------------------------------- 16b 舊 U-Net 盤點（圖 10、11：10_seg_audit.py）
    s = D.content("先盤點舊結果：U-Net 的分數偏樂觀", "舊 U-Net 沒有訓練／測試切分紀錄，多數影像可能在訓練集內",
                  src="圖 10、11，analysis/10_seg_audit.py",
                  notes=(
                      "專案原本就有一個 U-Net 的分割結果。左圖是它和現有標註的吻合度：代表切片 Dice 中位 0.91，看起來很好。"
                      "但它沒有切分紀錄，多數影像可能在訓練集內，所以這是樂觀上限，不能當作真實表現。"
                      "對位到其他期別的影像，QC 正常的中位 0.72，QC 有疑慮的只有 0.50。"
                      "右圖是代表切片的實例，依 Dice 由高到低；最後兩張完全沒抓到。因此我們用 SegFormer-B2 重新訓練，並做病人層級交叉驗證。"))
    fa, fb = FIG / "10_seg_dice_by_tier.png", FIG / "11_seg_overlays.png"
    xs, ws, hh = fig_row(s, [(fa, "舊 U-Net 的 Dice 分布：代表切片中位 0.91、其他期別 0.72 與 0.50"),
                             (fb, "舊 U-Net 代表切片實例：綠為現有 mask、橘為 U-Net 預測，依 Dice 由高到低")], Y0, 3.95)
    caption_cards(s, xs, ws, Y0 + hh + 0.2, YB, [
        ("吻合度", "代表切片 Dice 中位 0.91、偵測 88%；其他期別 0.72（QC 正常）與 0.50（QC 有疑慮）。"),
        ("下一步", "沒有切分紀錄，分數只是樂觀上限 → 以 SegFormer-B2 做病人層級交叉驗證。")])

    # ---------------------------------------------------------- 17 分割（圖 13：13_seg_eval.py）
    s = D.content("腫瘤分割：代表切片 Dice 0.90", "SegFormer-B2，568 張影像、169 位病人；每張都由沒看過該病人的模型預測",
                  src="圖 13，analysis/13_seg_eval.py",
                  notes=(
                      "我們用團隊選定的 SegFormer MiT-B2 重新訓練，做病人層級 5-fold 交叉驗證，每張影像都由沒看過該病人的模型預測。"
                      "醫師審閱的代表切片 Dice 中位數 0.90、偵測率 95%；全部影像的病灶偵測率 86%，落在團隊回報的 0.86–0.89 水準。"
                      "右圖是交叉驗證的實例，依 Dice 由高到低：大腫瘤幾乎完全重疊；最後一張 99-1 把右腎誤認成腫瘤。"
                      "注意：現有標註是醫師點選後由 SAM 描邊，邊界沒有經過醫師確認，所以 Dice 代表和現有標註的一致程度。"))
    f13 = FIG / "13_seg_cv_overlays.png"
    w13, h13 = img_size(f13, h=YB - Y0)
    picture(s, f13, W - M - w13, Y0, h=h13, name="圖 13 交叉驗證分割實例",
            descr="SegFormer-B2 交叉驗證分割實例 12 張：綠為現有 mask、橘為預測，依 Dice 由高到低")
    lw = W - M - w13 - 0.5 - M
    for i, (num, lab) in enumerate([("0.90", "Dice 中位數（代表切片 170 張）"), ("95%", "影像偵測率（代表切片）"),
                                    ("86%", "病灶偵測率（全部 568 張）")]):
        y = Y0 + i * 1.2
        text(s, M, y, lw, 0.68, num, size=38, bold=True, color=C["teal"], anchor=MSO_ANCHOR.BOTTOM,
             name=f"分割數字 {i + 1}")
        text(s, M, y + 0.7, lw, 0.4, lab, size=13.5, color=C["muted"], name=f"分割標籤 {i + 1}")
    box(s, M, 5.6, lw, YB - 5.6, C["panel"], radius=0.12, name="分割方法底")
    text(s, M + 0.25, 5.6, lw - 0.5, YB - 5.6, [
        [("亮綠：", {"bold": True}), ("現有標註（醫師點選＋SAM 描邊，邊界未確認）", {})],
        [("橘：", {"bold": True}), ("SegFormer-B2 交叉驗證預測", {})]],
         size=12.5, line_spacing=1.12, anchor=MSO_ANCHOR.MIDDLE, name="分割方法")

    # ---------------------------------------------------------- 18 分割比較與弱點（圖 12：13_seg_eval.py）
    s = D.content("分割的弱點：小腫瘤與非代表期別", "SegFormer-B2 交叉驗證 vs 舊 U-Net（很可能看過這些影像，屬樂觀上限）",
                  src="圖 12、outputs/seg_cv_results.md，analysis/13_seg_eval.py",
                  notes=(
                      "左圖比較代表切片的 Dice 分布：SegFormer 中位 0.90，舊 U-Net 0.91，但 U-Net 很可能看過這些影像；"
                      "SegFormer 在 0 附近（完全沒抓到）的比例明顯較少，所以偵測率較高。"
                      "左下依腫瘤大小三等分：大腫瘤 Dice 0.90、偵測 98%；小腫瘤只有 0.67、79%。"
                      "右表的其他期別影像，標註是對位過去的，本身就比較不準。"
                      "門檻從 0.3 調到 0.6，偵測率都在 94–95%，代表沒抓到的腫瘤是模型完全沒看到，調門檻沒有用。"))
    f12 = FIG / "12_seg_cv_dice.png"
    lw = 6.1
    w12, h12 = img_size(f12, w=lw)
    picture(s, f12, M, Y0, w=lw, name="圖 12 SegFormer vs U-Net Dice",
            descr="代表切片 Dice 分布：SegFormer-B2 交叉驗證中位 0.90，舊 U-Net 中位 0.91（樂觀上限）")
    ty = Y0 + h12 + 0.15
    table(s, M, ty, lw, [2.2, (lw - 2.2) / 3, (lw - 2.2) / 3, (lw - 2.2) / 3],
          [["依腫瘤大小（568 張）", "小", "中", "大"], ["Dice 中位數", "0.67", "0.79", "0.90"],
           ["影像偵測率", "79%", "88%", "98%"]], size=12, row_h=(YB - ty) / 3, name="依大小分割表現表")
    rx, rw = 7.0, W - M - 7.0
    rows = [["影像", "Dice 中位數", "Dice ≥ 0.7", "影像偵測", "病灶偵測"],
            ["代表切片（170）", "0.90", "84%", "95%", "90%"],
            ["其他期別（398）", "0.77", "57%", "86%", "84%"],
            ["全部（568）", "0.82", "65%", "89%", "86%"]]
    table(s, rx, Y0, rw, [1.55, 1.2, 1.0, 1.0, 0.98], rows, size=12, row_h=0.42, name="分割表現表")
    yb = Y0 + 1.68 + 0.3
    card(s, rx, yb, rw, 1.3, name="U-Net 比較卡")
    text(s, rx + 0.3, yb + 0.12, rw - 0.6, 0.35, "偵測率：舊 U-Net → SegFormer-B2", size=13.5, bold=True,
         name="U-Net 比較標題")
    for j, (lab, a, b_) in enumerate([("代表切片", "88%", "95%"), ("全部影像", "80%", "89%")]):
        x = rx + 0.3 + j * (rw - 0.6) / 2
        text(s, x, yb + 0.5, (rw - 0.6) / 2, 0.7, [
            [(a, {"color": C["muted"]}), (" → ", {"color": C["muted"], "size": 18}), (b_, {"color": C["teal"]})],
            [(lab, {"size": 11.5, "bold": False, "color": C["muted"]})]], size=24, bold=True, name=f"U-Net 比較 {j + 1}")
    yc = yb + 1.3 + 0.3
    box(s, rx, yc, rw, YB - yc, (T.ACCENT_4, 0.88), radius=0.12, name="弱點底")
    icon(s, "warning", rx + 0.25, yc + (YB - yc - 0.55) / 2, 0.55, C["ntr"])
    text(s, rx + 0.95, yc, rw - 1.15, YB - yc,
         [[("弱點：", {"bold": True, "color": C["ntr"]}), ("小腫瘤、其他期別、原有彩色箭頭的影像。", {})],
          [("門檻從 0.3 調到 0.6，偵測率都在 94–95%：漏掉的腫瘤是模型完全沒看到。", {"color": C["muted"]})]],
         size=12.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.12, name="弱點說明")

    # ---------------------------------------------------------- 19 MVI pilot（圖 14：14_mvi_pilot.py）
    s = D.content("MVI pilot：影像特徵需要醫師確認的邊界", "167 人，MVI 陽性 49%；L2 logistic，重複 5-fold × 20",
                  src="圖 14、outputs/mvi_pilot.md，analysis/14_mvi_pilot.py",
                  notes=(
                      "MVI 是微血管侵犯，是最強的復發預測因子，但術後病理才知道，所以我們試著用術前影像預測。"
                      "左圖是交叉驗證的 ROC：臨床模型 AUC 0.67；加上自動分割的影像特徵是 0.64；改用現有 mask 算影像特徵（虛線 C′）可以到 0.71。"
                      "差距在腫瘤邊緣的形狀：MVI 陽性的腫瘤較不圓、較不凸，但自動分割的邊界比較平滑，這個訊號就消失了。"
                      "病理 MVI 確實預測 NTR，HR 2.8，所以 MVI 是值得預測的中介標籤；要用邊緣特徵，需要醫師確認過邊界的 mask。"))
    f14 = FIG / "14_mvi_roc.png"
    w14, h14 = img_size(f14, h=YB - Y0)
    picture(s, f14, M, Y0, h=h14, name="圖 14 MVI ROC",
            descr="術前預測病理 MVI 的 ROC：A 臨床 0.67、B 影像 0.62、C 臨床＋影像 0.64、D 深度特徵 0.64、C′ 現有 mask 0.71")
    rx = M + w14 + 0.45
    rw = W - M - rx
    for i, (ic, col, ttl, big, body) in enumerate([
        ("search", C["violet"], "邊緣形狀是關鍵", "0.71",
         "C′ 用現有 mask 算影像特徵。MVI 陽性的腫瘤較不圓、較不凸，凸度單變項 AUC 0.75；自動分割的邊界較平滑，形狀特徵和現有 mask 的相關只有 0.16，訊號因此消失。"),
        ("pulse", C["ntr"], "MVI 值得預測", "HR 2.82",
         "病理 MVI 預測 NTR（95% CI 1.48–5.37）；術前預測的 MVI 機率每 +10 個百分點，HR 1.17–1.18。")]):
        y = Y0 + i * 2.5
        card(s, rx, y, rw, 2.35, name=f"MVI 卡 {i + 1}")
        icon(s, ic, rx + 0.3, y + 0.25, 0.55, col)
        text(s, rx + 1.0, y + 0.25, rw - 3.0, 0.55, ttl, size=16, bold=True, anchor=MSO_ANCHOR.MIDDLE,
             name=f"MVI 卡標題 {i + 1}")
        text(s, rx + rw - 2.25, y + 0.22, 2.0, 0.6, big, size=24, bold=True, color=col, align=PP_ALIGN.RIGHT,
             anchor=MSO_ANCHOR.MIDDLE, name=f"MVI 卡數字 {i + 1}")
        text(s, rx + 0.3, y + 0.95, rw - 0.6, 1.3, body, size=14, line_spacing=1.12, name=f"MVI 卡說明 {i + 1}")

    # ---------------------------------------------------------- 20 章節：上限與下一步
    D.section("模型上限與下一步")
    D.divider("04", "模型上限與下一步", "還能進步多少、醫師方法 vs AI、限制、需要確認的資料", 3,
              notes="最後一部分：模型還能進步多少、怎麼和醫師的方法比較，以及接下來需要的資料。")

    # ---------------------------------------------------------- 21 模型上限（model_headroom.md）
    s = D.content("換更強的演算法，只多約 0.01", "隨機存活森林、梯度提升、三者集成，以及衍生特徵（APRI、FIB-4）",
                  src="outputs/model_headroom.md，analysis/21_model_headroom.py", notes=(
                      "我們在同一組 5-fold 切分下，比較目前的 Cox 和幾種更強的方法。"
                      "最好的隨機存活森林只比 Cox 多約 0.01；在新年代測試多約 0.03，但仍在誤差範圍內。"
                      "主模型維持 Cox，因為它好解釋，也能算出校準過的 5 年機率；RSF 列為敏感度分析。"
                      "結論是瓶頸在資料的資訊量，要明顯提升需要右邊這些新資訊。"))
    text(s, M, Y0, 7.2, 0.4, "C-index：同一組重複 5-fold 切分", size=14, bold=True, name="圖表標題")
    meth_ = ["Cox（目前）", "Cox＋衍生特徵", "隨機存活森林", "梯度提升", "三者集成"]
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, M, Y0 + 0.4, 7.2, YB - Y0 - 0.4, meth_,
          [("P2 不可移植復發", [0.640, 0.637, 0.648, 0.637, 0.647], C["ntr"]),
           ("P1 任何復發", [0.613, 0.609, 0.623, 0.616, 0.621], C["slate"])],
          fmt="0.00", vmin=0.5, vmax=0.7, series_fmt={"P2 不可移植復發": "0.000", "P1 任何復發": "0.000"},
          gap=55, overlap=-8, label_size=10.5, axis_size=11, name="模型上限 C-index")
    rx, rw = 8.2, W - M - 8.2
    text(s, rx, Y0, rw, 0.4, "能明顯提升的是新資訊", size=16, bold=True, name="新資訊標題")
    for i, (ic, col, ttl, body) in enumerate([
        ("image", C["teal"], "術前 CT 原始影像（DICOM）", "腫瘤特徵，尤其是 MVI 相關的邊緣型態"),
        ("pulse", C["ntr"], "資料裡沒有的術前變項", "PIVKA-II、HBV DNA、門脈高壓"),
        ("sliders", C["ink"], "檢驗值的一致性", "兩個切除資料來源之間的單位與方法"),
        ("person", C["violet"], "醫師確認過邊界的標註", "腫瘤與肝臟 mask，供邊緣特徵使用")]):
        y = Y0 + 0.6 + i * 1.07
        icon(s, ic, rx, y + 0.08, 0.62, col)
        text(s, rx + 0.85, y, rw - 0.85, 0.95, [{"runs": [(ttl, {"bold": True, "size": 14.5})], "after": 2},
                                              {"runs": [(body, {"size": 12.5, "color": C["muted"]})]}],
             anchor=MSO_ANCHOR.MIDDLE, name=f"新資訊 {i + 1}")

    # ---------------------------------------------------------- 22 醫師 vs AI（doctor_vs_ai/README.md）
    s = D.content("醫師方法 vs AI：比較工具已備妥", "會議中提到準確率：醫師約 80%、AI 約 82%，需要在相同設定下才能比較",
                  src="analysis/20_doctor_vs_ai.py、outputs/doctor_vs_ai/", notes=(
                      "會議中的 82% 和 80% 可能來自不同的資料、結局或時間點，不能直接比較。"
                      "我們固定 2013–2018 年 650 位病人為測試集，也就是 AI 時間外驗證用的同一群人。"
                      "請醫師在範本的 doctor_score 欄填入他的方法的分數，程式就會在同一結局、同一時間點計算 AUC，並用配對 bootstrap 比較。"
                      "目前 AI 在這個設定下的 AUC 是 0.63 到 0.68。"))
    steps4 = [("1", "固定測試集", "2013–2018 年 650 位切除病人，與 AI 的時間外驗證相同"),
              ("2", "醫師填分數", "在 test_set_template.csv 的 doctor_score 欄填入醫師方法的分數"),
              ("3", "同一設定", "同一結局（NTR）、同一時間點（24／60 個月）計算 AUC"),
              ("4", "配對 bootstrap", "比較兩者 AUC 的差異與 95% CI，結果寫入 results.md")]
    sw4, sg = (CW - 3 * 0.4) / 4, 0.4
    for i, (n, ttl, body) in enumerate(steps4):
        x = M + i * (sw4 + sg)
        card(s, x, Y0, sw4, 2.55, name=f"步驟卡 {n}")
        badge(s, x + 0.3, Y0 + 0.3, 0.6, n, C["ink"], size=18)
        text(s, x + 0.3, Y0 + 1.05, sw4 - 0.6, 0.4, ttl, size=16, bold=True, name=f"步驟標題 {n}")
        text(s, x + 0.3, Y0 + 1.5, sw4 - 0.6, 0.95, body, size=12.5, color=C["muted"], line_spacing=1.12,
             name=f"步驟說明 {n}")
        if i < 3:
            a = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, I(x + sw4 + 0.09), I(Y0 + 1.1), I(0.22), I(0.32))
            fill(a, C["slate"])
            a.line.fill.background()
            a.name = f"箭頭 {n}"
    yb = Y0 + 2.85
    hw = (CW - 0.3) / 2
    card(s, M, yb, hw, YB - yb, name="AI AUC 卡")
    text(s, M + 0.35, yb + 0.2, hw - 0.7, 0.85, "0.63–0.68", size=40, bold=True, color=C["ink"],
         anchor=MSO_ANCHOR.MIDDLE, name="AI AUC")
    text(s, M + 0.35, yb + 1.1, hw - 0.7, YB - yb - 1.2,
         "AI 在這個設定下的 AUC（MT／M0／M1 模型，24 與 60 個月）", size=13, color=C["muted"], name="AI AUC 說明")
    x2 = M + hw + 0.3
    box(s, x2, yb, hw, YB - yb, C["panel"], radius=0.12, name="比較提醒底")
    icon(s, "info", x2 + 0.3, yb + (YB - yb - 0.6) / 2, 0.6, C["ink"])
    text(s, x2 + 1.1, yb + 0.25, hw - 1.4, YB - yb - 0.5, [
        {"runs": [("為什麼不能直接比 82% 和 80%？", {"bold": True})], "after": 4},
        {"runs": [("兩個數字可能來自不同的測試集、結局或時間點；在同一組病人、結局與時間點下計算，比較才公平。", {})]}],
         size=13, line_spacing=1.12, anchor=MSO_ANCHOR.MIDDLE, name="比較提醒")

    # ---------------------------------------------------------- 23 限制（final_report.md 第 5 節）
    s = D.content("研究限制", "解讀結果時需要注意的地方",
                  notes=(
                      "第一，這是觀察性資料，醫師選擇移植或切除有未測量的理由，加權只能校正已測量的變項。"
                      "第二，移植組樣本小，而且沒有復發欄位，所以 P3 無法建模。"
                      "第三，兩個切除資料來源的檢驗值可能不一致，時間外驗證的區辨力下降、絕對風險高估。"
                      "第四，P3、P4 沒有正式標籤。第五，影像是 JPG 截圖，標註邊界未經醫師確認。"))
    lims = [("people", "觀察性資料", "選擇治療的理由有未測量的部分；沒有等待名單脫落資料（93% 為活體移植，影響較小）"),
            ("swap", "移植組樣本小", "主分析 45 人、全部 76 人；每個風險層只有 11–19 位移植病人、2–6 位死亡"),
            ("sliders", "檢驗值可能不一致", "兩個切除資料來源之間，時間外驗證的區辨力下降、絕對風險高估"),
            ("clipboard", "P3、P4 沒有正式標籤", "只能以移植後死亡、切除後 90 天死亡替代"),
            ("image", "影像資料", "單張 JPG 截圖、期相不一致、沒有 HU 值；標註邊界未經醫師確認，pilot 樣本也小")]
    rh5, rg5 = 0.8, 0.165
    for i, (ic, ttl, body) in enumerate(lims):
        y = Y0 + i * (rh5 + rg5)
        box(s, M, y, CW, rh5, C["panel"], radius=0.12, name=f"限制列 {i + 1}")
        icon(s, ic, M + 0.2, y + 0.12, 0.56, C["slate"])
        text(s, M + 1.0, y, 2.7, rh5, ttl, size=15, bold=True, anchor=MSO_ANCHOR.MIDDLE, name=f"限制標題 {i + 1}")
        text(s, M + 3.75, y, CW - 3.95, rh5, body, size=13.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.1,
             name=f"限制說明 {i + 1}")

    # ---------------------------------------------------------- 24 需要確認（final_report.md 第 6 節）
    s = D.content("需要李醫師確認或提供", "這些假設若有誤，相關結果會改變；新資料到了即可從頭重跑全部分析",
                  notes=(
                      "這頁是需要李醫師協助的事項。切除組和移植組各有幾項編碼需要確認，尤其是移植組 OS_code 是否和切除組相反。"
                      "新資料方面，最重要的是重寄的切除組與移植組，以及切除後肝衰竭的標籤。"
                      "醫師方法的分數填進範本後，就能完成醫師 vs AI 的比較。"))
    asks = [
        ("people", C["lr"], "切除組", ["清理時的 9 項假設（見 README）", "兩個資料來源的性別編碼", "OS_code 2／9 的意義",
                                       "B1 欄位的定義", "198 位復發型態不明的病人"]),
        ("swap", C["lt"], "移植組", ["OS_code：1 = 存活、0 = 死亡？", "性別：1 = 男？", "Initial CT 是否為橋接治療前的大小",
                                     "CT number = 0 的意義", "「x(切過)」是否為補救性移植", "44 位超出 Milan 者是否經過降期",
                                     "是否有移植後復發日期"]),
        ("doc", C["teal"], "新資料與標註", ["重寄的切除組（約 2,005 人）與移植組（210–220 人），標出術前／術後欄位",
                                            "切除後肝衰竭（ISGLS B/C）或 90 天死亡", "醫師方法的預測分數：填在 doctor_score 欄",
                                            "醫師修正過邊界的腫瘤 mask 與肝臟標註"])]
    ch24 = 3.75
    for i, (ic, col, ttl, items) in enumerate(asks):
        x = M + i * (cw3 + g3)
        card(s, x, Y0, cw3, ch24, name=f"待確認卡 {ttl}")
        icon(s, ic, x + 0.3, Y0 + 0.3, 0.6, col)
        text(s, x + 1.08, Y0 + 0.3, cw3 - 1.3, 0.6, ttl, size=18, bold=True, anchor=MSO_ANCHOR.MIDDLE,
             name=f"待確認標題 {ttl}")
        text(s, x + 0.3, Y0 + 1.1, cw3 - 0.55, ch24 - 1.2,
             [{"runs": [it], "bullet": True, "bullet_color": col, "after": 5} for it in items], size=13,
             line_spacing=1.05, name=f"待確認項目 {ttl}")
    yb = Y0 + ch24 + 0.3
    box(s, M, yb, CW, YB - yb, C["panel"], radius=0.12, name="回覆方式底")
    icon(s, "clipboard", M + 0.3, yb + (YB - yb - 0.55) / 2, 0.55, C["ink"])
    text(s, M + 1.1, yb, CW - 1.4, YB - yb, [
        [("回覆方式：", {"bold": True}), ("編碼問題可以直接回覆；醫師分數請填入 doctor_vs_ai/test_set_template.csv 後寄回，", {}),
         ("說明在同資料夾的 README。", {})]], size=13.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.12, name="回覆方式")

    # ---------------------------------------------------------- 25 結論與下一步
    s = D.content("結論與下一步", dark=True, notes=(
        "三個結論：NTR 可以在術前估計，模型區辨力中等但校準好；移植效益可能集中在高 NTR 風險的人，但需要更多移植病人確認；"
        "要再進步，靠的是新資訊而不是新演算法。"
        "下一步依序是：確認編碼、新資料到位後重跑、完成醫師 vs AI 比較、取得 DICOM 影像與醫師確認的標註。"))
    concl = [("NTR 可以在術前估計", "5 年 NTR 16%；C ≈ 0.63、校準良好；肝功能與腫瘤負荷最重要"),
             ("移植效益可能集中在高 NTR 風險者", "高風險層移植的 5 年存活多 18 個百分點，但樣本小，待新資料確認"),
             ("要再進步，靠新資訊而非新演算法", "DICOM 影像、PIVKA-II、醫師確認的標註，以及一致的檢驗值")]
    for i, (ttl, body) in enumerate(concl):
        y = Y0 - 0.2 + i * 1.62
        text(s, M, y, 0.9, 0.9, f"{i + 1}", size=44, bold=True, color=C["teal_on_dark"], name=f"結論編號 {i + 1}")
        text(s, M + 0.85, y + 0.08, 6.25, 1.45, [{"runs": [(ttl, {"bold": True, "size": 19, "color": C["white"]})],
                                                 "after": 5},
                                                {"runs": [(body, {"size": 14, "color": C["light"]})]}],
             line_spacing=1.12, name=f"結論 {i + 1}")
    rx, rw = 7.85, W - M - 7.85
    box(s, rx, Y0 - 0.2, rw, YB - Y0 + 0.2, (T.TEXT_2, 0.12), radius=0.15, name="下一步底")
    text(s, rx + 0.35, Y0, rw - 0.7, 0.45, "下一步", size=18, bold=True, color=C["white"], name="下一步標題")
    nexts = [("確認資料編碼與假設", "李醫師確認後更新清理程式"), ("新資料到位後重跑", "從 01 依序重跑全部分析"),
             ("醫師方法 vs AI", "填入 doctor_score 即自動比較"), ("DICOM 影像與邊界標註", "MVI 邊緣特徵、肝臟分割")]
    lx = rx + 0.55
    ln = s.shapes.add_connector(1, I(lx), I(Y0 + 0.85), I(lx), I(Y0 + 0.85 + 3 * 1.02))
    ln.line.width = Pt(2)
    set_color(ln.line.color, (T.TEXT_2, 0.4))
    ln.name = "時間軸線"
    for i, (ttl, body) in enumerate(nexts):
        y = Y0 + 0.7 + i * 1.02
        box(s, lx - 0.15, y + 0.15, 0.3, 0.3, C["teal_on_dark"], radius=None, shape=MSO_SHAPE.OVAL,
            name=f"時間軸點 {i + 1}")
        text(s, lx + 0.35, y, rw - 1.2, 0.95, [{"runs": [(ttl, {"bold": True, "size": 15, "color": C["white"]})],
                                               "after": 2},
                                              {"runs": [(body, {"size": 12.5, "color": C["light"]})]}],
             name=f"下一步 {i + 1}")

    # ---------------------------------------------------------- 26 附錄：數字來源（final_report.md）
    D.section("附錄")
    s = D.content("附錄：數字來源與假設說明", "所有數字與圖表都由 analysis/ 內的程式從原始檔計算，重跑可得相同結果；以下內容不是由本資料計算",
                  notes=(
                      "這頁特別列出不是由本資料計算的內容，包括會議引用的數字、文獻門檻、我們選定的設定、資料編碼的判讀與替代結局。"
                      "其餘所有數字與圖表，都可以用 analysis 資料夾內的程式從原始 Excel 與 hcc_masks.zip 重現。"))
    rows = [["類別", "內容"],
            ["引用的數字", "準確率：醫師方法約 80%、AI 約 82%、團隊分割偵測率 0.86–0.89（12-01 會議摘要）；課程簡報中的文獻數字"],
            ["文獻或臨床慣例的門檻", "Milan 標準；Metroticket 2.0；ALBI 分級切點 −2.60 / −1.39；ICG R15 > 20%"],
            ["分析團隊選定的設定", "決策閾值 θ = 20%；主分析年代 2005–2018；P2 模型 ridge α = 100（在同一資料上選擇，校準略偏樂觀）"],
            ["資料編碼的判讀", "例如移植組 OS_code 1 = 存活、性別編碼、「x(切過)」= 補救性移植；若判讀有誤，相關結果會改變"],
            ["替代結局", "P3 用移植後死亡代替移植後復發；P4 用切除後 90 天內死亡代替肝衰竭"],
            ["示意文字", "決策地圖的 A／B／C 區域說明來自課程簡報第 13 頁的概念；圖中的點是真實病人"]]
    table(s, M, Y0, CW, [2.9, CW - 2.9], rows, size=12.5, row_h=0.56, name="數字來源表", left_cols=(0, 1))
    box(s, M, Y0 + 0.56 * 7 + 0.3, CW, YB - (Y0 + 0.56 * 7 + 0.3), C["panel"], radius=0.12, name="Metroticket 底")
    text(s, M + 0.3, Y0 + 0.56 * 7 + 0.3, CW - 0.6, YB - (Y0 + 0.56 * 7 + 0.3), [
        [("Metroticket 2.0 切點（Mazzaferro 等，Gastroenterology 2018）：", {"bold": True}),
         ("AFP < 200 → 最大徑（cm）＋顆數 ≤ 7；200–399 → ≤ 5；400–999 → ≤ 4；≥ 1000 不符合。經文獻回顧表格核對（PMC 37095775）。", {})]],
         size=12.5, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.12, name="Metroticket 切點")

    D.save(OUT)
    return OUT


if __name__ == "__main__":
    ASSET.mkdir(parents=True, exist_ok=True)
    ICON = make_icons()
    out = build()
    print(f"已輸出：{out.name}（{out.stat().st_size / 1e6:.1f} MB）")
