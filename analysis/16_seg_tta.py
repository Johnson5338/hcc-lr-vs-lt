"""
16_seg_tta.py — 不重新訓練，只改推論方式：把影像放大後再預測（多尺度推論），看小腫瘤能不能多抓到一些。

動機：13_seg_eval.py 顯示小腫瘤有 21% 完全沒抓到，而且調整機率門檻沒有用。
      SegFormer 的輸出解析度是輸入的 1/4，小腫瘤在 512×512 上只剩幾個輸出像素；放大輸入等於讓腫瘤變大。

做法：每張影像仍然只用「沒看過該病人」的那一折模型（models/segformer_b2_fold{k}.pt），
      分別以 1.0×、1.5×、2.0× 的輸入大小預測，機率縮回 512×512。
      事先指定的主要做法是三個尺度的機率平均；單一尺度的結果列為參考。
評估：與 13_seg_eval.py 完全相同的指標與後處理（機率 > 0.5、移除 < 30 像素區塊）。

輸入：data_clean/seg512/（images.npy、masks.npy、meta.csv）、models/segformer_b2_fold*.pt
輸出：outputs/seg_tta.md、data_clean/seg512/pred_segformer_tta.npy（三尺度平均的機率 ×255）
"""
import importlib.util
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from transformers import SegformerConfig, SegformerForSemanticSegmentation
from transformers.utils import logging as hf_logging

sys.stdout.reconfigure(encoding="utf-8")
hf_logging.set_verbosity_error()
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data_clean" / "seg512"
SCALES = (1.0, 1.5, 2.0)
SEED = 42


def load_module(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parent / file)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


EV = load_module("segeval", "13_seg_eval.py")


@torch.no_grad()
def predict(model, images: np.ndarray, scale: float, dev) -> np.ndarray:
    mean = torch.tensor([0.485, 0.456, 0.406], device=dev).view(1, 3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], device=dev).view(1, 3, 1, 1)
    size = int(round(512 * scale))
    out = []
    bs = 8 if scale <= 1.0 else (4 if scale <= 1.5 else 2)
    for i in range(0, len(images), bs):
        x = torch.from_numpy(images[i:i + bs]).to(dev).float().div(255).unsqueeze(1)
        if size != 512:
            x = F.interpolate(x, size=(size, size), mode="bilinear", align_corners=False)
        x = (x.repeat(1, 3, 1, 1) - mean) / std
        with torch.autocast("cuda", dtype=torch.float16):
            logits = model(pixel_values=x).logits
        logits = F.interpolate(logits.float(), size=(512, 512), mode="bilinear", align_corners=False)
        out.append(logits.softmax(1)[:, 1].cpu().numpy())
    return np.concatenate(out)


def evaluate(P: np.ndarray, Y: np.ndarray, meta: pd.DataFrame) -> pd.DataFrame:
    rows = [EV.metrics(EV.binarize(P[i]), Y[i]) for i in range(len(meta))]
    return pd.concat([meta.reset_index(drop=True), pd.DataFrame(rows)], axis=1)


def summary(d: pd.DataFrame) -> dict:
    return {"n": len(d), "dice_med": d.dice.median(), "dice_mean": d.dice.mean(), "det": d.detected.mean(),
            "les": d.lesions_hit.sum() / d.n_lesions.sum(), "fp": d.fp_components.mean()}


def boot_patient(a: pd.DataFrame, b: pd.DataFrame, col: str, n: int = 2000) -> tuple[float, float]:
    """以病人為單位重抽樣，回傳 a − b 的 95% CI。"""
    rng = np.random.default_rng(SEED)
    g = pd.DataFrame({"p": a.patient.values, "d": a[col].astype(float).values - b[col].astype(float).values})
    by = g.groupby("p").d.agg(["sum", "size"])
    s, k = by["sum"].values, by["size"].values
    out = []
    for _ in range(n):
        i = rng.integers(0, len(by), len(by))
        out.append(s[i].sum() / k[i].sum())
    return tuple(np.percentile(out, [2.5, 97.5]))


