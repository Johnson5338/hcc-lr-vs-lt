"""
15_export_seg_slices.py — 把有做腫瘤分割的切片整理成一個資料夾，並壓成 ZIP。

範圍：568 張有可用腫瘤標註、並做過 SegFormer-B2 交叉驗證預測的影像（169 位病人）。
每張影像都換回原始解析度，能直接和 hcc_masks.zip 的 images/ 對齊。

輸出：segmentation_slices/（專案根目錄）與 segmentation_slices_<日期>.zip
  README.txt          說明
  index.csv           每張切片的病人、折別、Dice、偵測結果
  overlays/           疊圖：原始影像＋綠框（現有標註）＋橘框（SegFormer 預測），上方標註 Dice
  images/             原始影像（直接從 hcc_masks.zip 複製，未修改）
  masks_existing/     現有標註 mask（0 / 255 PNG，原始解析度）
  masks_segformer/    SegFormer 預測 mask（0 / 255 PNG，原始解析度）
檔名一律為 P<病人三位數>_<影像代號>，依病人排序。
"""
import datetime as dt
import io
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
SEG = ROOT / "data_clean" / "seg512"
ZIP = ROOT / "hcc_masks.zip"
P = "hcc_masks_2026-11-20/"
OUT = ROOT / "segmentation_slices"
FONT = "C:/Windows/Fonts/msjh.ttc"
GREEN, ORANGE = (0, 220, 110), (245, 115, 48)
MIN_PX_512 = 30  # 與 13_seg_eval.py 相同：512 空間中小於 30 像素的預測區塊移除


def read(z: zipfile.ZipFile, name: str, mode: str | None = None) -> np.ndarray:
    im = Image.open(io.BytesIO(z.read(P + name)))
    return np.asarray(im.convert(mode) if mode else im)


def to_original(prob512: np.ndarray, r: pd.Series) -> np.ndarray:
    """把 512×512 的預測機率還原到原始影像大小（反轉「置中補成正方形再縮放」），再二值化。"""
    h, w = int(r.orig_h), int(r.orig_w)
    s = max(h, w)
    prob = np.asarray(Image.fromarray(prob512).resize((s, s), Image.BILINEAR))
    prob = prob[int(r.pad_top):int(r.pad_top) + h, int(r.pad_left):int(r.pad_left) + w]
    m = prob > 127
    lab, n = ndi.label(m)
    if n:
        sizes = ndi.sum(m, lab, range(1, n + 1))
        m = np.isin(lab, 1 + np.where(sizes >= MIN_PX_512 * (s / 512) ** 2)[0])
    return m


def contour(m: np.ndarray, width: int) -> np.ndarray:
    return m & ~ndi.binary_erosion(m, iterations=width)


def overlay(rgb: np.ndarray, gt: np.ndarray, pred: np.ndarray, lines: list[str]) -> Image.Image:
    h, w = gt.shape
    width = max(2, round(max(h, w) / 500))
    out = rgb.copy()
    out[contour(gt, width)] = GREEN
    out[contour(pred, width)] = ORANGE
    fs = max(16, round(w / 45))
    font = ImageFont.truetype(FONT, fs)
    bar = int(fs * 1.45 * len(lines) + fs * 0.6)
    canvas = Image.new("RGB", (w, h + bar), "white")
    canvas.paste(Image.fromarray(out), (0, bar))
    d = ImageDraw.Draw(canvas)
    y = int(fs * 0.3)
    for i, line in enumerate(lines):
        d.text((int(fs * 0.5), y), line, fill=(25, 25, 25) if i == 0 else (90, 90, 90), font=font)
        y += int(fs * 1.45)
    return canvas


