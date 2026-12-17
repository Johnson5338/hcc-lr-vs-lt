"""
34_make_slides_revision.py — 修訂版簡報（10 頁）：依李醫師 2026-12-15 的建議重做後的結果。

版型沿用課程簡報（只借用 31、32 的繪圖函式，不會讀取或改動既有簡報）。
數字直接從 outputs/groups_v2.md、model_v2.md、cleaning_log_v2.md 讀取；「顯著／不顯著」等說法用 check() 對照，不成立就中止。
輸出：HCC_LR_vs_LT_修訂版_<日期>.pptx（專案根目錄；也可以在命令列指定輸出路徑）。需先跑 24、25、26。
"""
import datetime as dt
import importlib.util
import re
import sys
from pathlib import Path

from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("supplement", ROOT / "analysis" / "32_make_slides_supplement.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
M, C, num, bullets, GREY = S.M, S.C, S.num, S.bullets, S.GREY
W, H, MX, SX, SW, WW = M.W, M.H, M.MX, M.SX, M.SW, M.WW
text, node, table, rule, picture, fig_in, stat = M.text, M.node, M.table, M.rule, M.picture, M.fig_in, M.stat
OUT = ROOT / f"HCC_LR_vs_LT_修訂版_{dt.date.today():%Y%m%d}.pptx"
HERO = ROOT / "outputs" / "slide_assets" / "course" / "hero_24-5.jpg"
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


def check(ok: bool, why: str) -> None:
    if not ok:
        raise SystemExit(f"簡報的說法和結果不符：{why}。請先修改文字。")


def two(s: str) -> list:
    """「+29（+10 至 +48）」→ 兩行：粗體數字、灰色區間。"""
    a, b = s.rstrip("）").split("（")
    return [(a, {"bold": True}), (b, {"size": 12, "color": C["muted"], "bold": False})]


def build(out_path: Path) -> Path:
    D = M.Deck()
    D.prs.core_properties.title = "可切除也可移植的肝癌：修訂版結果"
    D.prs.core_properties.subject = "依李醫師建議重做的分組、舊分數比較與新移植資料"
    main_, wide_, sens = "### 主分析", "### 不限 Milan（其餘", "### 敏感度分析"
    al, lo, mi, hi, lm = (cmpr(main_, k) for k in ("全部", "低風險", "中風險", "高風險", "低＋中風險"))
    hg, hp = cmpr(main_, "高風險且肝功能好（ALBI 1 級）"), cmpr(main_, "高風險且肝功能較差（ALBI 2–3 級）")
    lp = cmpr(main_, "低＋中風險且肝功能較差（ALBI 2–3 級）")
    model, old = cells("model_v2", "## Milan 內", "4 變項 Cox｜全部"), cells("model_v2", "## Milan 內", "舊分數")
    modelA, oldA = cells("model_v2", "## 全部切除", "4 變項 Cox｜全部"), cells("model_v2", "## 全部切除", "舊分數")
    dC = diff(model[4])
    check(dC[1] > 0, "模型在 Milan 內時間外測試顯著優於舊分數")
    check(hi["v10"][1] > 0, "高風險組 10 年差的信賴區間不含 0")
    check(hi["v5"][1] < 0 < hi["v5"][2], "高風險組 5 年差還不顯著")
    check(all(x["v10"][1] < 0 < x["v10"][2] for x in (lo, mi, lm)), "低、中風險組 10 年差的信賴區間都包含 0")
    inter = re.search(r"預測 NTR 風險每增加 10 個百分點：交互作用 HR ([\d.]+)，bootstrap 95% CI ([\d.]+)–([\d.]+)，bootstrap p = ([\d.]+)", R["groups_v2"])
    ihr, ilo, ihi, ip = (float(x) for x in inter.groups())
    isig = ip < 0.05 and ihi < 1
    t0 = R["groups_v2"].find(main_)
    tab = R["groups_v2"][t0:R["groups_v2"].find(wide_)]
    ap = float(re.search(r"ALBI 每增加 1 個標準差.*?bootstrap p = ([\d.]+)", tab).group(1))
    tp = float(re.search(r"腫瘤分數每增加 1 個標準差.*?bootstrap p = ([\d.]+)", tab).group(1))
    check(ap < 0.05 < tp, "移植的好處隨肝功能改變（顯著），不隨腫瘤分數改變")
    check(hp["v10"][1] > 0 and hg["v10"][1] < 0 < hg["v10"][2], "高風險者的好處只在肝功能較差的人顯著")
    check(lp["v10"][1] < 0 < lp["v10"][2], "肝功能較差但風險不高者，10 年差的信賴區間包含 0")
    ci10 = lambda v: v["d10"].split("（")[1].rstrip("）")  # noqa: E731
    ci5 = lambda v: v["d5"].split("（")[1].rstrip("）")  # noqa: E731
    # ------------------------------------------------------------ 1 封面
    D.section("修訂版結果")
    s = D.prs.slides.add_slide(D.lay["dark"])
    s.shapes.title.text = "可切除也可移植的肝癌：\v誰應該直接移植？"
    s.placeholders[1].text = "修訂版：新的移植資料、重做的風險分組，\v以及和李醫師舊分數的比較"
    picture(s, HERO, 7.35, 0, w=W - 7.35, h=H, name="封面 CT", descr="腹部 CT 切片 24-5，黃線是交叉驗證模型圈出的腫瘤")
    text(s, MX + 0.15, 0.72, 6.0, 0.4, [("2026 年 12 月修訂", {"size": 15, "color": C["amber"], "bold": True})], name="標籤")
    text(s, MX + 0.15, 5.55, 6.2, 1.0, [{"runs": ["資料　林口長庚紀念醫院（去識別化）"], "after": 3},
                                        "課程指導　Po-Chih Kuo　　臨床指導　Jin-Chiao Lee, MD"], size=13, color=C["soft"], name="資料")
    node(s, 7.35, H - 0.42, W - 7.35, 0.42, "CT 切片 24-5；黃線是模型圈出的腫瘤", fill=C["tx"], line_color=None, size=11.5,
         color=C["white"], align=PP_ALIGN.RIGHT, margin=0.25, name="影像說明")
    s.notes_slide.notes_text_frame.text = (
        "這是依照李醫師的建議重做的版本。改了三件事：用新的移植資料，取消三組人數相同的限制，以及和李醫師原本的分數做比較。")

    # ------------------------------------------------------------ 2 結論
    s = D.wide("重做後的四個結論", src="outputs/revision_report.md、model_v2.md、groups_v2.md；Milan 內的病人",
               notes=(f"先講結論。第一，我們的模型預測不可移植復發，也就是 NTR，比李醫師原本的分數好，差距達到統計顯著。"
                      f"第二，NTR 高風險的人，移植的十年存活是 {hi['lt10']}，切除是 {hi['lr10']}，多了 {hi['v10'][0]:.0f} 個百分點，信賴區間不包含 0。五年的差距是 {hi['v5'][0]:.0f}，還不顯著。"
                      f"第三，這個好處幾乎都來自肝功能較差的人，也就是 ALBI 2 到 3 級。同樣是高風險，肝功能較差的人差 {hp['v10'][0]:.0f} 個百分點，肝功能好的人只差 {hg['v10'][0]:.0f}，看不出差別。"
                      f"第四，低風險和中風險的人，看不到移植的好處。五年存活甚至低 {abs(lm['v5'][0]):.0f} 個百分點，不過信賴區間的邊緣碰到 0，還不能確定移植比較差。"
                      "要提醒：五年是我們原本設定的主要比較，十年是次要比較；這是觀察性資料，也比較了好幾個分組，所以是初步證據，不是定論。"))
    y = 1.68
    for n, ttl, body in [
        (f"{float(model[2]):.2f} vs {float(old[2]):.2f}", "預測 NTR，模型優於李醫師的舊分數",
         f"C-index，2013–2018 年病人；差 {dC[0]:.3f}，95% CI {dC[1]:.3f} 至 {dC[2]:.3f}"),
        (f"+{hi['v10'][0]:.0f}", "NTR 高風險者，移植的 10 年存活較高",
         f"{hi['lt10']} 對 {hi['lr10']}，95% CI {ci10(hi)}；5 年差 +{hi['v5'][0]:.0f}，還不顯著"),
        (f"+{hp['v10'][0]:.0f} vs {hg['v10'][0]:+.0f}", "好處集中在肝功能較差（ALBI 2–3 級）的高風險者",
         f"10 年差：肝功能較差 95% CI {ci10(hp)}；肝功能好 {ci10(hg)}"),
        (sg(f"{lm['v10'][0]:+.0f}"), "低、中風險者，看不到移植的好處",
         f"{lm['lt10']} 對 {lm['lr10']}，95% CI {ci10(lm)}；5 年差 {sg(format(lm['v5'][0], '+.0f'))}（{ci5(lm)}）")]:
        text(s, MX, y, 3.7, 0.9, [[num(n, 33, C["red"])]], anchor=MSO_ANCHOR.MIDDLE, name=f"數字 {n}")
        text(s, MX + 3.9, y, WW - 3.9, 0.9, [{"runs": [(ttl, {"size": 20, "bold": True})], "after": 3},
                                             (body, {"size": 14.5, "color": C["muted"]})], anchor=MSO_ANCHOR.MIDDLE, name=ttl)
        rule(s, MX, y + 0.98, WW, (M.T.ACCENT_5, 0.5), 0.5)
        y += 1.05
    node(s, MX, 6.0, WW, 0.7, [[("注意　", {"bold": True, "color": C["amber"]}),
                                 ("觀察性資料、單一醫院、比較了多個分組：這是初步證據，還不是定論", {"color": C["white"]})]],
         fill=C["wine"], line_color=None, size=17, name="注意")

    # ------------------------------------------------------------ 3 資料
    log = R["cleaning_log_v2"]
    sal = [int(x) for x in re.search(r"補救性移植）共 (\d+) 人：Initial CT 註記 (\d+) 人", log).groups()]
    for k in ("新檔 252 人", "重複紀錄 222 列", "互相矛盾 13 人", "分數表同時有切除編號 35 人"):
        check(k in log, f"cleaning_log_v2.md 應有「{k}」")
    s = D.wide(f"資料改了什麼：移植組主分析從 45 人增加到 {al['n1']} 人", src="outputs/cleaning_log_v2.md，analysis/24_clean_v2.py",
               notes=("新的移植檔有 252 人，比原本多 90 人。"
                      f"主分析要符合 Milan、肝功能 Child-Pugh A、年代和切除組重疊，而且以前沒有切除過。條件都符合的從 45 人增加到 {al['n1']} 人，死亡從 13 人變 {al['e1']} 人。"
                      f"以前切除過、復發後才移植的人，屬於先切除的策略，不能算直接移植。我們用李醫師分數表裡同時有兩個編號的人，又多找出 {sal[0] - sal[1]} 位這樣的病人，主分析全部排除。"
                      "切除組有 222 筆重複的紀錄，這次移除了，這個問題是 Data-health 版本先發現的。"
                      "存活編碼已經確認：移植檔 1 是存活，切除檔 1 是死亡，兩邊相反。我們原本就是這樣處理，所以之前的結果沒有算反。"
                      "但是移植檔有兩個死亡欄位，有 13 個人互相矛盾。我們先採用比較保守的算法：任何一欄說死亡就算死亡。後面會看到，只用其中一欄，結論也一樣。"))
    table(s, MX, 1.8, [3.1, 2.6, 2.9, 3.73], [
        ["", "原本", "修訂後", "說明"],
        ["移植組總人數", "162", "252", "新檔，含原本的 162 人"],
        ["移植組主分析", "45（死亡 13）", f"{al['n1']}（死亡 {al['e1']}）", ["Milan 內、Child-Pugh A、", "沒切除過、2005–2018 年"]],
        ["移植前曾切除的人", "只看 CT 欄的註記", f"共排除 {sal[0]} 人", f"分數表有兩個編號，多找出 {sal[0] - sal[1]} 人"],
        ["切除組重複紀錄", "沒有處理", "移除 222 列", "Data-health 版本先發現"],
        ["存活編碼 OS_code", "移植 1 = 存活", "相同，已確認", "切除組相反：1 = 死亡"],
        ["兩個死亡欄位矛盾", "沒有發現", "13 人", "任一欄死亡就算死亡，待確認"]],
        row_hs=[0.45] + [0.73] * 6, size=16, head_size=14, aligns=["l", "c", "c", "l"], bold_cols=(0,), hi_rows=(2,), name="資料的改變")

    # ------------------------------------------------------------ 4 舊分數
    dcell = {(p, o): [x.strip() for x in re.search(rf"\| {p} \| 醫師實際分數 \| {re.escape(o)} \|(.+)\|", R["groups_v2"]).group(1).split("|")]
             for p in ("Milan 內", "全部切除") for o in ("NTR", "任何復發", "整體存活（死亡）")}
    check(all(diff(v[3])[1] > 0 for v in dcell.values()), "用醫師實際分數比較，模型在各結局都顯著較好")
    s = D.side("只用 4 個變項，\v就比舊分數\v更能分辨風險", [
        *stat(f"+{dC[0]:.3f}", f"Milan 內的 C-index 差距\n（95% CI {dC[1]:.3f} 至 {dC[2]:.3f}）", 42),
        ("舊分數：腫瘤 > 4.5 cm 3 分；\nAFP > 100、NLR > 2.5、多顆、\n白蛋白 < 3.5 各 2 分。", {"size": 13.5}),
        ("模型：大小、多顆、AFP、ALBI，\n用連續數值，不切成有或沒有。", {"size": 13.5})],
        src="outputs/model_v2.md、groups_v2.md D 節；舊分數規則由 Data-health 版本反推",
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
            [("李醫師舊分數", (cvv(old), float(old[2]), cvv(oldA), float(oldA[2])), GREY),
             ("4 變項模型", (cvv(model), float(model[2]), cvv(modelA), float(modelA[2])), C["red"])],
            fmt="0.00", vmin=0.5, vmax=0.75, size=13, label_size=14, value_axis=False, grid=False, name="舊分數與模型的 C-index")
    rows = [["Milan 內、用醫師實際分數", "舊分數", "模型", "差（95% CI）"]]
    for o, nm in (("NTR", "不可移植復發 NTR"), ("任何復發", "任何復發"), ("整體存活（死亡）", "整體存活")):
        v = dcell[("Milan 內", o)]
        rows.append([nm, f"{float(v[1]):.2f}", f"{float(v[2]):.2f}", v[3]])
    table(s, SX, 4.35, [2.9, 1.15, 1.1, 2.83], rows, row_hs=[0.4] + [0.43] * 3, size=14.5, head_size=12.5, name="三種結局")
    text(s, SX, 6.15, SW, 0.6, [[("仍要記得　", {"bold": True, "color": C["red"]}), "0.65 是中等偏弱：適合分組，不適合單獨決定一位病人的治療。"]],
         size=14.5, name="提醒")

    # ------------------------------------------------------------ 5 分組
    a_, b_ = "### Milan 內", "### 全部切除"
    k100 = "**資料找切點，每組至少 100 人**"
    i100, j100 = R["groups_v2"].find(k100), R["groups_v2"].find("**資料找切點，每組至少 50 人**")
    cut_txt = lambda i: R["groups_v2"][i:i + 200].split("（")[1].split("）")[0]  # noqa: E731
    check(cut_txt(i100) == cut_txt(j100), "兩種最低人數得到相同切點")
    cp = re.findall(r"風險 ([\d.]+%)、([\d.]+%)", R["groups_v2"][i100:i100 + 200])[0]
    top = {q: (cells("groups_v2", a_, f"前 {q}%"), cells("groups_v2", b_, f"前 {q}%")) for q in (33, 20, 10)}
    g3 = {k: R["groups_v2"][i100:].split(f"| {k} |")[1].split("|")[0:4] for k in ("低", "中", "高", "低（驗證）", "中（驗證）", "高（驗證）")}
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

    # ------------------------------------------------------------ 6 切除 vs 移植
    s = D.wide(f"NTR 高風險者，移植的 10 年存活多 {hi['v10'][0]:.0f} 個百分點", src="圖 22、outputs/groups_v2.md B 節；Milan 內、Child-Pugh A、2005–2018 年，overlap 加權",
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
    s = D.wide(f"換 {len(sv)} 種做法檢查，高風險者移植較好的方向都一樣", src="outputs/groups_v2.md 敏感度分析，analysis/26_groups_v2.py",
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

    # ------------------------------------------------------------ 8 分區
    z = "## C. A／B／C 分區"
    zb = cmpr(z, "B（肝功能較差）")
    zc = {q: cmpr(z, f"C（腫瘤分數最高 {q}%）") for q in (50, 30, 20)}
    check(all(v["v10"][1] < 0 < v["v10"][2] for v in zc.values()), "C 區 10 年差的信賴區間都包含 0")
    s = D.wide("移植的好處跟著肝功能走，縮小 C 區也看不到好處", src="outputs/groups_v2.md B、C 節，analysis/26_groups_v2.py；Vitale 2015 的模擬研究方向相同",
               notes=("李醫師建議把一部分 C 區的人改歸到 A 區，讓 C 區集中在惡性度最高的人。我們把切點一路往上移，報告裡全部列出來，沒有挑最好看的。"
                      "左表上面三列是 C 區，也就是肝功能好的人。縮小之後，移植還是沒有明顯比較好。C 區的移植病人越來越少，信賴區間非常寬，所以也不能說移植一定沒有用。"
                      f"相對的，B 區，也就是肝功能較差的人，十年的差距是 {zb['v10'][0]:.0f} 個百分點，信賴區間不包含 0。"
                      f"右邊把 NTR 風險和肝功能一起看：高風險又肝功能較差的人，差 {hp['v10'][0]:.0f} 個百分點；高風險但肝功能好的只差 {hg['v10'][0]:.0f}；"
                      f"肝功能較差但風險不高的人，差 {lp['v10'][0]:.0f}，也看不到好處。所以兩個條件都成立的人，最可能受益。"
                      f"正式的檢定也一樣：移植的好處隨 ALBI 改變，p 值 {ap:.3f}；隨腫瘤分數改變，p 值 {tp:.2f}，不顯著。"
                      "也就是說，前面看到高風險的人適合移植，主要和肝功能有關，而不是腫瘤比較惡性。"
                      "這在臨床上說得通：移植同時換掉了病肝。文獻 Vitale 2015 的模擬研究也是同樣的方向。"
                      "要注意，這是分組再分組，高風險又肝功能較差的移植病人只有 " + hp["n1"] + " 位，只能當成下一步要驗證的假說。"))
    cell = lambda nm, v: [nm, f"{v['n0']}／{v['n1']}", two(v["d5"]), two(v["d10"])]  # noqa: E731
    table(s, MX, 1.8, [3.55, 1.35, 1.35, 1.4], [
        ["分區", "切除／移植", "5 年差", "10 年差"],
        cell("C：腫瘤分數最高 50%", zc[50]), cell("C：縮小到最高 30%", zc[30]), cell("C：縮小到最高 20%", zc[20]),
        cell("B：肝功能較差", zb)],
        row_hs=[0.42] + [0.7] * 4, size=15.5, head_size=12.5, hi_rows=(4,), name="分區結果")
    text(s, MX, 5.08, 7.65, 0.55, "移植 − 切除的加權存活（百分點）與 95% CI。Milan 內、Child-Pugh A。\nC 區 = ALBI 1 級；B 區 = ALBI 2–3 級。腫瘤分數：大小、多顆、AFP。", size=12, color=C["muted"], name="表格說明")
    rx = 8.6
    text(s, rx, 1.8, W - MX - rx, 0.35, "NTR 風險和肝功能一起看", size=15, bold=True, name="右表標題")
    mix = lambda a, b: [(a, {"bold": True, "size": 14}), (b, {"size": 12, "color": C["muted"], "bold": False})]  # noqa: E731
    table(s, rx, 2.22, [1.8, 1.15, 1.28], [["", "切除／移植", "10 年差"],
                                           [mix("高風險", "肝功能較差"), f"{hp['n0']}／{hp['n1']}", two(hp["d10"])],
                                           [mix("高風險", "肝功能好"), f"{hg['n0']}／{hg['n1']}", two(hg["d10"])],
                                           [mix("低、中風險", "肝功能較差"), f"{lp['n0']}／{lp['n1']}", two(lp["d10"])]],
          row_hs=[0.42] + [0.64] * 3, size=15, head_size=12.5, hi_rows=(1,), name="高風險依肝功能")
    text(s, rx, 4.72, W - MX - rx, 1.0, [{"runs": [("移植的好處隨什麼改變？", {"bold": True})], "after": 3}, f"肝功能（ALBI）：p = {ap:.3f}，顯著", f"腫瘤分數：p = {tp:.2f}，不顯著"],
         size=14, line=1.05, name="交互作用")
    node(s, MX, 5.8, WW, 0.85, [[("初步建議　", {"bold": True, "color": C["red"]}), "NTR 高風險，而且 ALBI 2–3 級的人，最值得優先討論直接移植"]],
         fill=C["tint"], line_color=None, size=18, name="建議")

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
    D.save(out_path)
    return out_path


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else OUT
    if any(k in target.name for k in ("課程簡報", "補充投影片", "簡要版")):
        raise SystemExit("輸出檔名不可以是既有的簡報。")
    print(f"已輸出：{build(target)}")
