"""
36_package_doctor.py — 把修訂版結果打包成給李醫師的 ZIP。

內容：說明信、完整簡報、結果數據（Excel，只有彙總統計）、分析報告（HTML，圖已內嵌）、原圖。
不包含：原始 Excel、任何病人層級資料、影像檔、模型權重、程式碼。
輸出：HCC_給李醫師_<日期>.zip（專案根目錄）。需先跑 24–28 與 35。
"""
import datetime as dt
import importlib.util
import io
import json
import re
import sys
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OUT, REV = ROOT / "outputs", ROOT / "revised" / "outputs"
spec = importlib.util.spec_from_file_location("pack", ROOT / "analysis" / "99_package.py")
P99 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P99)
J = json.loads((OUT / "course_numbers.json").read_text(encoding="utf-8"))
STAMP = f"{dt.date.today():%Y%m%d}"
FONT, WINE = "Microsoft JhengHei", "4A0E1B"


# ---------------------------------------------------------------- 讀報告裡的表格
def tables(path: Path, start: str | None = None, stop: str | None = None) -> list[tuple[str, list[list[str]], list[str]]]:
    """回傳 [(最近的標題, 表格列, 標題與表格之間的說明)]。"""
    t = path.read_text(encoding="utf-8")
    if start:
        if start not in t:
            raise SystemExit(f"{path.name} 找不到「{start}」")
        t = t[t.index(start):]
        if stop:
            t = t[:t.index(stop, len(start))]
    out, head, rows = [], "", []
    for ln in t.splitlines() + [""]:
        if ln.startswith("|"):
            c = [re.sub(r"[*`]", "", x).replace("<br>", " ").strip() for x in ln.strip().strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", x) for x in c):
                rows.append(c)
            continue
        if rows:
            out.append((head, rows))
            rows = []
        if ln.startswith("#") or ln.startswith("**"):
            head = re.sub(r"[#*`]", "", ln).strip()
    return out


def value(x: str):
    """純數字與百分比存成數值，其餘（含信賴區間）保留文字。"""
    if x == "0.000":                                                       # 只會出現在 p 值
        return "< 0.001", None
    s = x.replace(",", "").replace("−", "-")
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return (float(s), "0." + "0" * len(s.split(".")[1])) if "." in s else (int(s), "#,##0")
    if re.fullmatch(r"-?\d+(\.\d+)?%", s):
        d = len(s[:-1].split(".")[1]) if "." in s else 0
        return float(s[:-1]) / 100, "0%" if d == 0 else "0." + "0" * d + "%"
    return re.sub(r"-(?=\d)", "−", x) if re.match(r"^[+-]?\d.*（", x) or "至" in x else x, None


wb = Workbook()
wb.remove(wb.active)
thin = Side(style="thin", color="D9D3D4")


def sheet(name: str, title: str, note: str, blocks) -> None:
    ws = wb.create_sheet(name)
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["A2"] = title, note
    ws["A1"].font = Font(name=FONT, size=14, bold=True, color=WINE)
    ws["A2"].font = Font(name=FONT, size=10, color="756E70")
    r, width = 4, {}
    for head, rows in blocks:
        if head:
            ws.cell(r, 1, head).font = Font(name=FONT, size=11.5, bold=True)
            r += 1
        for i, row in enumerate(rows):
            for j, x in enumerate(row):
                v, fmt = value(x) if i else (x, None)
                c = ws.cell(r, j + 1, v)
                c.font = Font(name=FONT, size=10.5, bold=i == 0, color="FFFFFF" if i == 0 else "231F20")
                c.border = Border(bottom=thin)
                c.alignment = Alignment(horizontal="left" if j == 0 else "center", vertical="center", wrap_text=True)
                if fmt:
                    c.number_format = fmt
                if i == 0:
                    c.fill = PatternFill("solid", fgColor=WINE)
                w = sum(2.1 if ord(ch) > 0x2E80 else 1.1 for ch in x)
                width[j] = max(width.get(j, 10), min(w + 2, 46 if j == 0 else 30))
            r += 1
        r += 1
    for j, w in width.items():
        ws.column_dimensions[get_column_letter(j + 1)].width = w
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True


p0 = lambda x: f"{x * 100:.0f}%"  # noqa: E731
ci = lambda d, c, k=1: f"{d * k:+.0f}（{c[0] * k:+.0f} 至 {c[1] * k:+.0f}）"  # noqa: E731


def build_xlsx() -> bytes:
    F, L, E, B, C = J["lr_flow"], J["lt_flow"], J["events"], J["balance"], J["cells"]
    g, m, r = OUT / "groups_v2.md", OUT / "model_v2.md", OUT / "revision_report.md"
    body = (lambda t: t[t.index("## 結論"):t.index("## 切除 vs 移植")])(r.read_text(encoding="utf-8"))
    points = [re.sub(r"\*\*|`", "", x) for x in re.findall(r"^\d\. (.+)$", body, re.M)]
    sheet("重點結果", "重點結果", "Milan 內的病人。5 年是原本設定的主要比較，10 年是次要比較；觀察性資料，屬於初步證據。",
          [("", [["編號", "結論"]] + [[str(i + 1), x] for i, x in enumerate(points)])])
    ws = wb["重點結果"]
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 8, 120
    for row in ws.iter_rows(min_row=5, max_col=2):
        row[1].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    n = lambda v: f"{v:,}"  # noqa: E731
    sheet("人數流程", "人數流程", "切除組 2000–2018 年；移植組 2004–2024 年。",
          [("切除組", [["步驟", "剩餘人數", "這一步排除"], ["全部紀錄", n(F["raw"]), ""], ["移除重複紀錄", n(F["unique"]), n(F["dup"])],
                       ["術前符合 Milan", n(F["milan"]), f"超出 {F['beyond']}、無法判斷 {F['unk']}"],
                       ["評估 NTR 預測", n(F["p2"]), f"復發型態不明 {F['p2_unknown']}、資料無效 {F['p1_bad']}"],
                       ["和移植組比較（2005–2018、Child-Pugh A）", n(F["compare"]), "由 Milan 內的病人另外篩選"]]),
           ("移植組", [["步驟", "剩餘人數", "這一步排除"], ["全部移植病人", n(L["raw"]), ""], ["腫瘤資料已知", n(L["known"]), n(L["raw"] - L["known"])],
                       ["術前符合 Milan", n(L["milan"]), n(L["known"] - L["milan"])], ["移植前沒有切除過", n(L["no_resection"]), n(L["milan"] - L["no_resection"])],
                       ["Child-Pugh A 且有追蹤", n(L["child_a"]), n(L["no_resection"] - L["child_a"])], ["年代和切除組重疊", n(L["era"]), n(L["child_a"] - L["era"])]]),
           ("切除後第一個事件（Milan 內）", [["事件", "人數"], ["不可移植復發（NTR）", n(E["ntr"])], ["可移植復發", n(E["tr"])], ["沒有復發就死亡", n(E["death"])], ["沒有事件／設限", n(E["cens"])]])])
    nm = [("age", "年齡（歲）", 1), ("male", "男性", 0), ("hbv", "HBsAg 陽性", 0), ("hcv", "Anti-HCV 陽性", 0), ("log_afp", "AFP（log10）", 2), ("albi", "ALBI 分數", 2),
          ("platelet", "血小板（10⁹/L）", 0), ("cp_ge6", "Child-Pugh 6 分", 0), ("multi_tumor", "多顆腫瘤", 0), ("max_size_cm", "最大腫瘤徑（cm）", 1)]
    pct = {"male", "hbv", "hcv", "cp_ge6", "multi_tumor"}
    f = lambda k, v, d: p0(v) if k in pct else f"{v:.{d}f}"  # noqa: E731
    sheet("兩組基本特徵", "切除組與移植組的術前條件", "主分析族群。標準化差大於 0.1 通常視為不平衡。",
          [("", [["術前條件", f"切除 {F['compare']} 人", f"移植 {L['era']} 人", "標準化差（加權前）", "標準化差（加權後）"]] +
            [[a, f(k, B[k]["lr"], d), f(k, B[k]["lt"], d), f"{abs(B[k]['smd']):.2f}", f"{abs(B[k]['smd_w']):.2f}"] for k, a, d in nm])])
    sheet("復發與存活", "切除後的復發與存活", "Milan 內的切除病人，已移除重複紀錄。", tables(REV / "eda_summary.md", "## 累積發生率", "## 為什麼") + [
        ("復發之後的存活（從復發日起算）", [["復發型態", "5 年存活", "中位存活（月）"]] + [[a, b + "%", c] for a, b, c in zip(
            ("不可移植復發（NTR）", "可移植復發（Milan 內）"), *zip(*re.findall(r"復發後 5 年存活 ([\d.]+)%，中位存活 ([\d.]+) 月", (REV / "eda_summary.md").read_text(encoding="utf-8"))))])])
    sheet("影響因子", "影響復發的術前因子（多變項 Cox）", "HR 大於 1 代表風險較高；連續變項為每增加 1 個標準差。",
          [("NTR 與可移植復發", tables(REV / "baseline_p2.md", "## 多變項")[0][1]), ("早期與晚期復發（以 2 年為界）", tables(REV / "p1_recurrence.md", "## 早期與晚期")[0][1])])
    sheet("模型與舊分數", "預測 NTR：模型和舊分數比較", "C-index：0.5 是亂猜，1 是完美。最後採用「4 變項 Cox｜全部」。CV = 交叉驗證；時間外 = 2000–2012 年訓練、2013–2018 年測試。", tables(m))
    sheet("用實際分數比較", "三種結局：舊分數和模型比較", "差大於 0 代表模型較好。", tables(g, "## D."))
    sheet("風險分組", "依預測風險分組", f"採用的切點：{J['cuts'][0]:.1%} 與 {J['cuts'][1]:.1%}。", [(("Milan 內　" if i < k else "全部切除　") + h, t) for k in [
        len(tables(g, "### Milan 內", "### 全部切除"))] for i, (h, t) in enumerate(tables(g, "### Milan 內", "### 全部切除") + tables(g, "### 全部切除", "## B."))])
    sheet("切除vs移植", "切除和移植的加權存活", "差 = 移植減切除（百分點）。重疊加權、信賴區間為重抽樣。", tables(g, "### 主分析", "### 敏感度分析"))
    names = {"hi_poor": "NTR 高風險、ALBI 2–3 級", "hi_good": "NTR 高風險、ALBI 1 級", "lo_poor": "低中風險、ALBI 2–3 級", "lo_good": "低中風險、ALBI 1 級"}
    sheet("風險與肝功能", "NTR 風險和肝功能分四種人", "差 = 移植減切除（百分點）。移植人數少，只能當作待驗證的假說。",
          [("", [["族群", "切除人數", "移植人數", "切除 5 年", "移植 5 年", "5 年差（95% CI）", "切除 10 年", "移植 10 年", "10 年差（95% CI）"]] +
            [[a, n(C[k]["n0"]), n(C[k]["n1"]), p0(C[k]["lr5"]), p0(C[k]["lt5"]), ci(C[k]["d5"], C[k]["c5"]), p0(C[k]["lr10"]), p0(C[k]["lt10"]), ci(C[k]["d10"], C[k]["c10"])]
             for k, a in names.items()])])
    sheet("敏感度分析", "換 11 種做法的結果", "差 = 移植減切除（百分點）。", tables(g, "### 敏感度分析", "## C."))
    sheet("ABC分區", "A／B／C 分區", "B = ALBI 2–3 級；ALBI 1 級的人依腫瘤分數分成 A（較低）與 C（較高）。", [(("Milan 內" if i == 0 else "不限 Milan"), t) for i, (_, t) in enumerate(tables(g, "## C.", "## D."))])
    sheet("移植策略", "五種策略的估計存活", "規則是看過同一批資料後才定的，數字偏樂觀，需要外院資料驗證。移植比例是加權後的族群。",
          [("策略比較（差 = 和全部切除相比，百分點）", [["策略", "需要移植的比例", "5 年存活", "5 年差（95% CI）", "10 年存活", "10 年差（95% CI）"]] +
            [[k, p0(v["share"]), p0(v["os5"]), "—" if k == "全部切除" else ci(v["d5"], v["ci5"], 100), p0(v["os10"]), "—" if k == "全部切除" else ci(v["d10"], v["ci10"], 100)]
             for k, v in J["policy"].items()]),
           (f"實際接受切除的 {F['compare']} 人，依流程分類", [["分類", "人數", "比例", "5 年 NTR", "5 年存活", "10 年存活"]] +
            [[a, n(v["n"]), p0(v["share"]), p0(v["ntr5"]), p0(v["os5"]), p0(v["os10"])] for a, v in
             (("低、中風險 → 先切除", J["decision"]["rest"]), ("高風險、ALBI 1 級 → 先切除，密切追蹤", J["decision"]["high_good"]), ("高風險、ALBI 2–3 級 → 優先討論直接移植", J["decision"]["high_poor"]))])])
    sheet("替代指標", "移植後復發與切除後肝衰竭的替代分析", "目前沒有正式標籤，分別用移植後死亡、切除後 90 天內死亡代替。", tables(REV / "p3_p4_proxy.md"))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


MESSAGE = """李醫師您好：

這是依您 12-15 的建議重做後的結果。請以這一份為準；如果您手邊有 12-11 的舊版，可以不用再看。

一、先看哪裡
1. 1_簡報.pptx：完整簡報，每頁備忘稿都有說明。時間有限的話，請看第 21、24、26、27 頁。
2. 2_結果數據.xlsx：所有結果的數字，依主題分頁，第一頁是重點。
3. 3_分析報告：詳細報告，用瀏覽器打開「總報告.html」。
4. 4_圖：簡報使用的原圖。
檔案裡只有統計結果，沒有個別病人的資料。

二、重點結果（術前符合 Milan 的病人）
1. 預測不可移植復發（NTR）：新模型 C-index {mm}，您原本的分數 {oo}（2013–2018 年病人，差距顯著）。只用腫瘤大小、是否多顆、AFP、ALBI 四個變項。
2. NTR 高風險的人，10 年存活：移植 {hlt}，切除 {hlr}。5 年的差距還不顯著。
3. 好處集中在高風險而且肝功能較差（ALBI 2–3 級）的人：10 年差 {d} 個百分點（95% CI {lo} 至 {hi}）。這一組只有 {n1} 位移植病人，還需要驗證。
4. 低、中風險的人，目前看不到移植的好處。

三、想請您確認
1. 移植檔的 OS_code 和 mortality 有 13 人互相矛盾，哪一欄才對？目前任一欄死亡就算死亡。
2. 哪些移植病人以前切除過？您的分數表沒有列到的移植病人有 105 人，我們只能看 CT 欄的註記。
3. 移植後的復發日期在哪裡？說明頁提到有，但檔案裡找不到這一欄。
4. 切除組 OS_code 的 2（48 人）和 9（374 人）是什麼意思？目前當成死亡與失聯。
5. 有沒有等待移植期間過世或退出的病人？少了這些人，會讓移植看起來比較好。

謝謝醫師！
"""

FIGS = [(REV, "01", "切除後首次事件累積發生率"), (REV, "02", "復發後存活"), (REV, "03", "復發時間分布"), (REV, "04", "NTR 影響因子"), (REV, "15", "任何復發三組"),
        (REV, "16", "早期與晚期復發因子"), (REV, "17", "移植後存活"), (OUT, "12", "腫瘤分割 Dice"), (OUT, "14", "MVI 預測 ROC"), (OUT, "20", "風險分組兩種做法"),
        (OUT, "22", "切除 vs 移植存活曲線"), (OUT, "23", "模型校準"), (OUT, "24", "Decision curve"), (OUT, "25", "採用的三組 NTR")]
REPORTS = [(OUT, "model_v2", "模型與舊分數比較"), (OUT, "groups_v2", "分組與切除移植比較"), (OUT, "cleaning_log_v2", "資料清理紀錄"), (REV, "eda_summary", "切除組描述統計"),
           (REV, "baseline_p2", "NTR 影響因子"), (REV, "p1_recurrence", "任何復發"), (REV, "p3_p4_proxy", "移植後復發與肝衰竭替代分析"), (OUT, "seg_cv_results", "腫瘤分割"), (OUT, "mvi_pilot", "MVI 預測")]


def main() -> None:
    deck = sorted(ROOT.glob("HCC_LR_vs_LT_課程簡報_修訂版_*.pptx"))[-1]
    c = J["cells"]["hi_poor"]
    g, m = (OUT / "groups_v2.md").read_text(encoding="utf-8"), (OUT / "model_v2.md").read_text(encoding="utf-8")
    col = lambda t, k, i: [x.strip() for x in re.search(rf"^\| {re.escape(k)} \|(.+)\|$", t, re.M).group(1).split("|")][i]  # noqa: E731
    msg = MESSAGE.format(mm=f"{float(col(m, '4 變項 Cox｜全部', 2)):.2f}", oo=f"{float(col(m, '舊分數', 2)):.2f}", hlt=col(g[g.index("### 主分析"):], "高風險", 6),
                         hlr=col(g[g.index("### 主分析"):], "高風險", 5), d=f"{c['d10']:+.0f}", lo=f"{c['c10'][0]:+.0f}", hi=f"{c['c10'][1]:+.0f}", n1=c["n1"])
    links = " · ".join(f'<a href="{t}.html">{t}</a>' for _, _, t in REPORTS)
    zp = ROOT / f"HCC_給李醫師_{STAMP}.zip"
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("0_請先看這裡.txt", "\ufeff" + msg.replace("\n", "\r\n"))
        z.write(deck, "1_簡報.pptx")
        z.writestr("2_結果數據.xlsx", build_xlsx())
        z.writestr("3_分析報告/總報告.html", P99.to_html(OUT / "revision_report.md", "總報告", f"<nav><b>詳細結果：</b>{links}</nav>"))
        for d, n_, t in REPORTS:
            z.writestr(f"3_分析報告/{t}.html", P99.to_html(d / f"{n_}.md", t, '<nav><a href="總報告.html">← 回總報告</a></nav>'))
        for d, k, t in FIGS:
            z.write(next((d / "figures").glob(f"{k}_*.png")), f"4_圖/{k}_{t}.png")
    print(f"已寫出 {zp.name}（{zp.stat().st_size / 1e6:.1f} MB，{len(zipfile.ZipFile(zp).namelist())} 個檔案）")


if __name__ == "__main__":
    main()
