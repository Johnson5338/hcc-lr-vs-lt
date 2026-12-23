"""
01_clean_lr.py — 清理切除組（LR）結構化資料，產生分析用資料表。

輸入：臨床HCC手術病患 去識別化.xlsx（sheet: Merged_Data）
輸出：data_clean/lr_clean.csv、outputs/cleaning_log.md

這份檔案由兩個來源合併（見檔案內 Notes 工作表），兩邊的編碼不一致。
以下每一條規則都是從資料本身推得，建模前請和臨床醫師確認（見 cleaning_log.md）。

來源判斷
  年齡（Agen）是整數 → 來源 Y（約 2013–2018 手術）；有小數 → 來源 X（約 2002–2012）。
  依據：重複的 case No 在兩邊是不同病人（年齡、性別、AFP 都不同），且兩組的編碼型態截然不同。

性別
  X：0 = 男、1 = 女；Y：1 = 男、2 = 女（兩組男性比例都約 77–80%，符合肝癌族群）。
  0 只出現在 X 編碼、2 只出現在 Y 編碼，所以 0→男、2→女 不受來源判斷影響；1 依來源決定。

HBsAg / Anti-HCV
  兩種編碼：{0 陰、1 陽} 與 {1 陽、2 陰、3 未檢/不明}。
  用影像組的 Hepatitis status 交叉驗證（HBsAg 1 + HCV 2 → B 肝；2 + 1 → C 肝）。
  兩種編碼裡 1 都是陽性 → 1→陽、0/2→陰、3→缺值。

腫瘤大小
  字母 = 第幾顆腫瘤（A–E = 第 1–5 顆），數字 = 軸（1 長徑、2 短徑、3 第三軸）。
  TTV_preOP = Σ 0.52 × 長徑 × 短徑²（cm³），已用單顆腫瘤逐筆驗證。
  來源 X 有一部分以 mm 記錄：用 TTV / (0.52·A1·A2²) ≈ 0.001 判定為 mm 並換算成 cm。
  第 2 顆腫瘤的長徑欄位（Pre_tumorB1）在合併檔中遺失 → 用 TTV 反推：
      B1 = (TTV − 其他腫瘤體積) / (0.52 · B2²)

存活時間
  來源 Y 中 DFS_code = 0（未復發）的 DFS_month 幾乎都是 0 → 以 OS_month（最後追蹤時間）當作設限時間。
  OS_code：0 存活、1 死亡、2（只在 X，48 人，OS 中位數較短）暫視為死亡、9 暫視為存活但失聯（設限）。

P2（不可移植復發，NTR）競爭風險事件
  event = 0 設限；1 = 復發且超出 Milan（NTR）；2 = 復發但仍在 Milan 內（可補救移植）；
  3 = 無復發即死亡。
  有復發但 RecurBeyondMilan_01 缺值者標為 event_type_unknown，主分析排除（另做敏感度分析）。
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "臨床HCC手術病患 去識別化.xlsx"
OUT_CSV = ROOT / "data_clean" / "lr_clean.csv"
OUT_LOG = ROOT / "outputs" / "cleaning_log.md"

log: list[str] = []


def note(msg: str) -> None:
    log.append(msg)
    print(msg)


def to_num(s: pd.Series) -> pd.Series:
    """'**2.5'、'3,99'、'5l.4'、'<2'、空白 → 數字；'<x' 取 x/2（低於偵測下限）。"""
    t = s.astype(str).str.strip()
    t = t.str.replace("**", "", regex=False).str.replace(",", ".", regex=False)
    below = t.str.startswith("<")
    v = pd.to_numeric(t.str.lstrip("<"), errors="coerce")
    v[below] = v[below] / 2
    return v


def main() -> None:
    raw = pd.read_excel(SRC, sheet_name="Merged_Data")
    df = pd.DataFrame(index=raw.index)
    note(f"# 切除組資料清理紀錄\n\n原始列數：{len(raw)}")

    # ---------- 來源 ----------
    src = np.where((raw["Agen"] % 1) == 0, "Y", "X")
    df["source"] = src
    df["case_no"] = raw["case No"].astype("string").str.replace("**", "", regex=False)
    df["pid"] = df["source"] + "_" + df["case_no"]
    note(f"- case No 缺值：{df['case_no'].isna().sum()} 列（無法回溯原始病歷號，但不影響分析）")
    note(f"- 來源 X（年齡有小數）{(src == 'X').sum()} 列；來源 Y（整數年齡）{(src == 'Y').sum()} 列")
    dup = df["pid"].notna() & df["pid"].duplicated(keep=False)
    note(f"- (來源, case No) 重複：{dup.sum()} 列（同一來源內同編號，若有則標記 `dup_id`）")
    df["dup_id"] = dup.astype(int)

    # ---------- 人口學 ----------
    df["age"] = raw["Agen"]
    sex = raw["Sex"]
    male = np.select([sex == 0, sex == 2, (sex == 1) & (df["source"] == "X"), (sex == 1) & (df["source"] == "Y")],
                     [1, 0, 0, 1], default=np.nan)
    df["male"] = male
    note(f"- 性別：男性比例 {np.nanmean(male):.1%}")

    def hep(code: pd.Series) -> pd.Series:
        return code.map({1: 1.0, 0: 0.0, 2: 0.0, 3: np.nan})

    df["hbv"] = hep(raw["HBsAg"])
    df["hcv"] = hep(raw["Anti-HCV"])
    note(f"- HBsAg 陽性 {df['hbv'].mean():.1%}（缺 {df['hbv'].isna().sum()}）；Anti-HCV 陽性 {df['hcv'].mean():.1%}（缺 {df['hcv'].isna().sum()}）")

    # ---------- 檢驗 ----------
    labs = {
        "child_pugh": "Child Pugh score", "platelet": "Platelet (×10^9/L)", "wbc": "White blood cell (×109/L)",
        "neut_pct": "Ratio of Neutrophil (%)", "lymph_pct": "Ratio of Lymphocyte (%)", "mono_pct": "ratio of monocyte",
        "icg_r15": "ICG_R15_percent", "bilirubin": "Bil-T", "ast": "AST", "alt": "ALT", "albumin": "Alb",
        "inr": "INR", "afp": "PreopAFP",
    }
    for k, c in labs.items():
        df[k] = to_num(raw[c])
    # WBC 單位不一致（有些 ×10^9/L、有些 /µL）
    big_wbc = df["wbc"] > 300
    df.loc[big_wbc, "wbc"] = df.loc[big_wbc, "wbc"] / 1000
    note(f"- WBC：{big_wbc.sum()} 筆以 /µL 記錄，已換算為 ×10^9/L")
    df.loc[df["platelet"] <= 0, "platelet"] = np.nan
    df["log_afp"] = np.log10(df["afp"].clip(lower=1))
    df["nlr"] = df["neut_pct"] / df["lymph_pct"].replace(0, np.nan)
    # ALBI = log10(bilirubin µmol/L)·0.66 + albumin(g/L)·(−0.085)
    df["albi"] = np.log10(df["bilirubin"] * 17.1) * 0.66 + (df["albumin"] * 10) * -0.085

    # ---------- 腫瘤大小 ----------
    T = {c: to_num(raw[c]) for c in raw.columns if c.replace(" ", "").lower().startswith("pre_tumor")}
    A1, A2 = T["Pre_TumorA1"], T["Pre_tumorA2"]
    B2, C1, C2, D1, D2, E1, E2 = (T[k] for k in ["Pre_tumorB2", "Pre_tumorC1", "Pre_tumorC2", "Pre_tumorD1",
                                                  "Pre_tumor D2", "Pre_tumorE1", "Pre_tumorE2"])
    ttv = raw["TTV_preOP"]
    n_tum = raw["PreOP_number"]

    ratio = ttv / (0.52 * A1 * A2 ** 2)
    is_mm = (ratio < 0.01) | (ratio.isna() & (A1 > 25))
    note(f"- 腫瘤大小以 mm 記錄（TTV 比值 ≈ 0.001，或無 TTV 且 A1 > 25）：{is_mm.sum()} 列，已換算為 cm")
    amb = ratio.isna() & A1.between(8, 25) & (df["source"] == "X")
    note(f"- 單位無法確認（來源 X、無 TTV、A1 介於 8–25）：{amb.sum()} 列，暫視為 cm 並標記 `size_unit_uncertain`")
    df["size_unit_uncertain"] = amb.astype(int)
    f = np.where(is_mm, 0.1, 1.0)
    A1, A2, B2, C1, C2, D1, D2, E1, E2 = (x * f for x in (A1, A2, B2, C1, C2, D1, D2, E1, E2))
    ttv_cm = ttv.copy()  # TTV 本身已是 cm³

    vol = lambda L, W: (0.52 * L * W ** 2).fillna(0)
    other = vol(A1, A2) + vol(C1, C2) + vol(D1, D2) + vol(E1, E2)
    B1 = (ttv_cm - other) / (0.52 * B2 ** 2)
    B1 = B1.where((n_tum >= 2) & (B2 > 0) & (B1 >= B2 * 0.95) & (B1 < 30))
    note(f"- 第 2 顆腫瘤長徑 B1 由 TTV 反推成功：{B1.notna().sum()} / {((n_tum >= 2) & (B2 > 0)).sum()} 列（其餘以 B2 當下限）")

    df["n_tumor"] = n_tum
    df["size1_cm"] = A1
    df["size2_cm"] = B1.fillna(B2)          # 反推不到時以短徑當下限
    df["size2_is_lower_bound"] = (B1.isna() & B2.notna()).astype(int)
    df["size3_cm"] = C1
    df["max_size_cm"] = df[["size1_cm", "size2_cm", "size3_cm"]].max(axis=1)
    df["sum_size_cm"] = df[["size1_cm", "size2_cm", "size3_cm"]].sum(axis=1, min_count=1)
    df["ttv_cm3"] = ttv_cm
    df["log_ttv"] = np.log10(ttv_cm.clip(lower=0.01))

    # Milan（術前影像；本檔沒有術前血管侵犯資訊，只看大小與顆數）
    n = df["n_tumor"]
    single_ok = (n == 1) & (df["size1_cm"] <= 5)
    multi_ok = n.between(2, 3) & (df[["size1_cm", "size2_cm", "size3_cm"]].fillna(0).max(axis=1) <= 3)
    milan = np.where(n.isna() | df["size1_cm"].isna(), np.nan, (single_ok | multi_ok).astype(float))
    df["milan_in"] = milan
    note(f"- 術前符合 Milan（大小＋顆數）：{np.nansum(milan):.0f} / {np.isfinite(milan).sum()} 列；"
         f"顆數或大小缺值 {np.isnan(milan).sum()} 列")
    # Up-to-7（最大腫瘤 cm + 顆數 ≤ 7），作為延伸標準
    df["up_to_7"] = df["max_size_cm"] + df["n_tumor"]

    # ---------- 結果 ----------
    dfs_code = raw["DFS_code"].where(raw["DFS_code"].isin([0, 1]))
    os_code = raw["OS_code"]
    df["death"] = os_code.map({0: 0, 1: 1, 2: 1, 9: 0})
    df["os_month"] = raw["OS_month"]
    # 檔案沒有手術日期：以「最後追蹤日 − OS 月數」推回手術年份（年代校正用）
    fu = pd.to_datetime(raw["Last_followup_date"], errors="coerce")
    op = fu - pd.to_timedelta(pd.to_numeric(raw["OS_month"], errors="coerce") * 30.4375, unit="D")
    df["op_year"] = op.dt.year + (op.dt.dayofyear - 1) / 365.25
    note(f"- 手術年份（由最後追蹤日回推）：{df['op_year'].min():.0f}–{df['op_year'].max():.0f}，"
         f"缺值 {df['op_year'].isna().sum()} 列")
    dfs_m = raw["DFS_month"].copy()
    fix = (dfs_code == 0) & (dfs_m.fillna(0) <= 0.1)
    dfs_m[fix] = raw.loc[fix, "OS_month"]
    note(f"- 未復發但 DFS_month = 0：{fix.sum()} 列，改用 OS_month 當設限時間")
    df["recur"] = dfs_code
    df["dfs_month"] = dfs_m
    bm = raw["RecurBeyondMilan_01"]

    # P2 競爭風險事件
    ev = pd.Series(np.nan, index=raw.index)
    ev[(dfs_code == 1) & (bm == 1)] = 1
    ev[(dfs_code == 1) & (bm == 0)] = 2
    ev[(dfs_code == 0) & (df["death"] == 1)] = 3
    ev[(dfs_code == 0) & (df["death"] == 0)] = 0
    df["ntr_event"] = ev  # 0 設限 / 1 NTR / 2 可移植復發 / 3 無復發死亡
    df["event_type_unknown"] = ((dfs_code == 1) & bm.isna()).astype(int)
    df["ntr_time"] = df["dfs_month"]
    inconsistent = (dfs_code == 0) & (bm == 1)
    note(f"- 未復發卻標記超出 Milan 復發：{inconsistent.sum()} 列（視為未復發，請確認）")
    note(f"- 復發但不知是否超出 Milan：{df['event_type_unknown'].sum()} 列 → 主分析排除")
    bad_time = df["ntr_time"].isna() | (df["ntr_time"] < 0)
    note(f"- 存活時間缺值或為負：{bad_time.sum()} 列")
    df["time_bad"] = bad_time.astype(int)

    vc = df["ntr_event"].value_counts(dropna=False).sort_index()
    note("\n事件分布（全部列）：" + "、".join(f"{k}: {v}" for k, v in vc.items()))

    OUT_CSV.parent.mkdir(exist_ok=True)
    OUT_LOG.parent.mkdir(exist_ok=True)
    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    OUT_LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    note(f"\n已寫出 {OUT_CSV.relative_to(ROOT)}（{df.shape[0]} 列 × {df.shape[1]} 欄）")


if __name__ == "__main__":
    main()
