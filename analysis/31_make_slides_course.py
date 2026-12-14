"""
31_make_slides_course.py — 課程期末簡報（PowerPoint，16:9）。

章節依課程要求：Introduction、Related Works、Datasets、Methods、Results、Discussion & Conclusion。
影像是較早完成的工作，所以在各章都當作「第一階段」排在臨床分析（第二階段）之前。

內容來源
  圖：outputs/figures/01–17（17 張都直接使用分析程式輸出的原檔）。
  數字：outputs/*.md 各分析報告；每頁左下角註明來源。
  CT 影像：segmentation_slices/（15_export_seg_slices.py 產生）的真實切片與模型預測。
  文獻：20 篇書目逐篇核對（Europe PMC、PMC 全文或出版頁，2026-12-14），引用數字取自摘要或全文。

輸出：HCC_LR_vs_LT_課程簡報_<日期>.pptx（專案根目錄）
中間檔：outputs/slide_assets/course/
"""
import datetime as dt
import importlib.util
import sys
import uuid
from pathlib import Path

import numpy as np
from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_THEME_COLOR as T
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt
from scipy import ndimage as ndi

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "outputs" / "figures"
SEG = ROOT / "segmentation_slices"
ASSET = ROOT / "outputs" / "slide_assets" / "course"
OUT = ROOT / f"HCC_LR_vs_LT_課程簡報_{dt.date.today():%Y%m%d}.pptx"

# ---------------------------------------------------------------- 版面尺寸（英吋）
W, H = 13.333, 7.5
PANEL = 4.35                              # 側欄版：左側深色欄寬
MX = 0.5                                  # 左右邊界
SX, SW = 4.85, W - 4.85 - MX              # 側欄版：右側內容區 x 與寬
SY, SB = 0.55, 6.72                       # 側欄版：右側內容區上下緣
WW = W - 2 * MX                           # 寬版：內容寬
WY, WB = 1.8, 6.72                        # 寬版：內容區上下緣

THEME = {"name": "HCC 課程簡報", "major": "Cambria", "minor": "Microsoft JhengHei", "ea": "Microsoft JhengHei",
         "colors": {"dk1": "231F20", "lt1": "FFFFFF",
                    "dk2": "4A0E1B",      # 深酒紅：主色
                    "lt2": "F5F2F2",      # 極淺灰：表格重點列
                    "accent1": "257DE0",  # 切除 LR（與分析圖相同）
                    "accent2": "E4682A",  # 移植 LT（與分析圖相同）
                    "accent3": "1B8A5A",  # 綠：現有標註
                    "accent4": "A31F37",  # 緋紅：重點、NTR
                    "accent5": "756E70",  # 中性灰
                    "accent6": "F2B544",  # 琥珀：深色底上的重點
                    "hlink": "A31F37", "folHlink": "756E70"}}
C = {"tx": (T.TEXT_1, 0), "muted": (T.ACCENT_5, 0), "wine": (T.TEXT_2, 0), "white": (T.BACKGROUND_1, 0),
     "soft": (T.BACKGROUND_1, -0.14), "tint": (T.BACKGROUND_2, 0), "lr": (T.ACCENT_1, 0), "lt": (T.ACCENT_2, 0),
     "green": (T.ACCENT_3, 0), "red": (T.ACCENT_4, 0), "grey": (T.ACCENT_5, 0), "amber": (T.ACCENT_6, 0)}
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
GRID = RGBColor(0xE4, 0xDF, 0xE0)
DISPLAY = "+mj-lt"                        # 主題標題字型（Cambria）：章節名稱與大數字
GT_RGB, PRED_RGB = (0, 220, 110), (245, 115, 48)   # 與 outputs/figures 的疊圖相同


KINSOKU_START = "!),.:;?]}¢·–—’”•‥…‧′、。〉》」』】〕〞︶︸︺︼︾﹀﹂﹄﹐﹑﹒﹔﹕﹖﹗，．：；？！）｜｝％"
KINSOKU_END = "([{£¥‘“‵〈《「『【〔〝︵︷︹︻︽︿﹁﹃（｛"


def I(v: float) -> int:
    return int(Inches(v))


# ---------------------------------------------------------------- CT 素材（真實切片）
def load_slice(name: str):
    img = np.asarray(Image.open(SEG / "images" / f"{name}.jpg").convert("RGB"))
    gt = np.asarray(Image.open(SEG / "masks_existing" / f"{name}.png")) > 127
    pr = np.asarray(Image.open(SEG / "masks_segformer" / f"{name}.png")) > 127
    return img, gt, pr


def body_box(img: np.ndarray, pad: float = 0.02) -> tuple[int, int, int, int]:
    """身體範圍（去掉外圍黑邊與檢查床）。"""
    g = ndi.gaussian_filter(img.mean(2), 3) > 25
    lab, n = ndi.label(g)
    big = lab == (1 + int(np.argmax(ndi.sum(g, lab, range(1, n + 1)))))
    ys, xs = np.where(big)
    h, w = g.shape
    p = int(pad * max(h, w))
    return max(xs.min() - p, 0), max(ys.min() - p, 0), min(xs.max() + p, w), min(ys.max() + p, h)


def render(img, box_, size, contours=(), fills=(), width=4) -> Image.Image:
    """裁切、縮放到 size（寬, 高），再以輸出解析度畫輪廓，線寬才會一致。"""
    out = np.asarray(Image.fromarray(img).crop(box_).resize(size, Image.LANCZOS)).astype(float)

    def rs(m):
        a = Image.fromarray(m.astype(np.uint8) * 255).crop(box_).resize(size, Image.BILINEAR)
        return ndi.gaussian_filter(np.asarray(a).astype(float), 1.5) > 127
    for m, col, a in fills:
        mm = rs(m)
        out[mm] = out[mm] * (1 - a) + np.array(col) * a
    for m, col in contours:
        mm = rs(m)
        out[mm & ~ndi.binary_erosion(mm, iterations=width)] = col
    return Image.fromarray(out.clip(0, 255).astype(np.uint8))


def fit_aspect(b, aspect, shape):
    """把裁切框擴成指定寬高比（不超出影像時置中）。"""
    x0, y0, x1, y1 = b
    w, h = x1 - x0, y1 - y0
    if w / h < aspect:
        nw = h * aspect
        x0, x1 = x0 - (nw - w) / 2, x1 + (nw - w) / 2
    else:
        nh = w / aspect
        y0, y1 = y0 - (nh - h) / 2, y1 + (nh - h) / 2
    return tuple(int(round(v)) for v in (x0, y0, x1, y1))


