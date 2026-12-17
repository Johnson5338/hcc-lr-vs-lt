"""
24_clean_v2.py — 第二版資料：新移植檔（252 人）、切除組去重複、李醫師舊分數。

輸入：HCC_transplant_deidentified.xlsx、Old_score_matched.xlsx、臨床HCC手術病患 去識別化.xlsx、data_clean/lr_clean.csv（01 產生）
輸出：data_clean/lt_clean_v2.csv、data_clean/lr_clean_v2.csv、outputs/cleaning_log_v2.md

移植組死亡定義（李醫師團隊 2026-12-16 確認 OS_code：移植 0 = 死亡、1 = 存活；切除 0 = 存活、1 = 死亡）
  檔案另有 mortality 欄（1 = 死亡），和 OS_code 有 13 人互相矛盾，待醫師確認。
  主分析：任一欄顯示死亡就算死亡（對移植較不利，較保守）；OS_code 寫存活、mortality 寫死亡者，有死亡日期就用死亡日期。
  death_oscode、death_mort 保留只看單一欄位的版本，供敏感度分析。
補救性移植（先切除、之後才移植）不算直接移植，存活比較時排除。兩個來源任一個成立就算：
  Initial CT 欄註記「切」；或李醫師的分數表同時列出切除與移植編號（切除日期都早於移植）。
切除組去重複（做法取自 Data-health 版本）
  10 個臨床數值至少 8 個有值，且這 10 個數值、DFS_month、OS_month 全部相同 → 同一筆紀錄；保留復發型態已知的那一筆。
舊分數規則（由醫師的實際分數反推；取自 Data-health 版本並在這裡重新驗證）
  最大腫瘤 > 4.5 cm 3 分；AFP > 100、NLR > 2.5、多顆、白蛋白 < 3.5 各 2 分；缺值算 0 分。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
DC = ROOT / "data_clean"
FP = ["Platelet (×10^9/L)", "PreopAFP", "Pre_TumorA1", "TTV_preOP", "AST", "ALT", "Alb", "Bil-T", "ICG_R15_percent", "INR"]
log = ["# 第二版資料清理紀錄\n"]


def note(m: str) -> None:
    print(m)
    log.append(m)


def num(s: pd.Series) -> pd.Series:
    t = s.astype(str).str.strip().str.replace("*", "", regex=False).str.replace(",", ".", regex=False)
    b = t.str.startswith("<")
    v = pd.to_numeric(t.str.lstrip("<"), errors="coerce")
    return v.where(~b, v / 2)


def old_score(size, afp, nlr, n_tumor, albumin) -> pd.Series:
    p = lambda c: c.fillna(False).astype(int)  # noqa: E731
    return 3 * p(size > 4.5) + 2 * p(afp > 100) + 2 * p(nlr > 2.5) + 2 * p(n_tumor >= 2) + 2 * p(albumin < 3.5)


def clean_lt() -> pd.DataFrame:
    r = pd.read_excel(ROOT / "HCC_transplant_deidentified.xlsx")
    r.columns = [str(c).strip() for c in r.columns]
    note(f"## 移植組\n\n- 新檔 {len(r)} 人（舊檔 162 人都在裡面，共同欄位數值相同）")
    d = pd.DataFrame({"lt_no": r["No."], "age": r["age"], "male": (r["性別"] == 1).astype(int),
                      "hbv": (r["HBsAg"] == 1).astype(int), "hcv": (r["Anti-HCV"] == 1).astype(int)})
    d["afp"] = num(r["AFP_preLT"])
    d["log_afp"] = np.log10(d.afp.clip(lower=1))
    d["platelet"] = num(r["Platelets"])
    w = num(r["WBC"])
    d["wbc"] = w.where(w <= 300, w / 1000)
    d["nlr"] = num(r["N/L"])
    d["inr"], d["albumin"], d["bilirubin"] = num(r["INR"]), num(r["albumin"]), num(r["Bil. T"])
    d["albi"] = np.log10(d.bilirubin * 17.1) * 0.66 - 0.85 * d.albumin
    d["meld"], d["child_pugh"] = num(r["MELD(我算)"]), num(r["Child pts"])
    raw = r["Initial CT (raw entry)"].astype(str)
    # 「切之前／切術前」的註記代表這次 CT 之後曾切除；同樣屬於補救性移植
    d["salvage_note"] = raw.str.contains("切").astype(int)
    d["prior_local"] = raw.str.contains("RFA|TACE|PEIT|塞過").astype(int)
    d["initial_ct"] = r["CT source"].str.startswith("Initial").astype(int)
    n = num(r["CT number"])
    d["n_tumor"] = n.where(n > 0)
    size = pd.concat([num(r[f"Tumor{k}L"]) for k in (1, 2, 3)], axis=1)
    d["max_size_cm"] = size.max(axis=1)
    ttv = num(r["TTV"])
    d["log_ttv"] = np.log10(ttv.where(ttv > 0).clip(lower=0.01))
    known = d.n_tumor.notna() & d.max_size_cm.notna()
    ok = ((d.n_tumor == 1) & (d.max_size_cm <= 5)) | (d.n_tumor.between(2, 3) & (d.max_size_cm <= 3))
    d["milan_in"] = np.where(known, ok.astype(float), np.nan)
    d["multi_tumor"] = (d.n_tumor >= 2).astype(float).where(d.n_tumor.notna())

    op, fu = pd.to_datetime(r["OP  Date"] if "OP  Date" in r else r["OP Date"]), pd.to_datetime(r["Last f/u or Expire"], errors="coerce")
    fu = fu.where(fu > op)
    old = pd.to_datetime(r["Last f/u or Expired (舊資料)"], errors="coerce")
    fix = (r["OS_code"] == 1) & (r["mortality (舊資料)"] == 1)
    d["op_year"] = op.dt.year + (op.dt.dayofyear - 1) / 365.25
    d["death_oscode"] = (r["OS_code"] == 0).astype(float).where(r["OS_code"].notna())
    d["os_month_oscode"] = (fu - op).dt.days / 30.4375
    d["death"] = d.death_oscode.where(~fix, 1.0)
    d["os_month"] = (fu.where(~fix, old.fillna(fu)) - op).dt.days / 30.4375
    d["death_mort"] = r["mortality (舊資料)"].astype(float)
    ct = pd.to_datetime(raw.str.extract(r"^(\d{8}|\d{4}-\d{2}-\d{2})")[0].str.replace("-", ""), format="%Y%m%d", errors="coerce")
    d["ct_to_lt_month"] = ((op - ct).dt.days / 30.4375).where(d.initial_ct == 1)
    late = (r["OS_code"] == 0) & (r["mortality (舊資料)"] == 0)
    bad = d.death.isna() | d.os_month.isna()
    note(f"- 沒有追蹤資料 {int(bad.sum())} 人，存活分析排除")
    note(f"- 兩個死亡欄位互相矛盾 {int(fix.sum() + late.sum())} 人（請醫師確認）：OS_code 存活、mortality 死亡 {int(fix.sum())} 人（其中 {int((fix & old.notna()).sum())} 人有死亡日期）；"
         f"OS_code 死亡、mortality 存活 {int(late.sum())} 人")
    note(f"- 死亡人數：任一欄 {int(d.death.sum())} 人（主分析）、只看 OS_code {int(d.death_oscode.sum())} 人、只看 mortality {int(d.death_mort.sum())} 人")
    note(f"- Child-Pugh A {int((d.child_pugh <= 6).sum())} 人、B {int(d.child_pugh.between(7, 9).sum())} 人、C {int((d.child_pugh >= 10).sum())} 人")
    note(f"- 符合 Milan {int((d.milan_in == 1).sum())} 人；只有移植前 CT（沒有治療前 CT）{int((d.initial_ct == 0).sum())} 人")
    note("- 檔案仍沒有移植後復發欄位（Notes 提到有復發日期，但工作表裡找不到）")
    d["old_score"] = old_score(d.max_size_cm, d.afp, d.nlr, d.n_tumor, d.albumin)
    return d


def clean_lr() -> pd.DataFrame:
    raw = pd.read_excel(ROOT / "臨床HCC手術病患 去識別化.xlsx", sheet_name="Merged_Data")
    d = pd.read_csv(DC / "lr_clean.csv")
    assert len(raw) == len(d)
    d["lr_row"] = d.index
    f = pd.DataFrame({c: num(raw[c]) for c in FP + ["DFS_month", "OS_month"]})
    enough = f[FP].notna().sum(axis=1) >= 8
    order = d.event_type_unknown.sort_values(kind="stable").index            # 復發型態已知者優先保留
    dup = f.loc[order].duplicated().reindex(d.index) & enough
    d["dup"] = dup.astype(int)
    note(f"\n## 切除組\n\n- 重複紀錄 {int(dup.sum())} 列（Milan 內 {int((dup & (d.milan_in == 1)).sum())} 列），分析時移除")
    note(f"- OS_code：0 = 存活、1 = 死亡（已確認）；2（{int((raw.OS_code == 2).sum())} 人）視為死亡、9（{int((raw.OS_code == 9).sum())} 人）視為失聯設限，仍待確認")
    d["old_score"] = old_score(d.max_size_cm, d.afp, d.nlr, d.n_tumor, d.albumin)
    return d


def match_score(lr: pd.DataFrame, lt: pd.DataFrame) -> None:
    s = pd.read_excel(ROOT / "Old_score_matched.xlsx")
    s.columns = ["rc", "rrow", "tc", "trow", "opd", "score"]
    s["k"] = s.index
    r = s[s.rc.notna()].copy()
    r["rc"], r["opd"] = r.rc.astype(str).str.split(";"), r.opd.astype(str).str.split(";")
    r = r.explode(["rc", "opd"])
    r["rc"] = pd.to_numeric(r.rc.str.strip(), errors="coerce")
    o = pd.to_datetime(r.opd.str.strip(), errors="coerce")
    r["y"] = o.dt.year + (o.dt.dayofyear - 1) / 365.25
    x = lr[["lr_row", "case_no", "op_year"]].copy()
    x["case_no"] = pd.to_numeric(x.case_no, errors="coerce")
    m = r.merge(x, left_on="rc", right_on="case_no")
    m["gap"] = (m.y - m.op_year).abs()
    m = m[m.gap <= 0.25].sort_values("gap").drop_duplicates(["k", "rc", "opd"]).drop_duplicates("lr_row")
    lr["old_actual"] = lr.lr_row.map(m.set_index("lr_row").score)
    both = s[s.rc.notna() & s.tc.notna()].tc
    lt["salvage_score"] = lt.lt_no.isin(both).astype(int)
    lt["salvage_lt"] = ((lt.salvage_note == 1) | (lt.salvage_score == 1)).astype(int)
    t = s[s.tc.notna()]
    lt["old_actual"] = lt.lt_no.map(t.drop_duplicates("tc").set_index("tc").score)
    q = lr[lr.old_actual.notna()]
    note(f"\n## 舊分數\n\n- 醫師的分數表 {len(s)} 人；對到切除 {len(q)} 列（手術日期差中位數 {m.gap.median() * 365:.0f} 天）、移植 {int(lt.old_actual.notna().sum())} 人")
    note(f"- 移植前曾切除（補救性移植）共 {int(lt.salvage_lt.sum())} 人：Initial CT 註記 {int(lt.salvage_note.sum())} 人、分數表同時有切除編號 {int(lt.salvage_score.sum())} 人；存活比較時排除")
    note(f"- 分數表沒有列到的移植病人 {int((~lt.lt_no.isin(t.tc)).sum())} 人，只能靠註記判斷有沒有切除過，請醫師確認")
    ex = lambda g: (g.old_actual == g.old_score).mean()  # noqa: E731
    cut = lambda g: ((g.old_actual >= 4) == (g.old_score >= 4)).mean()  # noqa: E731
    u = lt[lt.old_actual.notna()]
    note(f"- 反推規則和實際分數完全相同：切除 {ex(q):.0%}、移植 {ex(u):.0%}；以 4 分切高低的一致率：切除 {cut(q):.0%}、移植 {cut(u):.0%}")


if __name__ == "__main__":
    lt, lr = clean_lt(), clean_lr()
    match_score(lr, lt)
    lt.to_csv(DC / "lt_clean_v2.csv", index=False, encoding="utf-8-sig")
    lr.to_csv(DC / "lr_clean_v2.csv", index=False, encoding="utf-8-sig")
    (ROOT / "outputs" / "cleaning_log_v2.md").write_text("\n".join(log) + "\n", encoding="utf-8")
