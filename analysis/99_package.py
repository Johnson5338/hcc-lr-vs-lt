"""
99_package.py — 把分析結果打包成 ZIP，方便寄給醫師。

產出（放在專案根目錄）：
  HCC_results_for_Dr_Lee_<日期>.zip  寄給醫師的版本（不含程式碼）
  HCC_LR_vs_LT_results_<日期>.zip    團隊完整版（另含 code/、markdown 原檔）
內容：
  00_message_to_Dr_Lee.txt   給醫師的文字說明
  final_report.html          總報告（圖已內嵌，用瀏覽器直接開）
  details/*.html             各分析的詳細結果（圖已內嵌）
  figures/*.png              原圖（可放投影片）
  doctor_vs_ai/              醫師方法 vs AI 比較的測試集範本與填寫說明
  code/                      分析程式、README、requirements
不包含：原始 Excel、病人層級的清理後資料、模型權重、影像。
"""
import base64
import datetime as dt
import re
import sys
import zipfile
from pathlib import Path

import markdown

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
DETAILS = ["eda_summary", "p1_recurrence", "baseline_p2", "p2_competing", "model_headroom", "p2_more", "lr_vs_lt", "decision_rule",
           "benefit_policy", "p3_p4_proxy", "seg_audit", "seg_cv_results", "seg_tta", "mvi_pilot", "mvi_more", "cleaning_log", "cleaning_log_lt"]
CSS = """
body{font-family:"Microsoft JhengHei","PingFang TC","Noto Sans TC",Arial,sans-serif;max-width:980px;margin:32px auto;
padding:0 20px;color:#191919;line-height:1.65;font-size:15px}
h1{font-size:24px;border-bottom:2px solid #257de0;padding-bottom:6px}
h2{font-size:20px;margin-top:36px;border-bottom:1px solid #e6e6e6;padding-bottom:4px}
h3{font-size:17px;margin-top:26px}
table{border-collapse:collapse;margin:12px 0;font-size:13.5px}
th,td{border:1px solid #e6e6e6;padding:5px 9px;text-align:left;vertical-align:top}
th{background:#f4f7fb}
tr:nth-child(even) td{background:#fafafa}
img{max-width:100%;height:auto;margin:10px 0;border:1px solid #eee}
code{background:#f3f3f3;padding:1px 4px;border-radius:3px;font-size:13px}
pre{background:#f6f6f6;padding:10px;overflow-x:auto}
nav{background:#f4f7fb;padding:10px 14px;border-radius:6px;font-size:14px}
"""


def normalize_lists(text: str) -> str:
    """Python-Markdown 的巢狀清單需要縮排 4 格；報告裡用 2 或 3 格，這裡依層級改成 4 的倍數。"""
    out, stack = [], []
    for line in text.splitlines():
        m = re.match(r"^( *)([-*]|\d+\.)\s", line)
        if m:
            if out and out[-1].strip() and not re.match(r"^( *)([-*]|\d+\.)\s", out[-1]) \
                    and not out[-1].startswith(" "):
                out.append("")  # 段落後緊接清單時補空行，否則會被併成同一段
            n = len(m.group(1))
            while stack and stack[-1] > n:
                stack.pop()
            if not stack or stack[-1] < n:
                stack.append(n)
            line = " " * (4 * (len(stack) - 1)) + line[n:]
        elif line.strip() and not line.startswith(" "):
            stack = []
        out.append(line)
    return "\n".join(out)


def to_html(md_path: Path, title: str, nav: str = "") -> str:
    text = normalize_lists(md_path.read_text(encoding="utf-8"))
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])

    def embed(m: re.Match) -> str:
        src = m.group(2)
        f = (md_path.parent / src).resolve()
        if f.exists():
            data = base64.b64encode(f.read_bytes()).decode()
            return f'{m.group(1)}data:image/png;base64,{data}{m.group(3)}'
        return m.group(0)

    body = re.sub(r'(<img[^>]*src=")([^"]+)(")', embed, body)
    return (f'<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="utf-8"><title>{title}</title>'
            f"<style>{CSS}</style></head><body>{nav}{body}</body></html>")


def build_zip(zpath: Path, for_doctor: bool) -> None:
    """for_doctor=True：只放醫師需要看的（HTML 報告、圖、說明、填寫範本），不放程式碼與 markdown 原檔。"""
    links = " · ".join(f'<a href="details/{d}.html">{d}</a>' for d in DETAILS if (OUT / f"{d}.md").exists())
    nav = f"<nav><b>各分析詳細結果：</b>{links}</nav>"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        msg = (OUT / "message_to_Dr_Lee.txt").read_text(encoding="utf-8")
        z.writestr("00_message_to_Dr_Lee.txt", "\ufeff" + msg.replace("\n", "\r\n"))
        z.writestr("final_report.html", to_html(OUT / "final_report.md", "期末分析報告", nav))
        for d in DETAILS:
            f = OUT / f"{d}.md"
            if f.exists():
                back = '<nav><a href="../final_report.html">← 回總報告</a></nav>'
                z.writestr(f"details/{d}.html", to_html(f, d, back))
        for f in sorted((OUT / "figures").glob("*.png")):
            z.write(f, f"figures/{f.name}")
        z.write(OUT / "doctor_vs_ai" / "test_set_template.csv", "doctor_vs_ai/test_set_template.csv")
        z.writestr("doctor_vs_ai/instructions.html", to_html(OUT / "doctor_vs_ai" / "README.md", "填寫說明"))
        if not for_doctor:
            z.write(OUT / "final_report.md", "final_report.md")
            z.write(OUT / "doctor_vs_ai" / "README.md", "doctor_vs_ai/README.md")
            for f in sorted((ROOT / "analysis").glob("*.py")):
                z.write(f, f"code/analysis/{f.name}")
            for name in ("README.md", "requirements.txt"):
                z.write(ROOT / name, f"code/{name}")
    with zipfile.ZipFile(zpath) as z:
        names = z.namelist()
    print(f"已寫出 {zpath.name}（{zpath.stat().st_size / 1e6:.1f} MB，{len(names)} 個檔案）")


def main() -> None:
    stamp = dt.date.today().strftime("%Y%m%d")
    build_zip(ROOT / f"HCC_results_for_Dr_Lee_{stamp}.zip", for_doctor=True)   # 寄給醫師
    build_zip(ROOT / f"HCC_LR_vs_LT_results_{stamp}.zip", for_doctor=False)   # 團隊完整版（含程式）


if __name__ == "__main__":
    main()