def make_assets() -> dict:
    ASSET.mkdir(parents=True, exist_ok=True)
    out = {}
    # 封面：切片 24-5 與 SegFormer 交叉驗證預測
    img, gt, pr = load_slice("P024_24-5")
    x0, y0, x1, y1 = body_box(img, 0.0)
    asp = (W - 7.35) / H
    cw = int((y1 - y0) * asp)
    cx = int(x0 + (x1 - x0) * 0.40)
    b = (cx - cw // 2, y0, cx - cw // 2 + cw, y1)
    out["hero"] = ASSET / "hero_24-5.jpg"
    render(img, b, (1196, 1500), contours=[(pr, (242, 181, 68))], width=6).save(out["hero"], quality=93)
    # 資料：病人 79 的六張影像與現有標註
    for k in range(1, 7):
        img, gt, pr = load_slice(f"P079_79-{k}")
        b = fit_aspect(body_box(img), 1.22, img.shape)
        out[f"ph{k}"] = ASSET / f"phase_79-{k}.jpg"
        render(img, b, (732, 600), contours=[(gt, GT_RGB)], width=5).save(out[f"ph{k}"], quality=92)
    # 方法：切片 05-6 的處理步驟
    spec = importlib.util.spec_from_file_location("segprep", ROOT / "analysis" / "11_seg_prepare.py")
    prep = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prep)
    img, gt, pr = load_slice("P005_05-6")
    clean = np.repeat(prep.remove_color_marks(img)[0][..., None], 3, 2)
    full = fit_aspect(body_box(clean), 1.22, img.shape)
    out["m1"], out["m2"], out["m3"], out["m4"] = [ASSET / f"method_{i}.jpg" for i in range(1, 5)]
    render(img, full, (976, 800)).save(out["m1"], quality=93)
    render(clean, full, (976, 800)).save(out["m2"], quality=93)
    render(clean, full, (976, 800), contours=[(pr, PRED_RGB)], width=5).save(out["m3"], quality=93)
    s = max(img.shape[:2]) / 512                 # 512 空間的 2–10 像素環換回原始解析度
    ring = ndi.distance_transform_edt(~pr)
    ring = (ring > 2 * s) & (ring <= 10 * s)
    ys, xs = np.where(pr)
    c = ((xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2)
    r = max(np.ptp(xs), np.ptp(ys)) * 1.35
    z = fit_aspect((c[0] - r, c[1] - r * 0.82, c[0] + r, c[1] + r * 0.82), 1.22, img.shape)
    render(clean, z, (976, 800), contours=[(pr, PRED_RGB)], fills=[(ring, (242, 181, 68), 0.38)], width=6).save(
        out["m4"], quality=93)
    return out


# ---------------------------------------------------------------- 主題與版面配置
def apply_theme(prs) -> None:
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
    for which, latin in (("a:majorFont", THEME["major"]), ("a:minorFont", THEME["minor"])):
        f = fs.find(which, ns)
        f.find("a:latin", ns).set("typeface", latin)
        f.find("a:ea", ns).set("typeface", THEME["ea"])
        for sf in f.findall("a:font", ns):
            if sf.get("script") in ("Hant", "Hans"):
                sf.set("typeface", THEME["ea"])
    for es in root.findall(".//a:effectStyleLst/a:effectStyle", ns):   # 全部形狀預設無陰影
        for c in list(es):
            es.remove(c)
        etree.SubElement(es, f"{{{A_NS}}}effectLst")
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def lst_style(size, color, bold=False, italic=False, algn="l", lum=None, latin="+mn-lt", after=0, line=None) -> str:
    mod = f'<a:lumMod val="{lum}"/>' if lum else ""
    ln = f'<a:lnSpc><a:spcPct val="{line}"/></a:lnSpc>' if line else ""
    lv = ""
    for n in range(1, 6):
        lv += (f'<a:lvl{n}pPr marL="0" indent="0" algn="{algn}">{ln}<a:spcBef><a:spcPts val="0"/></a:spcBef>'
               f'<a:spcAft><a:spcPts val="{after * 100}"/></a:spcAft><a:buNone/>'
               f'<a:defRPr sz="{int(size * 100)}" b="{int(bold)}" i="{int(italic)}"><a:solidFill><a:schemeClr val="{color}">{mod}'
               f'</a:schemeClr></a:solidFill><a:latin typeface="{latin}"/><a:ea typeface="+mn-ea"/></a:defRPr></a:lvl{n}pPr>')
    return f'<a:lstStyle xmlns:a="{A_NS}">{lv}</a:lstStyle>'


def set_ph(ph, x, y, w, h, style: str, anchor="t") -> None:
    ph.left, ph.top, ph.width, ph.height = I(x), I(y), I(w), I(h)
    tx = ph._element.txBody
    bp = tx.find(qn("a:bodyPr"))
    for c in list(bp):
        bp.remove(c)
    for k, v in (("lIns", "0"), ("rIns", "0"), ("tIns", "0"), ("bIns", "0"), ("anchor", anchor)):
        bp.set(k, v)
    etree.SubElement(bp, qn("a:normAutofit"))
    old = tx.find(qn("a:lstStyle"))
    new = etree.fromstring(style)
    if old is not None:
        tx.replace(old, new)
    else:
        bp.addnext(new)


def add_text_ph(layout, idx: int, name: str, prompt: str, x, y, w, h, style: str, anchor="t") -> None:
    """在版面配置上新增一個文字 placeholder（章節名稱、來源）。"""
    tree = layout._element.cSld.spTree
    nid = max(int(e.get("id")) for e in tree.iter(qn("p:cNvPr"))) + 1
    sp = etree.fromstring(
        f'<p:sp xmlns:p="{P_NS}" xmlns:a="{A_NS}"><p:nvSpPr><p:cNvPr id="{nid}" name="{name}"/>'
        f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" sz="quarter" idx="{idx}"/></p:nvPr></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{I(x)}" y="{I(y)}"/><a:ext cx="{I(w)}" cy="{I(h)}"/></a:xfrm></p:spPr>'
        f'<p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:normAutofit/></a:bodyPr>{style}'
        f'<a:p><a:r><a:rPr lang="zh-TW"/><a:t>{prompt}</a:t></a:r></a:p></p:txBody></p:sp>')
    tree.append(sp)


def add_layout_rect(layout, x, y, w, h, color: str, name: str) -> None:
    """版面配置上的底色區塊，放在最底層。"""
    tree = layout._element.cSld.spTree
    nid = max(int(e.get("id")) for e in tree.iter(qn("p:cNvPr"))) + 1
    sp = etree.fromstring(
        f'<p:sp xmlns:p="{P_NS}" xmlns:a="{A_NS}"><p:nvSpPr><p:cNvPr id="{nid}" name="{name}"/><p:cNvSpPr/><p:nvPr userDrawn="1"/>'
        f'</p:nvSpPr><p:spPr><a:xfrm><a:off x="{I(x)}" y="{I(y)}"/><a:ext cx="{I(w)}" cy="{I(h)}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:schemeClr val="{color}"/></a:solidFill><a:ln><a:noFill/></a:ln>'
        f'</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="zh-TW"/></a:p></p:txBody></p:sp>')
    tree.insert(2, sp)


def setup_layouts(prs) -> dict:
    prs.slide_width, prs.slide_height = I(W), I(H)
    for shp in prs.slide_master.shapes:
        if shp.left is not None:
            shp.left, shp.width = int(shp.left * W / 10), int(shp.width * W / 10)
    L = {"dark": prs.slide_layouts[0], "side": prs.slide_layouts[1], "close": prs.slide_layouts[2], "wide": prs.slide_layouts[5]}
    for lay in list(prs.slide_layouts):
        if lay not in L.values():
            prs.slide_layouts.remove(lay)
    for k, nm in (("dark", "深色（封面）"), ("close", "深色（結論）"), ("side", "側欄：左結論、右圖"), ("wide", "寬版：標題在上")):
        L[k]._element.cSld.set("name", nm)
    src = lst_style(10, "accent5")
    num = lst_style(10, "accent5", algn="r")
    lab = {"side": lst_style(17, "accent6", italic=True, latin="+mj-lt"),
           "wide": lst_style(17, "accent4", italic=True, latin="+mj-lt")}

    def strip(lay, keep):
        for ph in list(lay.placeholders):
            if ph.placeholder_format.type not in keep:
                ph._element.getparent().remove(ph._element)

    # 側欄版
    s = L["side"]
    strip(s, (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.OBJECT, PP_PLACEHOLDER.SLIDE_NUMBER))
    for ph in s.placeholders:
        t = ph.placeholder_format.type
        if t == PP_PLACEHOLDER.TITLE:
            set_ph(ph, MX, 1.02, PANEL - 2 * MX + 0.08, 2.15, lst_style(28, "bg1", bold=True, line=108000))
        elif t == PP_PLACEHOLDER.OBJECT:
            set_ph(ph, MX, 3.0, PANEL - 2 * MX + 0.08, 3.9, lst_style(15.5, "bg1", lum=90000, after=8, line=112000))
        else:
            set_ph(ph, W - MX - 0.8, 6.96, 0.8, 0.28, num, "ctr")
    add_text_ph(s, 13, "章節", "章節名稱", MX, 0.5, PANEL - 2 * MX + 0.08, 0.36, lab["side"], "ctr")
    add_text_ph(s, 15, "來源", "來源", SX, 6.96, SW - 1.0, 0.28, src, "ctr")
    add_layout_rect(s, 0, 0, PANEL, H, "tx2", "側欄底色")

    # 寬版
    w = L["wide"]
    strip(w, (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.SLIDE_NUMBER))
    for ph in w.placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.TITLE:
            set_ph(ph, MX, 0.86, WW, 0.68, lst_style(30, "tx1", bold=True), "ctr")
        else:
            set_ph(ph, W - MX - 0.8, 6.96, 0.8, 0.28, num, "ctr")
    add_text_ph(w, 13, "章節", "章節名稱", MX, 0.46, WW, 0.36, lab["wide"], "ctr")
    add_text_ph(w, 15, "來源", "來源", MX, 6.96, WW - 1.0, 0.28, src, "ctr")

    # 深色：結論
    c = L["close"]
    strip(c, (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.SLIDE_NUMBER))
    c.background.fill.solid()
    c.background.fill.fore_color.theme_color = T.TEXT_2
    for ph in c.placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.TITLE:
            set_ph(ph, MX + 0.15, 0.92, WW - 0.15, 0.7, lst_style(34, "bg1", bold=True), "ctr")
        else:
            set_ph(ph, W - MX - 0.8, 6.96, 0.8, 0.28, lst_style(10, "bg1", lum=78000, algn="r"), "ctr")
    add_text_ph(c, 13, "章節", "章節名稱", MX + 0.15, 0.5, WW, 0.36, lab["side"], "ctr")

    # 深色：封面
    d = L["dark"]
    strip(d, (PP_PLACEHOLDER.CENTER_TITLE, PP_PLACEHOLDER.SUBTITLE))
    d.background.fill.solid()
    d.background.fill.fore_color.theme_color = T.TEXT_2
    for ph in d.placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.CENTER_TITLE:
            set_ph(ph, MX + 0.15, 1.55, 6.35, 2.2, lst_style(38, "bg1", bold=True, line=112000), "b")
        else:
            set_ph(ph, MX + 0.15, 3.98, 6.1, 1.0, lst_style(17, "bg1", lum=88000, line=112000))
    return L


# ---------------------------------------------------------------- 文字與形狀
def set_color(cf, c) -> None:
    cf.theme_color = c[0]
    if c[1]:
        cf.brightness = c[1]


def add_bullet(p, color, mar=0.2) -> None:
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(I(mar)))
    pPr.set("indent", str(-I(mar)))
    name = {T.ACCENT_1: "accent1", T.ACCENT_2: "accent2", T.ACCENT_3: "accent3", T.ACCENT_4: "accent4",
            T.ACCENT_5: "accent5", T.ACCENT_6: "accent6", T.TEXT_1: "tx1"}[color[0]]
    etree.SubElement(etree.SubElement(pPr, qn("a:buClr")), qn("a:schemeClr"), val=name)
    etree.SubElement(pPr, qn("a:buFont"), typeface="Arial")
    etree.SubElement(pPr, qn("a:buChar"), char="•")


