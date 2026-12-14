"""
20_doctor_vs_ai.py — 醫師現有方法 vs AI 模型：在「同一批測試病人、同一結局、同一時間點」比較 AUC。

12-01 會議提到醫師方法 ROC 約 82%、AI 約 80%，但兩個數字的測試集與結局定義沒有核對過。
這支程式固定比較設定：
  測試集  來源 Y（2013–2018 年手術）、術前符合 Milan 的切除病人；AI 模型只用來源 X（2000–2012）訓練
  結局    P2 = 不可移植復發（NTR）；P1 = 任何復發
  時間點  24、60 個月的時間相依 AUC（處理設限），另附 Harrell C
  CI      配對 bootstrap 2,000 次（醫師與 AI 用同一批重抽樣）

用法
  1. 第一次執行會產生 outputs/doctor_vs_ai/test_set_template.csv（excel_row = 原始 Excel Merged_Data 的列號）。
  2. 請醫師在 doctor_score 欄填入他的方法給每位病人的分數或機率（數值越大 = 越可能復發），
     存成 outputs/doctor_vs_ai/doctor_scores.csv 或 doctor_scores.xlsx。不需要填所有人，有填的才比較。
  3. 再執行一次，結果寫到 outputs/doctor_vs_ai/results.md。
"""
import importlib.util
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sksurv.metrics import concordance_index_censored, cumulative_dynamic_auc
from sksurv.util import Surv

warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "doctor_vs_ai"
SEED = 42


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ai_predictions() -> pd.DataFrame:
    """以來源 X 訓練、預測來源 Y：P2 用 05 的模型，P1 用 08 的模型。"""
    p2, p1 = load_module("p2", "05_p2_competing.py"), load_module("p1", "08_p1_recurrence.py")
    c1 = p1.load()
    tr1, te1 = c1[c1.source == "X"], c1[c1.source == "Y"].reset_index(drop=True)
    out = te1[["lr_row", "case_no", "age", "max_size_cm", "t", "ev", "event_type_unknown"]].rename(
        columns={"t": "p1_time", "ev": "p1_event"})
    for name, feats in p1.MODELS.items():
        out[f"AI_P1_{name.split()[0]}"] = p1.at(p1.predict_cif(p1.fit_cr(tr1, feats), te1, feats), 60)
    c2 = p2.load_lr()
    tr2, te2 = c2[c2.source == "X"], c2[c2.source == "Y"].reset_index(drop=True)
    sc = te2[["lr_row", "ntr_time", "ntr_event"]].copy()
    for name, feats in p2.MODELS.items():
        sc[f"AI_P2_{name.split()[0]}"] = p2.at(p2.predict_cif(p2.fit_cr(tr2, feats), te2, feats), 60)
    out = out.merge(sc, on="lr_row", how="left")
    train = {"P1": Surv.from_arrays(event=(tr1.ev == 1).values, time=tr1.t.values),
             "P2": Surv.from_arrays(event=(tr2.ntr_event == 1).values, time=tr2.ntr_time.values)}
    return out, train


def evaluate(y_tr, t, e, score) -> dict:
    y = Surv.from_arrays(event=e, time=t)
    auc, _ = cumulative_dynamic_auc(y_tr, y, score, np.array([24, 60]))
    return {"auc24": auc[0], "auc60": auc[1], "c": concordance_index_censored(e, t, score)[0]}


def compare(df: pd.DataFrame, train: dict) -> list[str]:
    rng = np.random.default_rng(SEED)
    md = []
    for outcome, tcol, ecol, ai_cols, label in [
        ("P2", "ntr_time", "ntr_event", ["AI_P2_M0", "AI_P2_MT", "AI_P2_M1"], "不可移植復發（NTR）"),
        ("P1", "p1_time", "p1_event", ["AI_P1_M0", "AI_P1_M1"], "任何復發")]:
        d = df[df.doctor_score.notna() & df[tcol].notna()].reset_index(drop=True)
        if len(d) < 30:
            md.append(f"### {label}：有醫師分數的病人不足 30 人，略過\n")
            continue
        t, e = d[tcol].values, (d[ecol] == 1).values
        cols = ["doctor_score"] + ai_cols
        point = {c: evaluate(train[outcome], t, e, d[c].values) for c in cols}
        boot = {c: [] for c in cols}
        for _ in range(2000):
            i = rng.integers(0, len(d), len(d))
            try:
                r = {c: evaluate(train[outcome], t[i], e[i], d[c].values[i]) for c in cols}
            except ValueError:
                continue
            for c in cols:
                boot[c].append(r[c])
        md += [f"### {label}（n = {len(d)}，事件 {int(e.sum())}）\n",
               "| 方法 | AUC 24 月 (95% CI) | AUC 60 月 (95% CI) | Harrell C | 與醫師的 AUC 60 差 (95% CI) |",
               "|---|---|---|---|---|"]
        for c in cols:
            b = pd.DataFrame(boot[c])
            ci = lambda k: f"{point[c][k]:.3f} ({b[k].quantile(0.025):.2f}–{b[k].quantile(0.975):.2f})"
            if c == "doctor_score":
                diff = "—"
            else:
                dd = np.array([x["auc60"] for x in boot[c]]) - np.array([x["auc60"] for x in boot["doctor_score"]])
                diff = f"{point[c]['auc60'] - point['doctor_score']['auc60']:+.3f} ({np.percentile(dd, 2.5):+.3f} 至 {np.percentile(dd, 97.5):+.3f})"
            md.append(f"| {'醫師方法' if c == 'doctor_score' else c} | {ci('auc24')} | {ci('auc60')} | {point[c]['c']:.3f} | {diff} |")
        md.append("")
    return md


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    df, train = ai_predictions()
    template = df[["lr_row", "case_no", "age", "max_size_cm"]].copy()
    template.insert(0, "excel_row", template.pop("lr_row") + 2)  # Excel 第 1 列是標題
    template["case_no"] = template.case_no.astype("Int64")
    template["doctor_score"] = ""
    template.to_csv(OUT / "test_set_template.csv", index=False, encoding="utf-8-sig")
    print(f"測試集 {len(template)} 人，範本已寫到 {(OUT / 'test_set_template.csv').relative_to(ROOT)}")

    filled = next((OUT / f for f in ("doctor_scores.csv", "doctor_scores.xlsx") if (OUT / f).exists()), None)
    if filled is None:
        print("尚未有 doctor_scores.csv / .xlsx：請醫師填好 doctor_score 欄後存成這個檔名，再執行一次。")
        return
    sc = pd.read_excel(filled) if filled.suffix == ".xlsx" else pd.read_csv(filled)
    sc["doctor_score"] = pd.to_numeric(sc.doctor_score, errors="coerce")
    df["excel_row"] = df.lr_row + 2
    df = df.merge(sc[["excel_row", "doctor_score"]], on="excel_row", how="left")
    md = ["# 醫師方法 vs AI：同一測試集比較\n",
          "測試集：來源 Y（2013–2018 年手術）、術前符合 Milan 的切除病人。AI 模型只用來源 X（2000–2012）訓練。"
          "AUC 為時間相依 AUC（cumulative/dynamic，處理設限）；CI 為配對 bootstrap 2,000 次。\n",
          "AI 模型：M0 = 腫瘤大小＋顆數＋AFP；MT = 移植組也有的術前變項；M1 = 全部術前臨床特徵（P2、P1 都是競爭風險模型的 5 年機率）。\n"]
    md += compare(df, train)
    (OUT / "results.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
