"""共用圖表樣式：參考 dataviz 預設調色盤（前三個類別色在色盲模擬下仍可區分）。"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

SERIES = ["#257de0", "#f47230", "#00b894"]  # slot 1–3：藍、橘、水綠（固定順序）
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"


def apply() -> None:
    plt.rcParams.update({
        "font.family": ["Microsoft JhengHei", "Arial"],
        "axes.unicode_minus": False,
        "figure.dpi": 150,
        "savefig.dpi": 150,
        "savefig.bbox": "tight",
        "axes.edgecolor": GRID,
        "axes.labelcolor": TEXT_2,
        "axes.titlecolor": TEXT,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "xtick.color": TEXT_2,
        "ytick.color": TEXT_2,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "lines.linewidth": 2,
        "legend.frameon": False,
        "legend.fontsize": 9,
    })