def main() -> None:
    meta = pd.read_csv(DATA / "meta.csv", dtype={"patient": str})
    X, Y = np.load(DATA / "images.npy"), np.load(DATA / "masks.npy")
    saved = np.zeros_like(X)
    for k in sorted(meta.fold.unique()):
        saved[meta.fold.values == k] = np.load(DATA / f"pred_segformer_fold{k}.npy")
    dev = torch.device("cuda")
    cfg = SegformerConfig.from_pretrained("nvidia/mit-b2", num_labels=2)
    probs = {s: np.zeros(X.shape, np.float32) for s in SCALES}
    t0 = time.time()
    for k in sorted(meta.fold.unique()):
        model = SegformerForSemanticSegmentation(cfg)
        model.load_state_dict({n: v.float() for n, v in torch.load(ROOT / "models" / f"segformer_b2_fold{k}.pt").items()})
        model.to(dev).eval()
        idx = np.where(meta.fold.values == k)[0]
        for s in SCALES:
            probs[s][idx] = predict(model, X[idx], s, dev)
        del model
        torch.cuda.empty_cache()
        print(f"fold {k} done ({(time.time() - t0) / 60:.1f} min)", flush=True)
    to8 = lambda p: (p * 255).round().astype(np.uint8)  # noqa: E731
    check = np.abs(to8(probs[1.0]).astype(int) - saved.astype(int))
    print(f"sanity: 1.0× vs saved predictions, max diff {check.max()}, pixels differing by > 2: {(check > 2).mean():.5%}")
    variants = {"1.0×（目前的做法）": saved, "1.5×": to8(probs[1.5]), "2.0×": to8(probs[2.0]),
                "1.0＋1.5＋2.0 平均（主要做法）": to8(np.mean([probs[s] for s in SCALES], axis=0))}
    main_name, fb_name = "1.0＋1.5＋2.0 平均（主要做法）", "1.0×，找不到東西時才改用多尺度（事後加上）"
    np.save(DATA / "pred_segformer_tta.npy", variants[main_name])
    # 事後加上的折衷做法：平常用 1.0×；整張影像找不到任何區塊時，才改用多尺度平均的結果。沒有可調的參數。
    empty = np.array([EV.binarize(saved[i]).sum() == 0 for i in range(len(meta))])
    fb = saved.copy()
    fb[empty] = variants[main_name][empty]
    variants[fb_name] = fb
    res = {name: evaluate(P, Y, meta) for name, P in variants.items()}
    base = res["1.0×（目前的做法）"]

    head = "| 推論方式 | Dice 中位數 | Dice 平均 | 影像偵測率 | 病灶偵測率 | 偽陽性區塊/張 |\n|---|---|---|---|---|---|"
    md = ["# 多尺度推論：不重新訓練，小腫瘤能不能多抓到一些？\n",
          "每張影像仍只用沒看過該病人的那一折模型；把輸入放大 1.5 倍、2 倍後各預測一次，機率縮回原尺寸。"
          "評估方式與 `13_seg_eval.py` 相同。主要做法（三個尺度平均）是事先指定的，單一尺度列為參考。\n"]
    for title, mask in [("醫師審閱的代表切片", meta.is_source.values), ("全部影像", np.ones(len(meta), bool))]:
        md += [f"## {title}（n = {int(mask.sum())}）\n", head]
        for name, d in res.items():
            s = summary(d[mask])
            md.append(f"| {name} | {s['dice_med']:.2f} | {s['dice_mean']:.2f} | {s['det']:.1%} | {s['les']:.1%} | {s['fp']:.2f} |")
        md.append("")
    md += ["## 依腫瘤大小三等分（全部影像）\n",
           "| 推論方式 | 小：Dice 中位數／偵測率 | 中 | 大 |", "|---|---|---|---|"]
    size_bin = pd.qcut(meta.tumor_px_512, 3, labels=["小", "中", "大"])
    for name, d in res.items():
        cells = []
        for b in ("小", "中", "大"):
            g = d[(size_bin == b).values]
            cells.append(f"{g.dice.median():.2f}／{g.detected.mean():.1%}")
        md.append(f"| {name} | " + " | ".join(cells) + " |")
    m = res[main_name]
    md.append("\n## 主要做法與目前做法的差異（以病人為單位的 bootstrap 95% CI）\n")
    md += ["| 範圍 | 偵測率的差 | Dice 平均的差 |", "|---|---|---|"]
    for title, mask in [("代表切片", meta.is_source.values), ("全部影像", np.ones(len(meta), bool)),
                        ("小腫瘤（全部影像的最小三分之一）", (size_bin == "小").values)]:
        a, b = m[mask], base[mask]
        lo1, hi1 = boot_patient(a, b, "detected")
        lo2, hi2 = boot_patient(a, b, "dice")
        md.append(f"| {title} | {(a.detected.mean() - b.detected.mean()) * 100:+.1f} 個百分點（{lo1 * 100:+.1f} 至 {hi1 * 100:+.1f}） | "
                  f"{a.dice.mean() - b.dice.mean():+.3f}（{lo2:+.3f} 至 {hi2:+.3f}） |")
    gained = int((m.detected & ~base.detected).sum())
    lost = int((~m.detected & base.detected).sum())
    md.append(f"\n全部 {len(meta)} 張影像中，主要做法多抓到 {gained} 張、少抓到 {lost} 張。\n")
    md += ["主要做法比較敏感，但偽陽性區塊變多、已經抓到的腫瘤邊界也稍微變差，不是單純的進步。\n",
           "## 事後加上的折衷做法\n",
           f"看過上面的結果後才想到：平常用 1.0×，只有整張影像找不到任何區塊時（{int(empty.sum())} 張，"
           f"其中代表切片 {int((empty & meta.is_source.values).sum())} 張）才改用多尺度平均。這條規則沒有可調的參數，"
           "但因為是看過結果才設計的，數字會偏樂觀，要用新的影像確認。\n",
           "| 範圍 | 偵測率的差 | Dice 平均的差 | 偽陽性區塊/張 |", "|---|---|---|---|"]
    f = res[fb_name]
    for title, mask in [("代表切片", meta.is_source.values), ("全部影像", np.ones(len(meta), bool)),
                        ("小腫瘤（全部影像的最小三分之一）", (size_bin == "小").values)]:
        a, b = f[mask], base[mask]
        lo1, hi1 = boot_patient(a, b, "detected")
        lo2, hi2 = boot_patient(a, b, "dice")
        md.append(f"| {title} | {(a.detected.mean() - b.detected.mean()) * 100:+.1f} 個百分點（{lo1 * 100:+.1f} 至 {hi1 * 100:+.1f}） | "
                  f"{a.dice.mean() - b.dice.mean():+.3f}（{lo2:+.3f} 至 {hi2:+.3f}） | {b.fp_components.mean():.2f} → {a.fp_components.mean():.2f} |")
    e = res[main_name][empty]
    md.append(f"\n1.0× 找不到東西的 {int(empty.sum())} 張影像中，多尺度找回 {int(e.detected.sum())} 張的腫瘤，"
              f"{int(((e.fp_components > 0) & ~e.detected).sum())} 張只多出偽陽性，其餘仍然沒有結果。"
              f"折衷做法多抓到 {int((f.detected & ~base.detected).sum())} 張、少抓到 {int((~f.detected & base.detected).sum())} 張。\n")
    # 「偵測到」是指預測和腫瘤有任何重疊；這裡改成要求 Dice 達到一定程度，看多抓到的影像重疊了多少
    md += ["## 多抓到的腫瘤，重疊了多少\n",
           "上面的「偵測到」是指預測和腫瘤有任何重疊（全專案一致的定義）。下表改成要求 Dice 達到一定程度：\n",
           "| 範圍 | 推論方式 | 有任何重疊 | Dice ≥ 0.1 | Dice ≥ 0.3 | Dice ≥ 0.5 |", "|---|---|---|---|---|---|"]
    labels = {"1.0×（目前的做法）": "1.0×（目前的做法）", main_name: "多尺度平均（主要做法）", fb_name: "折衷做法"}
    src = meta.is_source.values
    for title, mask in [("代表切片", src), ("全部影像", np.ones(len(meta), bool))]:
        for name, lab in labels.items():
            g = res[name][mask]
            md.append(f"| {title} | {lab} | {g.detected.mean():.1%} | "
                      + " | ".join(f"{(g.dice >= t).mean():.1%}" for t in (0.1, 0.3, 0.5)) + " |")
    new = f[(f.detected & ~base.detected).values].sort_values("dice", ascending=False)
    dl = lambda d: "、".join(f"{v:.2f}" for v in d.dice)  # noqa: E731
    new_src = new[new.is_source.values]
    md.append(f"\n折衷做法多抓到的 {len(new)} 張影像，Dice 由高到低是 {dl(new)}；達到 0.3 的有 {int((new.dice >= 0.3).sum())} 張，"
              f"達到 0.5 的有 {int((new.dice >= 0.5).sum())} 張。其中代表切片 {len(new_src)} 張"
              f"（{'、'.join(new_src.stem)}），Dice 是 {dl(new_src)}。\n")
    a5, b5 = [(res[n][src].dice >= 0.5).mean() for n in (fb_name, "1.0×（目前的做法）")]
    low = "多抓到的影像有一半以上只碰到腫瘤的一小部分（Dice < 0.3）。" if (new.dice < 0.3).mean() >= 0.5 else ""
    strict = (f"以 Dice ≥ 0.5 為標準，代表切片的偵測率沒有變（{b5:.1%}）。" if abs(a5 - b5) < 1e-9
              else f"以 Dice ≥ 0.5 為標準，代表切片的偵測率由 {b5:.1%} 變成 {a5:.1%}。")
    md.append(low + strict + "這個做法減少的是「整張完全沒有反應」的影像，沒有把腫瘤圈得更準；"
              "要真正改善小腫瘤，需要重新訓練或解析度更好的影像。\n")
    out = ROOT / "outputs" / "seg_tta.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