def main() -> None:
    z = zipfile.ZipFile(ZIP)
    idx = pd.read_csv(io.BytesIO(z.read(P + "index.csv")), dtype={"patient": str})
    meta = pd.read_csv(SEG / "meta.csv", dtype={"patient": str})
    per = pd.read_csv(ROOT / "outputs" / "seg_cv_per_image.csv", dtype={"patient": str}).set_index("stem")
    probs = np.zeros((len(meta), 512, 512), np.uint8)
    for k in sorted(meta.fold.unique()):
        probs[meta.fold.values == k] = np.load(SEG / f"pred_segformer_fold{k}.npy")

    for sub in ("overlays", "images", "masks_existing", "masks_segformer"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    rows = []
    for i, r in meta.iterrows():
        stem, pid = r.stem, r.patient
        name = f"P{int(pid):03d}_{stem}"
        g = idx[idx.stem == stem]
        rgb = read(z, f"images/{stem}.jpg", "RGB")
        gt = np.zeros(rgb.shape[:2], bool)
        for f in g.loc[g.used_as_training_label, "mask_file"]:
            gt |= read(z, f) > 127
        ignore = np.zeros_like(gt)
        for f in g.loc[~g.used_as_training_label, "mask_file"]:
            ignore |= read(z, f) > 127  # 「不建議使用」的標註區域，評估時忽略（同 13_seg_eval.py）
        ignore &= ~gt
        pred = to_original(probs[i], r)
        m = per.loc[stem]
        lines = [f"{stem}　病人 {pid}　Dice {m.sf_dice:.2f}" + ("　★ 醫師審閱的代表切片" if r.is_source else "　（對位到其他期別）"),
                 f"綠：現有標註（邊界未經醫師確認）　橘：SegFormer-B2 預測（第 {r.fold + 1} 折模型，未看過此病人）"]
        overlay(rgb, gt, pred, lines).save(OUT / "overlays" / f"{name}.jpg", quality=90)
        (OUT / "images" / f"{name}.jpg").write_bytes(z.read(P + f"images/{stem}.jpg"))
        Image.fromarray((gt * 255).astype(np.uint8)).save(OUT / "masks_existing" / f"{name}.png", optimize=True)
        Image.fromarray((pred * 255).astype(np.uint8)).save(OUT / "masks_segformer" / f"{name}.png", optimize=True)
        pv = pred & ~ignore
        s = gt.sum() + pv.sum()
        rows.append({"file": name, "stem": stem, "patient": pid, "series_no": r.series_no, "cv_fold": r.fold + 1,
                     "doctor_reviewed_slice": bool(r.is_source), "img_h": int(r.orig_h), "img_w": int(r.orig_w),
                     "color_marks_removed_for_training": bool(r.color_mark_px > 0),
                     "dice": round(float(m.sf_dice), 3), "tumor_detected": bool(m.sf_detected),
                     "n_lesions": int(m.sf_n_lesions), "lesions_detected": int(m.sf_lesions_hit),
                     "false_positive_regions": int(m.sf_fp_components), "prediction_empty": bool(m.sf_pred_empty),
                     "dice_original_resolution": round(2 * (gt & pv).sum() / s, 3) if s else np.nan})
        if (i + 1) % 100 == 0:
            print(f"  {i + 1}/{len(meta)}", flush=True)
    d = pd.DataFrame(rows).sort_values("file")
    d.to_csv(OUT / "index.csv", index=False, encoding="utf-8-sig")

    src = d[d.doctor_reviewed_slice]
    n_img = sum(n.startswith(P + "images/") and not n.endswith("/") for n in z.namelist())  # 不含資料夾本身
    readme = f"""腫瘤分割切片整理（SegFormer-B2，病人層級 5-fold 交叉驗證）
產生日期：{dt.date.today():%Y-%m-%d}

一、範圍
- {len(d)} 張影像、{d.patient.nunique()} 位病人。
- 只收有可用腫瘤標註的影像，也就是 hcc_masks.zip 的 index.csv 中 used_as_training_label = True 的影像。
- 每張影像的預測都來自「沒有看過該病人」的模型：病人依 5 折分組，第 k 折的病人由其他 4 折訓練出的模型預測。

二、資料夾
- overlays/：疊圖，最方便瀏覽。
  - 綠框：現有標註。代表切片上，77 顆腫瘤採用醫師勾選正確的自動分割，97 顆由醫師圈出位置後以 SAM 描邊；
    其他影像由這些標註對位後再以 SAM 描邊。邊界都未經醫師確認。
  - 橘框：SegFormer-B2 的預測。
  - 上方文字：影像代號、病人、Dice，以及是否為醫師審閱的代表切片。
- images/：原始影像，直接從 hcc_masks.zip 複製，沒有修改。
- masks_existing/：現有標註 mask，黑底白色腫瘤，0 / 255 PNG，和原始影像同尺寸。
- masks_segformer/：SegFormer 預測 mask，格式同上。
- index.csv：每張影像一列。

三、檔名
- 一律為 P<病人三位數>_<影像代號>，例如 P109_109-5，依病人排序。
- 影像代號中，「-」後的數字是期別或序號，結尾有 a 的是同一期別的另一張。

四、index.csv 欄位
- cv_fold：病人所在的折（1–5）。
- doctor_reviewed_slice：是否為醫師審閱的代表切片（TRUE），其餘是對位到其他期別的影像。
- dice：預測和現有標註的重疊程度，0–1，越高越好。在 512×512 空間計算，與報告數字一致。
- dice_original_resolution：在原始解析度重算的 Dice，供核對。
- tumor_detected：預測有沒有碰到腫瘤。
- n_lesions / lesions_detected：標註中的腫瘤顆數（≥ 30 像素）／被預測碰到的顆數。
- false_positive_regions：沒碰到任何腫瘤的預測區塊數。
- prediction_empty：模型完全沒有預測出腫瘤。
- color_marks_removed_for_training：原圖有彩色箭頭或量測線。訓練與預測時已去除，疊圖顯示的仍是原圖。

五、整體結果
- 醫師審閱的代表切片（{len(src)} 張）：Dice 中位數 {src.dice.median():.2f}，偵測率 {src.tumor_detected.mean():.0%}。
- 全部 {len(d)} 張：Dice 中位數 {d.dice.median():.2f}，偵測率 {d.tumor_detected.mean():.0%}。

六、注意
- 現有標註的邊界未經醫師確認，所以 Dice 代表「和現有標註的一致程度」，不等於臨床準確度。
- 影像是 JPG 截圖，沒有 HU 值與像素間距。
- hcc_masks.zip 中另有 {n_img - len(d)} 張影像沒有可用的訓練標註（標註被標為不建議使用，或病人被排除），不在此資料夾。
"""
    (OUT / "README.txt").write_text("\ufeff" + readme.replace("\n", "\r\n"), encoding="utf-8")

    zpath = ROOT / f"segmentation_slices_{dt.date.today():%Y%m%d}.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        for f in sorted(OUT.rglob("*")):
            if f.is_file():
                comp = zipfile.ZIP_STORED if f.suffix in (".jpg", ".png") else zipfile.ZIP_DEFLATED
                zf.write(f, f"segmentation_slices/{f.relative_to(OUT).as_posix()}", compress_type=comp)
    print(f"資料夾：{OUT.relative_to(ROOT)}（{len(d)} 張）；ZIP：{zpath.name}（{zpath.stat().st_size / 1e6:.0f} MB）")
    print(f"Dice 核對：512 空間 vs 原始解析度，中位數差 {(d.dice - d.dice_original_resolution).abs().median():.3f}，"
          f"相關 {d.dice.corr(d.dice_original_resolution):.3f}")


if __name__ == "__main__":
    main()