def fill_text(tf, paras, size=None, color=None, bold=None, align=None, line=None) -> None:
    """paras：字串、(文字, 選項)、[run, run…]、或 {"runs": […], 段落選項}。未指定的屬性沿用 placeholder／主題。"""
    if isinstance(paras, (str, tuple)):
        paras = [paras]
    for i, spec in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if not isinstance(spec, dict):
            spec = {"runs": spec if isinstance(spec, list) else [spec]}
        al = spec.get("align", align)
        if al is not None:
            p.alignment = al
        ls = spec.get("line", line)
        if ls:
            p.line_spacing = ls
        if "after" in spec:
            p.space_after = Pt(spec["after"])
        if "before" in spec:
            p.space_before = Pt(spec["before"])
        if spec.get("bullet"):
            add_bullet(p, spec["bullet"])
        if spec.get("hang"):
            p._p.get_or_add_pPr().set("marL", str(I(spec["hang"])))
            p._p.get_or_add_pPr().set("indent", str(-I(spec["hang"])))
        for item in spec["runs"]:
            txt, o = (item, {}) if isinstance(item, str) else item
            r = p.add_run()
            r.text = txt
            g = lambda k, d: o.get(k, spec.get(k, d))     # noqa: E731
            if g("size", size):
                r.font.size = Pt(g("size", size))
            if g("bold", bold) is not None:
                r.font.bold = g("bold", bold)
            if g("italic", None) is not None:
                r.font.italic = g("italic", None)
            if g("color", color):
                set_color(r.font.color, g("color", color))
            if g("face", None):
                r.font.name = g("face", None)


def text(slide, x, y, w, h, paras, size=15, color=C["tx"], bold=None, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
         line=None, name=None):
    tb = slide.shapes.add_textbox(I(x), I(y), I(w), I(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    fill_text(tf, paras, size, color, bold, align, line)
    if name:
        tb.name = name
    return tb


def node(slide, x, y, w, h, paras, fill=None, line_color=C["grey"], size=14, color=C["tx"], bold=None, name=None,
         align=PP_ALIGN.CENTER, lw=1.25, margin=0.08):
    """流程圖的方塊（直角、細框）。"""
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, I(x), I(y), I(w), I(h))
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        set_color(s.fill.fore_color, fill)
    if line_color is None:
        s.line.fill.background()
    else:
        s.line.width = Pt(lw)
        set_color(s.line.color, line_color)
    tf = s.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.margin_left = tf.margin_right = I(margin)
    tf.margin_top = tf.margin_bottom = I(0.03)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    fill_text(tf, paras, size, color, bold, align)
    if name:
        s.name = name
    return s


def arrow(slide, a, b, ia=3, ib=1, color=C["grey"], elbow=False, lw=1.5, name=None):
    """連接兩個方塊的箭頭（0 上、1 左、2 下、3 右）。"""
    c = slide.shapes.add_connector(MSO_CONNECTOR.ELBOW if elbow else MSO_CONNECTOR.STRAIGHT, 0, 0, 0, 0)
    c.begin_connect(a, ia)
    c.end_connect(b, ib)
    c.line.width = Pt(lw)
    set_color(c.line.color, color)
    etree.SubElement(c.line._get_or_add_ln(), qn("a:tailEnd"), type="triangle", w="med", len="med")
    c.name = name or "箭頭"
    return c


def rule(slide, x, y, w, color=C["grey"], lw=0.75, name="分隔線"):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, I(x), I(y), I(x + w), I(y))
    c.line.width = Pt(lw)
    set_color(c.line.color, color)
    c.name = name
    return c


def img_ratio(path) -> float:
    w, h = Image.open(path).size
    return w / h


def picture(slide, path, x, y, w=None, h=None, name="", descr=""):
    pic = slide.shapes.add_picture(str(path), I(x), I(y), I(w) if w else None, I(h) if h else None)
    pic.name = name or Path(path).stem
    pic._element.nvPicPr.cNvPr.set("descr", descr)
    return pic


def fig_in(slide, num: str, x, y, w, h, descr, valign="top"):
    """把輸出圖等比放進 (x, y, w, h)；回傳實際位置 (x, y, w, h)。"""
    path = next(FIG.glob(f"{num}_*.png"))
    r = img_ratio(path)
    fw, fh = (w, w / r) if w / r <= h else (h * r, h)
    fx = x + (w - fw) / 2
    fy = y if valign == "top" else y + (h - fh) / 2
    picture(slide, path, fx, fy, w=fw, h=fh, name=f"圖 {num}", descr=descr)
    return fx, fy, fw, fh


def fig_pair(slide, a, b, y, max_h, gap=0.45):
    """兩張輸出圖並排、等高；回傳各自的 x、寬與共同高度。a、b 為 (編號, 說明)。"""
    paths = [next(FIG.glob(f"{n}_*.png")) for n, _ in (a, b)]
    rs = [img_ratio(p) for p in paths]
    h = min(max_h, (WW - gap) / sum(rs))
    x = MX + (WW - gap - h * sum(rs)) / 2
    pos = []
    for (n, d), p, r in zip((a, b), paths, rs):
        picture(slide, p, x, y, h=h, name=f"圖 {n}", descr=d)
        pos.append((x, r * h))
        x += r * h + gap
    return pos, h


# ---------------------------------------------------------------- 表格（三線表）與圖表
def _border(tcPr, side: str, width: float, color: str | None) -> None:
    ln = etree.SubElement(tcPr, qn(f"a:{side}"), w=str(int(width * 12700)), cap="flat", cmpd="sng", algn="ctr")
    if color is None:
        etree.SubElement(ln, qn("a:noFill"))
    else:
        light = color == "rule"
        sc = etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:schemeClr"), val="accent5" if light else color)
        if light:
            etree.SubElement(sc, qn("a:lumMod"), val="40000")
            etree.SubElement(sc, qn("a:lumOff"), val="60000")
        etree.SubElement(ln, qn("a:prstDash"), val="solid")


