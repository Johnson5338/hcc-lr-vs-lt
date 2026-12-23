"""
04_clean_lt.py — 清理移植組（肝臟移植 去識別化資料.xlsx），欄位名稱與切除組 lr_clean.csv 對齊。

輸出：data_clean/lt_clean.csv、outputs/cleaning_log_lt.md

判斷依據（需和臨床醫師確認）：
  OS_code     1 = 存活、0 = 死亡（和切除組相反）。依據：OS_code = 1 的最後追蹤日 90% 落在 2026 年。
  性別        1 = 男、2 = 女（男性 84%，與切除組 78% 相近）。
  WBC         /µL 與 10^9/L 混用：> 300 者除以 1000（與切除組相同規則）。
  AFP         "<2" 以 1 代入，"." 當缺值。
  腫瘤        Initial CT 的 Tumor1–3 長短徑（cm）＋ CT number（顆數）；TTV 已是 cm³。
              CT number = 0 或缺值 → 腫瘤負荷未知；"x(切過)" → 先前切除過（補救性移植）。
  Child pts   全部 5–6 分（Child A），所以只有 Child-Pugh 5 vs 6 的差別。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "肝臟移植 去識別化資料.xlsx"
OUT_CSV = ROOT / "data_clean" / "lt_clean.csv"
OUT_LOG = ROOT / "outputs" / "cleaning_log_lt.md"
log: list[str] = ["# 移植組清理紀錄\n"]


def note(msg: str) -> None:
    print(msg)
    log.append(msg)


def num(s: pd.Series, lt_value: float | None = None) -> pd.Series:
    t = s.astype(str).str.strip()
    if lt_value is not None:
        t = t.where(~t.str.startswith("<"), str(lt_value))
    return pd.to_numeric(t, errors="coerce")


def main() -> None:
    raw = pd.read_excel(RAW)
    raw.columns = [c.strip() for c in raw.columns]
    note(f"原始資料：{raw.shape[0]} 列 × {raw.shape[1]} 欄\n")
    df = pd.DataFrame({"lt_no": raw["No."]})

    # ---------- 術前臨床 ----------
    df["age"] = raw["age"]
    df["male"] = (raw["性別"] == 1).astype(int)
    df["hbv"] = (raw["HBsAg"] == 1).astype(int)
    df["hcv"] = (raw["Anti-HCV"] == 1).astype(int)
    df["bmi"] = raw["BW"] / (raw["BH"] / 100) ** 2
    df["afp"] = num(raw["AFP_preLT"], lt_value=1)
    df["log_afp"] = np.log10(df["afp"].clip(lower=1))
    df["platelet"] = raw["Platelets"]
    df["wbc"] = raw["WBC"].where(raw["WBC"] <= 300, raw["WBC"] / 1000)  # /µL 與 10^9/L 混用
    df["nlr"] = raw["N/L"]
    df["inr"] = raw["INR"]
    df["albumin"] = raw["albumin"]
    df["bilirubin"] = raw["Bil. T"]
    df["albi"] = np.log10(df["bilirubin"] * 17.1) * 0.66 + (df["albumin"] * 10) * -0.085
    df["creatinine"] = raw["Creatinine"]
    df["meld"] = raw["MELD(我算)"]
    df["child_pugh"] = raw["Child pts"]
    df["ascites"] = (raw["Ascites"] == 2).astype(int)  # Child-Pugh 腹水分數 2 = 有
    note(f"- AFP 缺值 {df['afp'].isna().sum()}、血小板缺值 {df['platelet'].isna().sum()}、"
         f"Child-Pugh 5 分 {(df.child_pugh == 5).sum()} / 6 分 {(df.child_pugh == 6).sum()}")

    # ---------- 移植相關 ----------
    lobe = raw["Lobe"].astype(str).str.strip().str.lower()
    df["graft"] = lobe.map({"r": "活體右葉", "l": "活體左葉", "whole": "大愛全肝"})
    df["grwr_pct"] = raw["GRWR"] * 100
    init_ct = raw["Initial CT"].astype(str)
    df["salvage_lt"] = init_ct.str.contains("切").astype(int)
    note(f"- 移植肝：{df.graft.value_counts().to_dict()}；Initial CT 註記「切過」（先前切除）：{df.salvage_lt.sum()} 人")

    # ---------- 腫瘤負荷（Initial CT） ----------
    n = raw["CT number"]
    sizes = raw[["Tumor1L", "Tumor2L", "Tumor3L"]]
    df["n_tumor"] = n.where(n > 0)
    df["size1_cm"] = raw["Tumor1L"]
    df["max_size_cm"] = sizes.max(axis=1)
    df["ttv_cm3"] = raw["TTV"].where(raw["TTV"] > 0)
    df["log_ttv"] = np.log10(df["ttv_cm3"])
    known = df["n_tumor"].notna() & df["max_size_cm"].notna()
    single_ok = (df.n_tumor == 1) & (df.max_size_cm <= 5)
    multi_ok = df.n_tumor.between(2, 3) & (df.max_size_cm <= 3)
    df["milan_in"] = np.where(known, (single_ok | multi_ok).astype(float), np.nan)
    df["multi_tumor"] = (df["n_tumor"] > 1).astype(float).where(df["n_tumor"].notna())
    note(f"- 腫瘤負荷已知 {known.sum()} 人：符合 Milan {int(np.nansum(df.milan_in))}、超出 {int((df.milan_in == 0).sum())}；"
         f"未知 {(~known).sum()} 人（CT number = 0：{(n == 0).sum()}，無 CT 資料：{n.isna().sum()}）")

    # Metroticket 2.0 標準（Mazzaferro 2018，5 年 HCC 相關存活約 70% 的界線）：
    # AFP < 200 且（最大徑 cm + 顆數）≤ 7；AFP 200–399 且 ≤ 5；AFP 400–999 且 ≤ 4；AFP ≥ 1000 不符合
    s = df["max_size_cm"] + df["n_tumor"]
    a = df["afp"]
    mt = np.select([a < 200, a < 400, a < 1000], [s <= 7, s <= 5, s <= 4], default=False)
    df["metroticket_in"] = np.where(s.notna() & a.notna(), mt.astype(float), np.nan)

    # ---------- 結果 ----------
    op = pd.to_datetime(raw["OP  Date"] if "OP  Date" in raw else raw["OP Date"])
    fu = pd.to_datetime(raw["Last f/u or Expire"])
    df["op_year"] = op.dt.year + (op.dt.dayofyear - 1) / 365.25
    df["death"] = (raw["OS_code"] == 0).astype(int)
    os_m = raw["OS_month"].copy()
    miss = os_m.isna()
    os_m[miss] = (fu[miss] - op[miss]).dt.days / 30.4375
    df["os_month"] = os_m
    note(f"- OS_month 缺值 {miss.sum()} 列，以（最後追蹤日 − 手術日）補上")
    note(f"- 死亡 {df.death.sum()} / {len(df)}；手術年份 {df.op_year.min():.0f}–{df.op_year.max():.0f}；"
         f"追蹤中位數 {df.os_month.median():.0f} 個月")
    note("- 檔案沒有移植後復發欄位，P3（移植後復發）無法直接建模；改用 Metroticket 2.0 標準當替代")

    OUT_CSV.parent.mkdir(exist_ok=True)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    OUT_LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    note(f"\n已寫出 {OUT_CSV.relative_to(ROOT)}（{df.shape[0]} 列 × {df.shape[1]} 欄）")


if __name__ == "__main__":
    main()