def table(slide, x, y, col_w, rows, row_h=0.42, size=14, head_size=None, aligns=None, hi_rows=(), colors=None,
          head_colors=None, bold_cols=(), name="表格", row_hs=None, rules=True, pad=0.08):
    """三線表：上下粗線、表頭下細線，列間可加淡線。rows 的儲存格可用字串或 fill_text 的段落格式。"""
    n, m = len(rows), len(col_w)
    hs = row_hs or [row_h] * n
    gf = slide.shapes.add_table(n, m, I(x), I(y), I(sum(col_w)), I(sum(hs)))
    gf.name = name
    tb = gf.table
    tblPr = tb._tbl.tblPr
    tblPr.set("firstRow", "1")
    tblPr.set("bandRow", "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is None:
        sid = etree.SubElement(tblPr, qn("a:tableStyleId"))
    sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
    aligns = aligns or ["l"] + ["c"] * (m - 1)
    amap = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}
    for j, cw in enumerate(col_w):
        tb.columns[j].width = I(cw)
    for i in range(n):
        tb.rows[i].height = I(hs[i])
        for j in range(m):
            cell = tb.cell(i, j)
            tcPr = cell._tc.get_or_add_tcPr()
            _border(tcPr, "lnL", 0, None)
            _border(tcPr, "lnR", 0, None)
            if i == 0:
                _border(tcPr, "lnT", 1.75, "tx1")
                _border(tcPr, "lnB", 1.0, "tx1")
            else:
                _border(tcPr, "lnT", 1.0 if i == 1 else (0.5 if rules else 0), "tx1" if i == 1 else ("rule" if rules else None))
                _border(tcPr, "lnB", 1.75 if i == n - 1 else (0.5 if rules else 0),
                        "tx1" if i == n - 1 else ("rule" if rules else None))
            if i in hi_rows:
                cell.fill.solid()
                set_color(cell.fill.fore_color, C["tint"])
            else:
                cell.fill.background()
            cell.margin_left = I(pad if j else 0.04)
            cell.margin_right = I(pad)
            cell.margin_top = cell.margin_bottom = I(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            col = C["muted"] if i == 0 else C["tx"]
            if i == 0 and head_colors and j in head_colors:
                col = head_colors[j]
            if colors and (i, j) in colors:
                col = colors[(i, j)]
            fill_text(cell.text_frame, rows[i][j], size=(head_size or size - 1) if i == 0 else size, color=col,
                      bold=True if (i == 0 or j in bold_cols or i in hi_rows) else None, align=amap[aligns[j]])
    return tb


def chart(slide, kind, x, y, w, h, cats, series, fmt="0%", vmin=None, vmax=None, gap=60, overlap=-8, size=12,
          label_size=12, name="圖表", legend=True, series_fmt=None, point_colors=None, value_axis=True, grid=True,
          low_labels=False):
    cd = CategoryChartData()
    cd.categories = cats
    for nm, vals, _ in series:
        cd.add_series(nm, vals)
    gf = slide.shapes.add_chart(kind, I(x), I(y), I(w), I(h), cd)
    gf.name = name
    gf._element.nvGraphicFramePr.cNvPr.set("descr", f"{name}：" + "、".join(str(c) for c in cats))
    ch = gf.chart
    ch.font.size = Pt(size)
    set_color(ch.font.color, C["muted"])
    dr = ch._chartSpace.find(qn("c:txPr")).find(".//" + qn("a:defRPr"))
    etree.SubElement(dr, qn("a:latin"), typeface="+mn-lt")
    etree.SubElement(dr, qn("a:ea"), typeface="+mn-ea")
    ch.has_title = False
    ch.has_legend = legend and len(series) > 1
    if ch.has_legend:
        ch.legend.position = XL_LEGEND_POSITION.TOP
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(size)
    va, ca = ch.value_axis, ch.category_axis
    va.has_major_gridlines = grid
    if grid:
        va.major_gridlines.format.line.color.rgb = GRID
        va.major_gridlines.format.line.width = Pt(0.75)
    va.format.line.fill.background()
    va.major_tick_mark = ca.major_tick_mark = XL_TICK_MARK.NONE
    va.tick_labels.number_format = fmt
    va.tick_labels.number_format_is_linked = False
    va.visible = value_axis
    if vmin is not None:
        va.minimum_scale = vmin
    if vmax is not None:
        va.maximum_scale = vmax
    ca.has_major_gridlines = False
    set_color(ca.format.line.color, (T.ACCENT_5, 0.4))
    if low_labels:
        ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    pl = ch.plots[0]
    pl.gap_width = gap
    pl.overlap = overlap if len(series) > 1 else 0
    for i, (nm, vals, col) in enumerate(series):
        s = pl.series[i]
        s.format.fill.solid()
        set_color(s.format.fill.fore_color, col)
        s.invert_if_negative = False
        if point_colors and i == 0:
            for j, pc in enumerate(point_colors):
                s.points[j].format.fill.solid()
                set_color(s.points[j].format.fill.fore_color, pc)
        dl = s.data_labels
        dl.show_value = True
        dl.number_format = (series_fmt or {}).get(nm, fmt)
        dl.number_format_is_linked = False
        dl.position = XL_LABEL_POSITION.OUTSIDE_END
        dl.font.size = Pt(label_size)
        dl.font.bold = True
        set_color(dl.font.color, C["tx"])
    return ch


# ---------------------------------------------------------------- 投影片框架
class Deck:
    def __init__(self):
        self.prs = Presentation()
        apply_theme(self.prs)
        self.lay = setup_layouts(self.prs)
        self.sections: list[tuple[str, int]] = []
        self.cur = ""
        p = self.prs.core_properties
        p.title = "可切除也可移植的肝癌：先切除，還是直接移植？"
        p.subject = "課程期末簡報：HCC 切除 vs 移植"
        p.author = p.last_modified_by = "HCC LR vs LT 專題"
        p.keywords = "HCC; liver resection; liver transplantation; segmentation; competing risk"

    def section(self, name: str) -> None:
        self.cur = name
        self.sections.append((name, len(self.prs.slides)))

    def _common(self, s, title, src, stage, notes):
        s.shapes.title.text = title
        for ph in list(s.placeholders):
            idx = ph.placeholder_format.idx
            if idx == 13:
                runs = [self.cur]
                if stage:
                    runs.append((f"　{stage}", {"size": 12.5, "italic": False, "face": "+mn-lt"}))
                fill_text(ph.text_frame, [runs])
            elif idx == 15:
                if src:
                    fill_text(ph.text_frame, f"來源：{src}")
                else:
                    ph._element.getparent().remove(ph._element)
        self._number(s)
        s.notes_slide.notes_text_frame.text = notes

    def _number(self, s) -> None:
        nxt = max(int(e.get("id")) for e in s.shapes._spTree.iter(qn("p:cNvPr"))) + 1
        for ph in s.slide_layout.placeholders:
            if ph.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER:
                s.shapes._spTree.append(etree.fromstring(
                    f'<p:sp xmlns:p="{P_NS}" xmlns:a="{A_NS}"><p:nvSpPr><p:cNvPr id="{nxt}" name="頁碼"/>'
                    f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldNum" sz="quarter" '
                    f'idx="{ph.placeholder_format.idx}"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p>'
                    f'<a:fld id="{{{str(uuid.uuid4()).upper()}}}" type="slidenum"><a:rPr lang="en-US"/><a:t>{len(self.prs.slides)}</a:t>'
                    f'</a:fld></a:p></p:txBody></p:sp>'))

    def side(self, title, body, notes, src=None, stage=None):
        s = self.prs.slides.add_slide(self.lay["side"])
        self._common(s, title, src, stage, notes)
        fill_text(s.placeholders[1].text_frame, body)
        return s

    def wide(self, title, notes, src=None, stage=None):
        s = self.prs.slides.add_slide(self.lay["wide"])
        self._common(s, title, src, stage, notes)
        return s

    def save(self, path: Path) -> None:
        pres = self.prs.part._element
        # 中文避頭尾：標點不會落在行首，左括號不會落在行尾
        k = etree.Element(qn("p:kinsoku"), lang="zh-TW", invalStChars=KINSOKU_START, invalEndChars=KINSOKU_END)
        pres.find(qn("p:defaultTextStyle")).addprevious(k)
        for sl_ in self.prs.slides:
            for part in (sl_, sl_.notes_slide):
                for r in list(part._element.iter(qn("a:r"), qn("a:br"))):    # 沒有 rPr 的文字也要標語言，避頭尾才會生效
                    if r.find(qn("a:rPr")) is None:
                        r.insert(0, etree.Element(qn("a:rPr")))
                for tag in ("a:rPr", "a:endParaRPr"):
                    for e in part._element.iter(qn(tag)):
                        e.set("lang", "zh-TW")
                        e.set("altLang", "en-US")
        ids = [e.get("id") for e in pres.find(qn("p:sldIdLst"))]
        P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
        ext_lst = pres.find(qn("p:extLst"))
        if ext_lst is None:
            ext_lst = etree.SubElement(pres, qn("p:extLst"))
        ext = etree.SubElement(ext_lst, qn("p:ext"), uri="{521415D9-36F7-43E2-AB2F-B90AF26B5E84}")
        sl = etree.SubElement(ext, f"{{{P14}}}sectionLst", nsmap={"p14": P14})
        for (nm, a), (_, b) in zip(self.sections, self.sections[1:] + [("", len(ids))]):
            sec = etree.SubElement(sl, f"{{{P14}}}section", name=nm, id="{" + str(uuid.uuid4()).upper() + "}")
            lst = etree.SubElement(sec, f"{{{P14}}}sldIdLst")
            for i in ids[a:b]:
                etree.SubElement(lst, f"{{{P14}}}sldId", id=i)
        self.prs.save(path)


def stat(num: str, cap: str, size=50):
    """側欄的大數字＋說明（兩段）。"""
    return [{"runs": [(num, {"size": size, "face": DISPLAY, "color": C["amber"], "bold": True})], "after": 0, "line": 0.95},
            {"runs": [(cap, {"size": 14})], "after": 12}]


S1, S2 = "第一階段・影像", "第二階段・臨床"


# ================================================================ 內容
def build(A: dict) -> Path:
    D = Deck()
    num = lambda t, size, color=C["wine"]: (t, {"size": size, "face": DISPLAY, "bold": True, "color": color})  # noqa: E731

    # ------------------------------------------------------------ 封面
    D.section("封面")
    s = D.prs.slides.add_slide(D.lay["dark"])
    s.shapes.title.text = "可切除也可移植的肝癌：\v先切除，還是直接移植？"
    s.placeholders[1].text = "從 CT 影像的腫瘤分割，\v到「不可移植復發」的術前風險預測"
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
        "專題分兩個階段。比較早做的是影像：讓模型自動在 CT 上找到腫瘤；之後做的是臨床資料：在手術前預測誰切除後會復發到不能移植。"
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
                   "第二階段是臨床資料，人數多很多：先在切除病人身上學會預測 NTR，再依風險把病人分層，比較切除和移植的存活，最後寫成決策規則。"
                   "後面每一章都照這個順序，先影像、後臨床。"))
    lanes = [
        (2.1, "1", "影像", "較早完成", [["CT 截圖", "175 位病人"], ["自動圈出", "腫瘤"], ["從腫瘤外觀", "預測 MVI"]],
         ["問題一", "模型能不能自動找到腫瘤，並在術前看出微血管侵犯（MVI）？"]),
        (4.7, "2", "臨床", "接著進行", [["術前臨床資料", ("切除 1,479、移植 76", {"size": 14})], ["預測切除後的", "NTR 風險"], ["依風險分層", "比較切除與移植"],
                                        ["寫成", "決策規則"]],
         ["問題二、三", "術前能不能預測誰會 NTR？風險高的人，移植是不是比較好？"])]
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
        {"runs": ["血小板、白血球、NLR、INR"], "bullet": C["amber"], "after": 4},
        {"runs": ["切除組另有 ICG、AST、ALT"], "bullet": C["amber"], "after": 12},
        ("切除組追蹤中位數 98 個月", {"size": 14})], stage=S2,
        src="outputs/eda_summary.md、cleaning_log_lt.md、lr_vs_lt.md",
        notes=(
            "臨床資料分兩組。切除組 2,539 人，來自兩個年代的資料來源，篩到術前符合 Milan 標準的 1,603 人。"
            "扣掉 5 位存活時間或復發狀態有問題的人，剩 1,598 人，用來預測任何復發，我們叫 P1。"
            "再扣掉 119 位知道有復發、但不知道有沒有超出 Milan 的人，剩 1,479 人，用來預測 NTR，叫 P2，這是主要分析。"
            "移植組 162 人，有完整腫瘤資料又符合 Milan 的是 76 人。為了公平比較，主分析只取和切除組年代重疊的 45 人。"
            "所有模型只用手術前就知道的變項，這是和臨床團隊開會時定下的原則。"))
    for x, ttl, col, rows, gaps in [
        (SX, "切除組　2000–2018 年", C["lr"],
         [("2,539 人", "全部切除病人"), ("1,603 人", "術前符合 Milan"), ("1,598 人", "P1：任何復發"), ("1,479 人", "P2：不可移植復發")],
         [["超出 Milan 901", "無法判斷 35"], ["存活時間無效 3", "復發狀態缺值 2"], ["復發型態不明 119"]]),
        (SX + 4.23, "移植組　2005–2024 年", C["lt"],
         [("162 人", "全部移植病人"), ("120 人", "腫瘤資料完整"), ("76 人", "術前符合 Milan"), ("45 人", "與切除組年代重疊")],
         [["腫瘤資料不明 42"], ["超出 Milan 44"], ["手術年代不重疊 31"]])]:
        text(s, x, 0.55, 3.75, 0.4, ttl, size=17, bold=True, color=col, name=ttl)
        prev = None
        for i, (n, cap) in enumerate(rows):
            last = i == 3
            b = node(s, x, 1.1 + i * 1.5, 3.75, 0.82,
                     [[(n + "　", {"size": 20, "face": DISPLAY, "bold": True}), (cap, {"size": 15})]],
                     fill=col if last else None, line_color=None if last else C["grey"], color=C["white"] if last else C["tx"])
            if prev is not None:
                arrow(s, prev, b, ia=2, ib=0)
                text(s, x + 2.05, 1.1 + (i - 1) * 1.5 + 0.82, 1.75, 0.68, gaps[i - 1], size=12,
                     color=C["muted"], anchor=MSO_ANCHOR.MIDDLE, name="排除")
            prev = b

    s = D.side("兩組病人\v本來就不同，\v不能直接比存活", [
        "移植病人的肝功能比較差、血小板比較低，腫瘤反而比較小。",
        "直接比存活，比到的可能是病人的差異，不是治療的差異。",
        {"runs": [("2005–2018 年手術的病人。標準化差大於 0.1 就算不平衡，以補值後的資料計算。", {"size": 13})], "before": 10}], stage=S2,
        src="outputs/lr_vs_lt.md（2005–2018 年手術的病人）",
        notes=(
            "這張表是為什麼不能直接比較兩組存活的原因。醫師本來就會把肝功能差的病人送去移植，所以移植組的 ALBI 分數比較差，"
            "血小板只有切除組的六成左右，Child-Pugh 6 分以上的比例是三倍。腫瘤大小剛好相反，移植組比較小。"
            "標準化差是把兩組平均的差距除以標準差，超過 0.1 通常就認為不平衡。這裡大部分都遠超過 0.1，"
            "所以後面一定要先校正，才能比較治療效果。"))
    table(s, SX, 0.62, [3.35, 1.6, 1.6, 1.43], [
        ["術前條件", "切除 1,354 人", "移植 45 人", "標準化差"],
        ["ALBI 分數（越高肝功能越差）", "−2.89", "−2.56", "0.89"],
        ["血小板（10⁹/L）", "170", "99", "0.77"],
        ["最大腫瘤徑（cm）", "2.9", "2.2", "0.68"],
        ["Child-Pugh ≥ 6 分", "8%", "24%", "0.54"],
        ["多顆腫瘤", "5%", "22%", "0.50"],
        ["年齡（歲）", "59.8", "56.3", "0.36"],
        ["男性", "78%", "89%", "0.30"],
        ["AFP（log10）", "1.44", "1.30", "0.14"]],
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
        {"runs": ["時間外驗證：2000–2012 年訓練，2013–2018 年 650 人測試"], "bullet": C["amber"]}], stage=S2,
        src="outputs/p2_competing.md，analysis/05_p2_competing.py",
        notes=(
            "第二階段的核心是預測 NTR。切除之後，第一個發生的事件只會是三種之一：NTR、可移植復發，或沒有復發就死亡。"
            "這叫競爭風險。如果只看 NTR，把其他兩種當成還在追蹤，算出來的 NTR 機率會偏高。"
            "所以我們對三種事件各建一個 Cox 模型，再合起來算：每個時間點，還沒發生任何事件的機率，乘上當下發生 NTR 的風險，一路加到五年。"
            "模型有三個版本。M0 只用腫瘤大小、顆數和 AFP，是最簡單的對照。M1 用全部 17 個變項。"
            "MT 拿掉移植組沒有的 ICG、AST、ALT，這樣才能替移植病人估計：如果當初選擇切除，NTR 風險是多少。"
            "驗證除了交叉驗證，也用較早年代訓練、較新年代測試，模擬真的用在未來病人身上。"))
    st = node(s, SX, 1.21, 1.6, 1.0, ["切除後的", "第一個事件"], fill=C["wine"], line_color=None, color=C["white"], bold=True, size=15)
    for k, (nm, n, col) in enumerate([("不可移植復發（NTR）", "252 人", C["red"]), ("可移植復發（Milan 內）", "571 人", C["grey"]),
                                      ("沒有復發就死亡", "84 人", C["grey"])]):
        b = node(s, SX + 2.45, 0.6 + k * 0.8, 3.35, 0.62, nm, line_color=col, size=15.5, bold=(k == 0), lw=2.25 if k == 0 else 1.25)
        arrow(s, st, b, elbow=True)
        text(s, SX + 6.0, 0.6 + k * 0.8, 1.9, 0.62, [[num(n, 20, C["red"] if k == 0 else C["tx"])]], anchor=MSO_ANCHOR.MIDDLE, name=nm)
    node(s, SX, 3.2, SW, 1.0, [
        {"runs": [("5 年 NTR 機率 ＝ Σ", {"bold": True, "size": 17}), ("（還沒有任何事件的機率 × 當下發生 NTR 的風險）", {"size": 16})], "after": 3},
        ("三個 cause-specific Cox 模型（ridge 正則化）合起來計算", {"size": 13, "color": C["muted"]})],
        fill=C["tint"], line_color=None, name="公式")
    table(s, SX, 4.45, [1.0, 4.0, 2.98], [
        ["模型", "使用的術前變項", "用途"],
        ["M0", "腫瘤大小、顆數、AFP", "最簡單的對照"],
        ["MT", "14 個變項，移植組也都有", "替兩組病人估計 NTR 風險"],
        ["M1", "17 個變項，多了 ICG、AST、ALT", "切除組的完整模型"]],
        row_hs=[0.46] + [0.58] * 3, size=15, aligns=["l", "l", "l"], bold_cols=(0,), hi_rows=(2,), name="三個模型")

    s = D.wide("方法三：先加權，再分層比較，最後套用決策規則", stage=S2,
               src="outputs/lr_vs_lt.md、decision_rule.md；規則：課程簡報第 16 頁；Metroticket 2.0：Mazzaferro 2018",
               notes=(
                   "比較切除和移植分三步。第一步是加權。我們先估計每位病人被選去移植的機率，再用 overlap weights，"
                   "讓兩組看起來最相似的病人權重最大。左圖灰色是加權前的標準化差，紅色是加權後，全部變成 0，代表這些術前條件已經平衡。"
                   "第二步，依預測的 NTR 風險分成低、中、高三層，在每一層裡比較兩種治療的存活。"
                   "第三步，把結果放進決策規則。規則來自課程簡報：先看移植後復發風險會不會太高；再看切除後是不是容易 NTR，或肝功能撐不住；其他就先切除。"
                   "三個門檻裡，NTR 門檻我們先設 20%，意思是願意用大約四個原本不需要的移植，換到一次避免 NTR。這是價值判斷，需要臨床團隊決定。"))
    text(s, MX, 1.75, 5.5, 0.4, [[num("1  ", 20, C["red"]), ("加權：讓兩組術前條件一致", {"bold": True, "size": 17})]], name="步驟 1")
    smd = [("ALBI", .89), ("血小板", .77), ("最大腫瘤徑", .68), ("Child-Pugh ≥ 6", .54), ("多顆腫瘤", .50), ("年齡", .36),
           ("男性", .30), ("AFP", .14), ("手術年份", .14)]
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, MX - 0.1, 2.15, 5.6, 4.6, [k for k, _ in smd][::-1],
          [("加權後", [0.0] * len(smd), C["red"]), ("加權前", [v for _, v in smd][::-1], (T.ACCENT_5, 0.35))],
          fmt="0.00", vmin=0, vmax=1.0, gap=35, overlap=0, size=12, label_size=11, name="標準化差（絕對值）", value_axis=False, grid=False)
    x2, w2 = 6.45, W - MX - 6.45
    text(s, x2, 1.75, w2, 0.4, [[num("2  ", 20, C["red"]), ("分層：依預測的 5 年 NTR 風險分三層", {"bold": True, "size": 17})]], name="步驟 2")
    for k, (nm, rg, f) in enumerate([("低", "< 13.5%", 0.75), ("中", "13.5–18.0%", 0.45), ("高", "≥ 18.0%", 0)]):
        node(s, x2 + k * (w2 / 3), 2.25, w2 / 3 - 0.08, 0.6, [[(nm + "　", {"bold": True, "size": 17}), (rg, {"size": 15})]],
             fill=(T.ACCENT_4, f), line_color=None, color=C["white"] if k == 2 else C["tx"], name=f"風險層 {nm}")
    text(s, x2, 2.93, w2, 0.35, "每一層用加權 Kaplan–Meier 與 Cox 比較整體存活", size=14, color=C["muted"], name="分層說明")
    text(s, x2, 3.55, w2, 0.4, [[num("3  ", 20, C["red"]), ("決策規則：由上往下，符合就停", {"bold": True, "size": 17})]], name="步驟 3")
    table(s, x2, 4.0, [4.23, w2 - 4.23], [
        ["條件", "建議"],
        ["不符合 Metroticket 2.0（移植後易復發）", "切除或其他治療"],
        ["5 年 NTR 風險 ≥ 20%，或肝功能不足*", "移植"],
        ["其他", "先切除"]],
        row_hs=[0.42] + [0.62] * 3, size=15, aligns=["l", "l"], bold_cols=(1,), colors={(2, 1): C["lt"], (3, 1): C["lr"]}, name="決策規則")
    text(s, x2, 6.4, w2, 0.35, "* 肝功能不足：Child-Pugh ≥ 7、ALBI 3 級，或 ICG R15 > 20%", size=12, color=C["muted"], name="規則註解")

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
        "小腫瘤有 21% 完全沒抓到，調整門檻也救不回來。"],
        stage=S1, src="圖 12，analysis/13_seg_eval.py；outputs/seg_cv_results.md",
        notes=(
            "這張圖把兩個模型放在一起。橫軸是 Dice，最左邊 0 附近那一柱，是完全沒抓到腫瘤的影像。"
            "橘色的舊 U-Net 這一柱明顯比較高，藍色的 SegFormer 比較低，也就是漏抓變少了，偵測率從 88% 到 95%。"
            "中位數兩者差不多，0.90 和 0.91，但舊模型是在可能看過的影像上得到的。"
            "下面的表是依腫瘤大小分三組：大腫瘤 98% 抓得到，小腫瘤只有 79%。"
            "我們試過把判斷門檻從 0.3 調到 0.6，代表切片的偵測率都在 94% 到 95%，所以漏掉的腫瘤是模型完全沒看到，不是門檻的問題。"))
    _, fy, _, fh = fig_in(s, "12", SX, 0.4, SW, 5.0, "代表切片 Dice 分布：SegFormer 交叉驗證與舊 U-Net")
    table(s, SX, fy + fh + 0.1, [3.0, 1.66, 1.66, 1.66], [
        ["依腫瘤大小（全部 568 張）", "小", "中", "大"], ["Dice 中位數", "0.67", "0.79", "0.90"], ["有抓到腫瘤", "79%", "88%", "98%"]],
        row_hs=[0.38, 0.4, 0.4], size=14.5, head_size=13.5, colors={(1, 1): C["red"], (2, 1): C["red"]}, name="依大小的分割表現")

    s = D.side("加上自動分割的\v影像，MVI 沒有\v預測得更準", [
        *stat("0.67 → 0.64", "AUC：只用臨床 → 加上自動分割的影像", 33),
        *stat("0.71", "改用現有標註來量影像特徵", 40),
        ("自動分割把邊緣畫得太平滑，「邊緣不平整」的訊號不見了。和只用臨床相比，差距都還在誤差範圍內。", {"size": 14})],
        stage=S1, src="圖 14，analysis/14_mvi_pilot.py；outputs/mvi_pilot.md",
        notes=(
            "接著用影像預測 MVI，167 位病人，一半陽性。AUC 0.5 是亂猜，1 是完美。"
            "藍色只用臨床資料，0.67；橘色實線加上自動分割量出來的影像特徵，0.64，沒有進步。"
            "但如果改用現有標註來量同樣的特徵，也就是橘色虛線，可以到 0.71。"
            "差別在邊緣：文獻說邊緣不平整是 MVI 的徵象，可是自動分割把邊緣畫得太平滑，形狀特徵和用現有標註量的相關只有 0.16，訊號就不見了。"
            "要注意，和只用臨床資料相比，這兩個差距都還在誤差範圍內，樣本只有 167 人。"
            "病理上的 MVI 確實和 NTR 有關，風險是 2.8 倍，所以 MVI 值得預測，但需要醫師確認過的邊界。"))
    fig_in(s, "14", SX, 0.4, SW, SB - 0.3, "預測 MVI 的 ROC 曲線：臨床 0.67、加影像 0.64、現有標註 0.71")

    # ============================================================ Results：臨床
    s = D.wide("NTR 來得早：72% 發生在術後兩年內", stage=S2, src="圖 01、03，analysis/02_eda_lr.py；outputs/eda_summary.md",
               notes=(
                   "進入第二階段的結果。左圖是切除後第一個事件的累積發生率，1,479 人。藍線是 NTR，五年 16.3%，之後幾乎走平；"
                   "橘線是可移植復發，一直往上，十年 41.5%。"
                   "右圖是復發的時間分布，藍色的 NTR 擠在最前面，中位數 14 個月，72% 在兩年內；橘色的可移植復發中位數 32 個月。"
                   "這符合醫師講的兩種復發來源：早期復發多半是手術前就有看不見的轉移，晚期復發比較像生病的肝臟又長出新的腫瘤。"
                   "注意這兩張圖的藍色是 NTR、橘色是可移植復發，不是切除和移植。"))
    pos, h = fig_pair(s, ("01", "切除後首次事件的累積發生率：NTR、可移植復發、無復發死亡"), ("03", "NTR 與可移植復發的時間分布"), WY, 3.95)
    for (x, w), t in zip(pos, [["5 年內 16% 的人發生 NTR，之後幾乎不再增加；", "可移植復發則持續上升。"],
                               "復發時間中位數：NTR 14 個月，可移植復發 32 個月。"]):
        text(s, x, WY + h + 0.2, w, 0.75, t, size=15, line=1.1, name="圖說")

    s = D.side("發生 NTR 之後，\v5 年存活只剩 33%", [
        *stat("33%", "NTR 病人復發後的 5 年存活"), *stat("68%", "可移植復發的病人"),
        "真正要避免的不是所有復發，而是 NTR。"],
        stage=S2, src="圖 02，analysis/02_eda_lr.py；outputs/eda_summary.md",
        notes=(
            "這張圖說明為什麼我們盯著 NTR，而不是所有復發。從復發那天開始算，藍線是 NTR，五年存活 33%，中位存活 36 個月；"
            "橘線是復發時仍在 Milan 內的人，五年存活 68%，中位存活 99 個月。"
            "要說明的是，可移植復發這組的存活，包含了部分病人後來接受補救性移植或其他根治治療的效果，資料裡沒有復發後的治療欄位，所以無法拆開。"))
    fig_in(s, "02", SX, 0.5, SW, SB - 0.4, "復發後的整體存活：NTR 明顯較差", "mid")

    s = D.wide("P1 任何復發：早期看腫瘤，晚期看肝臟", stage=S2, src="圖 16、15，analysis/08_p1_recurrence.py；outputs/p1_recurrence.md",
               notes=(
                   "先看比較簡單的題目：預測任何復發，P1。左圖是影響復發的因子，右邊代表風險增加，實心點達統計顯著。"
                   "藍色是兩年內的早期復發，跟多顆腫瘤、AFP、肝功能差有關；橘色是兩年後的晚期復發，跟 C 型肝炎、年齡、低血小板有關，低血小板通常代表肝硬化。"
                   "也就是早期看腫瘤，晚期看肝臟。"
                   "右圖是用模型把病人分三組，五年復發率 34%、50%、64%，分得開。"
                   "但是每一組的復發裡，NTR 都差不多占三成。也就是 P1 風險高的人，不代表復發後不能移植，所以我們需要專門預測 NTR 的模型。"))
    pos, h = fig_pair(s, ("16", "早期與晚期復發的多變項風險比"), ("15", "P1 模型三組的復發累積發生率"), WY - 0.05, 4.1)
    for (x, w), t in zip(pos, [["早期（藍）：多顆腫瘤、AFP、肝功能差", "晚期（橘）：C 型肝炎、年齡、低血小板"],
                               ["三組 5 年復發 34%、50%、64%，分得開；", "但各組的復發中，NTR 都約占三成。"]]):
        text(s, x, WY + h + 0.15, w, 0.75, t, size=15, line=1.1, name="圖說")

    s = D.side("P2：術前資料\v能預測 NTR，\v但區辨力中等", [
        *stat("0.63", "MT 模型的 C-index（0.5 是亂猜，1 是完美）"),
        "少了 ICG、AST、ALT，表現幾乎一樣，所以可以用在移植組。",
        "最簡單的 M0 在新年代反而最好，可能是兩個年代的檢驗值不一致。"],
        stage=S2, src="outputs/p2_competing.md，analysis/05_p2_competing.py",
        notes=(
            "這是最核心的模型，預測 NTR。C-index 的意思是：隨便抓兩位病人，模型能不能正確排出誰比較早發生，0.5 是亂猜，1 是完美。"
            "交叉驗證的結果，三個模型在 0.61 到 0.64 之間。MT 拿掉了三個移植組沒有的變項，從 0.64 變 0.63，幾乎沒有損失，所以後面用它替移植病人估計風險。"
            "用較早年代訓練、較新年代測試的時候，最簡單的 M0 反而最好。我們懷疑是兩個資料來源的檢驗值不一致，這需要和臨床端確認。"
            "總結是有訊號，但只有中等，還不能單獨替個別病人做決定。"))
    text(s, SX, 0.5, SW, 0.35, "C-index（從 0.5 亂猜開始）", size=15, bold=True, name="圖表標題")
    chart(s, XL_CHART_TYPE.COLUMN_CLUSTERED, SX - 0.1, 0.85, SW + 0.1, 3.1, ["M0　腫瘤＋AFP", "MT　移植組也有的變項", "M1　全部變項"],
          [("交叉驗證", [0.607, 0.631, 0.638], C["wine"]), ("時間外驗證（2013–2018 年）", [0.656, 0.626, 0.616], (T.ACCENT_5, 0.35))],
          fmt="0.00", vmin=0.5, vmax=0.7, gap=70, size=13, label_size=14, name="P2 C-index", value_axis=False, grid=False)
    table(s, SX, 4.2, [1.3, 1.75, 2.45, 2.48], [
        ["模型", "交叉驗證 C", "時間外 C（95% CI）", "5 年 AUC：交叉／時間外"],
        ["M0", "0.607", "0.656（0.60–0.71）", "0.620／0.668"],
        ["MT", "0.631", "0.626（0.57–0.69）", "0.668／0.639"],
        ["M1", "0.638", "0.616（0.56–0.68）", "0.684／0.645"]],
        row_hs=[0.5] + [0.6] * 3, size=15, head_size=13, hi_rows=(2,), bold_cols=(0,), name="P2 表現")

    s = D.wide("影響 NTR 最明顯的是多顆腫瘤和肝功能", stage=S2, src="圖 04、05，analysis/03_baseline_p2.py；outputs/baseline_p2.md",
               notes=(
                   "哪些因子和 NTR 有關？左圖每一列是一個術前變項，點在中線右邊代表風險增加，線是 95% 信賴區間，實心點達統計顯著。"
                   "最明顯的是多顆腫瘤，風險 1.79 倍；以及肝功能 ALBI，每變差一個標準差，風險 1.34 倍。腫瘤體積方向一致，但還沒到顯著。"
                   "右圖用模型把病人分三組，五年 NTR 分別是 10%、17%、22%，最高組大約是最低組的兩倍。"
                   "這兩張圖來自第一版的基準模型，後來的競爭風險模型，也是 ALBI 和腫瘤負荷最重要，結論一致。"))
    pos, h = fig_pair(s, ("04", "NTR 的多變項 Cox 風險比"), ("05", "M1 模型三組的 NTR 累積發生率"), WY, 4.1)
    for (x, w), t in zip(pos, [["多顆腫瘤：風險 1.79 倍", "ALBI 每變差 1 個標準差：風險 1.34 倍"],
                               "依預測分三組，5 年 NTR 為 10%、17%、22%。"]):
        text(s, x, WY + h + 0.15, w, 0.7, t, size=15, line=1.1, name="圖說")

    s = D.wide("預測機率大致準，但會高估新年代的病人", stage=S2, src="圖 06、07，analysis/05_p2_competing.py；outputs/p2_competing.md",
               notes=(
                   "除了排序，我們也在意機率準不準。左圖把病人依預測機率分成十組，點越靠近斜線，代表預測和實際越接近。"
                   "整體來說，五年平均預測 16.7%，實際 16.3%，很接近，但各組之間還是有起伏。"
                   "拿到 2013 到 2018 年的病人時，預測 17.9%，實際只有 12.2%，高估大約 6 個百分點。新年代的病人 NTR 本來就變少了，要用在未來病人之前，需要重新校準。"
                   "右圖是 decision curve，看模型拿來做決定有沒有用。橫軸是門檻，縱軸是淨效益。"
                   "門檻在 10% 到 23% 之間時，藍線在最上面，代表依模型決定，比全部移植或全部切除都好。"))
    pos, h = fig_pair(s, ("06", "MT 模型 2 年與 5 年的十分位校準"), ("07", "Decision curve：模型、全部移植、全部切除"), WY + 0.1, 3.6, gap=0.35)
    for (x, w), t in zip(pos, [
        ["交叉驗證：5 年平均預測 16.7%，實際 16.3%。", [("2013–2018 年的病人：預測 17.9%，實際 12.2%，高估約 6 個百分點。", {"bold": True, "color": C["red"]})]],
        ["門檻在 10–23% 時，依模型決定，", "比全部移植或全部切除都好。"]]):
        text(s, x, WY + 0.1 + h + 0.22, w, 1.1, t, size=15, line=1.12, name="圖說")

    s = D.wide("高風險層：移植的 5 年存活多 18 個百分點，但還不能下結論", stage=S2, src="圖 08，analysis/06_lr_vs_lt.py；outputs/lr_vs_lt.md",
               notes=(
                   "這是整個專題最重要的一張圖：加權之後，依 NTR 風險分層，比較切除和移植的存活。藍線是切除，橘線是移植。"
                   "全部病人一起看，五年存活都是 79%，沒有差別。低風險層也差不多。"
                   "高風險層，移植 83%，切除 65%，差 18 個百分點。方向符合我們的假設：移植的好處，集中在切除後容易失去移植機會的人。"
                   "但是要很小心。信賴區間是負 4 到正 38，還包含 0。中風險層甚至是反過來，移植比較差，只有 15 個人，很可能是隨機波動。"
                   "每一層移植病人只有 11 到 19 位，治療和風險的交互作用也不顯著，p 值 0.50。"
                   "如果納入全部年代的 76 位移植病人，高風險層的差距是 21 個百分點，信賴區間 3 到 40。所以結論是方向支持，證據還不夠。"))
    p8 = next(FIG.glob("08_*.png"))
    h8 = WW / img_ratio(p8)
    picture(s, p8, MX, 1.68, w=WW, h=h8, name="圖 08", descr="依 NTR 風險分層的加權存活曲線：全部、低、中、高風險")
    cols8 = [(98, "0", "95% CI −15 至 +13", "HR 0.71（0.38–1.32）"), (599, "−3", "95% CI −25 至 +10", "HR 0.64（0.14–3.02）"),
             (1100, "−18", "95% CI −44 至 +6", "HR 1.31（0.54–3.17）"), (1601, "+18", "95% CI −4 至 +38", "HR 0.42（0.15–1.12）")]
    for k, (px, d, ci, hr) in enumerate(cols8):
        x = MX + WW * px / 2086
        text(s, x, 1.68 + h8 + 0.08, 2.75, 1.3, [
            {"runs": [num(d, 28, C["red"] if k == 3 else C["tx"]), ("  個百分點", {"size": 14, "bold": k == 3})], "after": 1},
            {"runs": [(ci, {"size": 13.5})], "after": 1}, (hr, {"size": 13.5, "color": C["muted"]})], name=f"差異 {k + 1}")
    text(s, MX, 6.62, WW, 0.28, "差異＝移植減切除的 5 年存活；HR < 1 代表移植的死亡風險較低", size=12, color=C["muted"], name="差異說明")

    s = D.side("套用規則：\v22% 的切除病人\v會被建議移植", [
        *stat("24% vs 14%", "切除後實際 5 年 NTR：建議移植的人 vs 建議切除的人", 33),
        *stat("約 4 個", "移植可避免 1 次 NTR（假設移植後不再發生）", 33),
        ("1,479 位切除病人中：建議切除 1,142、移植 322、其他治療 15。", {"size": 14})],
        stage=S2, src="圖 09，analysis/07_decision_rule.py；outputs/decision_rule.md",
        notes=(
            "把規則套到每一位切除病人。圖上每個點是一位真實病人，橫軸是預測的五年 NTR 機率，縱軸是肝功能 ALBI，越高越差。"
            "虛線是 20% 的門檻，右邊的人傾向移植。藍點是切除病人，橘點是移植病人，空心的是不符合 Metroticket 2.0，也就是移植後復發風險可能太高。"
            "結果有 22% 的切除病人會被建議移植。這些人當初其實都做了切除，後來五年內有 24% 發生 NTR，被建議切除的人只有 14%，代表規則挑對了方向。"
            "換算下來，大約每 4 個移植可以避免 1 次 NTR，這裡假設移植之後就不會發生。反過來說，這群人裡有四分之三原本切除就沒事，這就是器官的成本。"))
    fig_in(s, "09", SX, 0.45, SW, SB - 0.35, "決策地圖：橫軸預測 5 年 NTR，縱軸 ALBI，點為真實病人")

    # ============================================================ Discussion & Conclusion
    D.section("Discussion & Conclusion")
    s = D.wide("和文獻對照：NTR 比例相近，預測力略低",
               src="outputs/ 各報告；Zhang 2022、Fuster-Anglada 2024、Lima 2023、Altaf 2024、Xia 2023、Yang 2023、Imamura 2003",
               notes=(
                   "把我們的結果放回文獻裡看。第一，復發的人裡有 31% 是 NTR，落在文獻的 28% 到 41% 之間，代表我們的資料和定義是合理的。"
                   "第二，預測 NTR 的能力，我們的 C-index 0.63，文獻大約 0.68，略低。可能的原因是我們只收 Milan 標準內的病人，腫瘤大小差異比較小，本來就比較難分。"
                   "第三，預測 MVI，文獻做到 0.84，是用多期 CT 原始檔加上放射科醫師判讀，我們只有單張截圖。"
                   "第四，高風險的人移植比較好，方向和 Yang 的研究一致，只是他們的差距更大，我們的移植組太小。"
                   "第五，早期復發看腫瘤、晚期復發看肝臟，大方向和 2003 年 Imamura 的研究相符。不同的是，多顆腫瘤在他們是晚期因子，在我們是早期因子。"))
    table(s, MX, 1.8, [2.75, 3.05, 3.7, 2.83], [
        ["", "本研究", "文獻", "怎麼看"],
        ["復發中屬於 NTR 的比例", "31%（252／823 人）", ["28%（Zhang）、41%（Lima）", "35%（Fuster-Anglada）"], "落在文獻範圍內"],
        ["術前預測 NTR", ["C-index 0.63", "5 年 AUC 0.67"], ["C-index 0.68（Lima）", "AUC 0.72（Altaf）"], ["略低；可能因為只收", "Milan 內，差異較小"]],
        ["術前預測 MVI（AUC）", ["只用臨床 0.67", "加影像 0.64–0.71"], ["只用影像 0.72", "加臨床與判讀 0.84（Xia）"], "我們只有單張 JPG 截圖"],
        [["高風險者 5 年存活", "移植 vs 切除"], "83% vs 65%（依 NTR 風險）", "88% vs 48%（依 MVI 風險，Yang）", "方向一致，移植組太小"],
        ["早期／晚期復發因子", ["早期：AFP、多顆腫瘤", "晚期：C 型肝炎、年齡"], ["早期：AFP、MVI", "晚期：肝炎活性（Imamura）"], "同樣支持兩種復發來源"]],
        row_hs=[0.46] + [0.87] * 5, size=15, aligns=["l"] * 4, bold_cols=(0,), head_colors={1: C["red"]}, name="與文獻對照")

    s = D.side("換更強的演算法，\v只多約 0.01", [
        *stat("+0.01", "最好的模型比目前 Cox 多出的 C-index"),
        {"runs": [("瓶頸在資料，不在演算法。", {"bold": True})], "after": 8},
        {"runs": ["可能有幫助的新資訊："], "after": 4},
        {"runs": ["原始 CT（DICOM）的腫瘤邊緣"], "bullet": C["amber"], "after": 4},
        {"runs": ["PIVKA-II、HBV DNA、門脈高壓"], "bullet": C["amber"], "after": 4},
        {"runs": ["兩個年代一致的檢驗值"], "bullet": C["amber"]}],
        src="outputs/model_headroom.md，analysis/21_model_headroom.py",
        notes=(
            "大家可能會問：換更厲害的模型會不會更準？我們試過。在完全相同的切分下，比較目前的 Cox、加上衍生特徵、隨機存活森林、梯度提升，以及三者集成。"
            "最好的只比 Cox 多 0.01，而且折與折之間的差異就有 0.03，所以這個進步可以忽略。"
            "這代表瓶頸不在演算法，而在資料裡的資訊量。比較可能有幫助的是新的資訊："
            "原始 CT 檔的腫瘤邊緣、PIVKA-II 和 HBV DNA 這些我們沒有的血液指標，以及讓兩個年代的檢驗值一致。"
            "主模型我們維持 Cox，因為好解釋，也能直接算出五年機率。"))
    text(s, SX, 0.55, SW, 0.35, "C-index，相同的 5 折 × 3 次切分（從 0.5 亂猜開始）", size=15, bold=True, name="圖表標題")
    chart(s, XL_CHART_TYPE.BAR_CLUSTERED, SX - 0.1, 0.95, SW + 0.1, 5.8, ["三者集成", "梯度提升", "隨機存活森林", "Cox＋衍生特徵", "Cox（目前）"],
          [("P1 任何復發", [0.621, 0.616, 0.623, 0.609, 0.613], (T.ACCENT_5, 0.35)),
           ("P2 不可移植復發", [0.647, 0.637, 0.648, 0.637, 0.640], C["wine"])],
          fmt="0.000", vmin=0.5, vmax=0.7, gap=55, overlap=-6, size=14.5, label_size=14, name="模型上限", value_axis=False, grid=False)

    s = D.wide("研究限制", src="outputs/final_report.md 第 5、6 節",
               notes=(
                   "五個限制。第一，這是回溯性的觀察資料，醫師為什麼選移植、為什麼選切除，有些理由沒有記錄，加權只能校正有測量到的變項。"
                   "第二，移植組太小，主分析只有 45 人，每一層的死亡人數是個位數，而且沒有移植後復發的日期，所以移植後復發只能用死亡和 Metroticket 標準替代。"
                   "第三，兩個年代的資料可能不一致，模型會高估新年代的風險。"
                   "第四，影像是單張截圖，標註邊界沒有經過醫師確認。"
                   "第五，有些欄位的編碼是我們依資料判讀的，例如移植組的存活代碼，已經列成清單請臨床端確認，如果判讀有誤，相關結果會改變。"))
    y = 1.82
    for k, (ttl, body) in enumerate([
        ("觀察性資料", "醫師選擇治療的理由沒有全部記錄，加權只能校正有測量到的變項"),
        ("移植組太小", "主分析 45 人，每層 11–19 人、死亡 2–6 人；也沒有移植後復發日期"),
        ("年代差異", "兩個年代的檢驗值可能不一致，新年代的 NTR 風險被高估"),
        ("影像品質", "單張 JPG 截圖，沒有 HU 值；腫瘤邊界未經醫師確認"),
        ("編碼待確認", "部分欄位是我們的判讀（例如移植組的存活代碼），需要臨床端確認")]):
        if k:
            rule(s, MX, y - 0.02, WW, (T.ACCENT_5, 0.5), 0.5)
        text(s, MX, y, 0.7, 0.92, [[num(str(k + 1), 30, C["red"])]], anchor=MSO_ANCHOR.MIDDLE, name=f"限制 {k + 1}")
        text(s, MX + 0.75, y, 2.6, 0.92, ttl, size=19, bold=True, anchor=MSO_ANCHOR.MIDDLE, name=ttl)
        text(s, MX + 3.45, y, WW - 3.45, 0.92, body, size=17, anchor=MSO_ANCHOR.MIDDLE, name=f"{ttl} 說明")
        y += 0.97

    s = D.prs.slides.add_slide(D.lay["close"])
    D._common(s, "結論", None, None, (
        "三個結論，對應一開始的三個問題。第一，影像可以自動找到腫瘤，代表切片 Dice 0.90、偵測率 95%，但用來預測 MVI 還沒有比臨床資料好，需要更好的影像和醫師確認的邊界。"
        "第二，手術前就能估計 NTR 風險，五年平均 16%，C-index 0.63，多顆腫瘤和肝功能最明顯。"
        "第三，移植的好處可能集中在 NTR 風險高的人，五年存活多 18 個百分點，但信賴區間還包含 0，需要更多移植病人確認。"
        "接下來有四件事：用更大的移植組重跑同一套流程；取得原始 CT 和醫師確認的邊界；補上移植後復發和肝衰竭的正式標籤；"
        "以及在同一批 650 位病人上，和醫師的判斷做公平比較，工具已經準備好了。謝謝大家。"))
    y = 1.95
    for k, (ttl, body) in enumerate([
        ("影像能自動找到腫瘤，但還不能取代臨床資料", "代表切片 Dice 0.90、偵測率 95%；加進 MVI 預測沒有進步"),
        ("手術前就能估計 NTR 風險", "5 年 NTR 16%；C-index 0.63；多顆腫瘤與肝功能最明顯"),
        ("移植的好處可能集中在高風險的人", "5 年存活 +18 個百分點，95% CI −4 至 +38，需要更多移植病人確認")]):
        text(s, MX + 0.15, y - 0.12, 0.8, 1.1, [[num(str(k + 1), 48, C["amber"])]], name=f"結論 {k + 1}")
        text(s, MX + 1.0, y, 6.7, 1.3, [{"runs": [(ttl, {"size": 21, "bold": True, "color": C["white"]})], "after": 5},
                                        (body, {"size": 15, "color": C["soft"]})], name=f"結論 {k + 1} 內容")
        y += 1.55
    text(s, 9.0, 1.98, 3.85, 0.4, [("接下來", {"size": 17, "bold": True, "color": C["amber"]})], name="接下來")
    text(s, 9.0, 2.5, 3.83, 4.0, [{"runs": [t], "after": 14, "line": 1.12, "bullet": C["amber"]} for t in (
        "用更大的移植組（210–220 人）重跑同一套流程", "取得原始 CT（DICOM）與醫師確認的腫瘤邊界",
        "補上移植後復發、切除後肝衰竭的正式標籤", "在同一批 650 位病人上，和醫師的判斷公平比較")],
        size=16, color=C["white"], name="下一步")

    # ============================================================ 附錄
    D.section("Appendix")
    s = D.wide("移植後復發與肝衰竭，目前只能用替代指標", stage=S2, src="圖 17，analysis/09_p3_p4_proxy.py；outputs/p3_p4_proxy.md",
               notes=(
                   "備用頁。決策規則裡的移植後復發和切除後肝衰竭，資料都沒有正式標籤。左圖用移植後死亡代替復發：不符合 Metroticket 2.0 的人，五年存活 78%，符合的人 82%，"
                   "風險 1.58 倍，但不顯著。右表用切除後 90 天內死亡代替肝衰竭：2,534 人中 43 人死亡，肝功能越差比例越高，不過最差的組人數很少。"))
    fx, fy, fw, fh = fig_in(s, "17", MX, 1.85, 7.55, 3.2, "移植後整體存活：依 Milan 標準與 Metroticket 2.0 分組")
    text(s, MX, fy + fh + 0.2, 7.4, 1.5, [
        {"runs": [("移植後復發 → 用移植後死亡代替（162 人，死亡 43 人）", {"bold": True})], "after": 4},
        {"runs": ["符合 vs 不符合 Metroticket 2.0：5 年存活 82% vs 78%（HR 1.58，不顯著）"], "after": 4},
        "Milan 內 vs 超出：5 年存活都是 81%"], size=14.5, name="P3 說明")
    x2 = 8.5
    text(s, x2, 1.8, W - MX - x2, 0.65, [("切除後肝衰竭 → 用 90 天內死亡代替", {"bold": True}), ("2,534 人，死亡 43 人（1.7%）", {"size": 13, "color": C["muted"]})],
         size=14.5, name="P4 說明")
    table(s, x2, 2.5, [1.95, 1.15, 1.23], [
        ["肝功能指標", "人數", "90 天死亡"], ["ALBI 1 級", "1,865", "0.9%"], ["ALBI 2 級", "590", "3.6%"], ["Child-Pugh 5 分", "1,816", "0.8%"],
        ["Child-Pugh 6 分", "145", "4.8%"], ["Child-Pugh ≥ 7 分", "20", "15.0%"], ["ICG R15 < 10%", "1,518", "1.1%"],
        ["ICG R15 10–20%", "636", "1.7%"], ["ICG R15 > 20%", "170", "5.3%"]], row_hs=[0.42] + [0.44] * 8, size=14, head_size=13, name="90 天死亡率")

    s = D.wide("哪些內容不是由本資料計算的", src="outputs/final_report.md「資料來源與假設說明」",
               notes=("備用頁。除了這張表列出的內容，簡報裡所有的圖和數字，都由 analysis 資料夾的程式從醫院提供的去識別化原始檔計算，重跑可以得到相同結果。"))
    table(s, MX, 1.85, [3.2, WW - 3.2], [
        ["類別", "內容"],
        ["引用的文獻數字", "Related Works 與文獻對照頁的數字，來自各論文的摘要或全文（書目見最後一頁）"],
        ["文獻或臨床慣例的門檻", "Milan 標準；Metroticket 2.0；ALBI 分級 −2.60／−1.39；ICG R15 > 20%；標準化差 0.1"],
        ["我們選定的設定", "決策門檻 20%；主分析年代 2005–2018；P2 的 ridge 強度 100（在同一份資料上選擇，校準略偏樂觀）"],
        ["編碼的判讀", "例如移植組存活代碼 1 = 存活、「切過」= 補救性移植；若判讀有誤，相關結果會改變"],
        ["替代結局", "移植後復發用移植後死亡代替；切除後肝衰竭用 90 天內死亡代替"]],
        row_hs=[0.46] + [0.82] * 5, size=15, aligns=["l", "l"], bold_cols=(0,), name="資料來源說明")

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

    D.save(OUT)
    return OUT


if __name__ == "__main__":
    out = build(make_assets())
    print(f"已輸出：{out.name}（{out.stat().st_size / 1e6:.1f} MB）")
