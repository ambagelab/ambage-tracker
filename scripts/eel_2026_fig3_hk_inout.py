# 公開調査1 図3：香港の稚魚の輸入と輸出（年別、2015〜2025年）。重さと金額を並べ、重さだけの大きな差が見かけであることを示す
# 使い方：python scripts/eel_2026_fig3_hk_inout.py <追跡ツールのフォルダ> <出力のフォルダ> [ja|en]
# 前提：data/supplementary/hk_annual_03019210_2015_2025.parquet（年の累計。fetch-hk-annual）。matplotlib と japanize-matplotlib が必要。
# 配色：香港＝橙（輸入は濃い橙、輸出は淡い橙に斜線）。データ（図3_データ.csv、列名は英語）は ja の実行時に書き出す。
import sys
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import japanize_matplotlib  # noqa: F401

ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2]); LANG = sys.argv[3] if len(sys.argv) > 3 else "ja"
a = pd.read_parquet(ROOT / "data/supplementary/hk_annual_03019210_2015_2025.parquet")
a = a[a.statistic == "annual"]
imp = a[a.flow == "import"].groupby("period")[["quantity", "value"]].sum()
exp = a[a.flow.isin(["domestic_export", "re_export"])].groupby("period")[["quantity", "value"]].sum()
x = pd.DataFrame({"hk_imports_t": imp.quantity / 1000, "hk_exports_t": exp.quantity / 1000,
                  "hk_imports_hkd_m": imp.value / 1000, "hk_exports_hkd_m": exp.value / 1000}).fillna(0)
x.index.name = "year"
if LANG == "ja":
    x.round(3).to_csv(OUT / "図3_データ.csv", encoding="utf-8-sig")
years = list(x.index)

T = {
    "ja": dict(file="図3_香港_出入り_重さと金額.png", font=None, titlesize=11.5,
               title="図3　香港の稚魚の輸入と輸出：重さと金額（年別、2015〜2025年）",
               p1="重さ（トン）", p2="金額（百万香港ドル）", imp="香港の記録：輸入", exp="香港の記録：輸出（地場輸出と再輸出の計）",
               c1="2022年：輸入は輸出の5.6倍", c2="2022年：輸入は輸出の1.1倍",
               note=("出典：香港特別行政区政府 政府統計処（Trade-IDDS）、DATA.GOV.HK。Ambage Lab 集計。HKHS 03019210（鰻の稚魚）。年の値は年の累計（後の修正を含む）。\n"
                     "輸入は保険料・運賃込みの価格、輸出は輸出時点の価格で評価される。政府統計処によれば、申告される数量は正味の重さである（3.2）。")),
    "en": dict(file="図3_香港_出入り_重さと金額_en.png", font="DejaVu Sans", titlesize=11,
               title="Figure 3. Hong Kong's imports and exports of eel fry, by weight and by value, 2015–2025",
               p1="Weight (tonnes)", p2="Value (HKD million)", imp="Hong Kong's records: imports",
               exp="Hong Kong's records: exports (domestic exports and re-exports)",
               c1="2022: imports 5.6 times exports", c2="2022: imports 1.1 times exports",
               note=("Source: Census and Statistics Department, Government of the Hong Kong SAR (Trade-IDDS), via DATA.GOV.HK. Compiled by Ambage Lab. HKHS 03019210 (eel fry).\n"
                     "Year-to-date figures (including later amendments). Imports valued including cost, insurance and freight; exports at the point of export.\n"
                     "According to the Census and Statistics Department, declared quantities are net weights (Section 3.2).")),
}[LANG]
SURFACE, INK, INK2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
C_HK, C_HK_L = "#f47230", "#f9b994"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK, "hatch.linewidth": 0.8})
if T["font"]:
    plt.rcParams["font.family"] = T["font"]
fig, axes = plt.subplots(1, 2, figsize=(9, 4.8), dpi=200)
fig.patch.set_facecolor(SURFACE)
W = 0.38
pos = range(len(years))
for ax, (ci, ce, lab, call, ymax) in zip(axes, [("hk_imports_t", "hk_exports_t", T["p1"], T["c1"], 200),
                                               ("hk_imports_hkd_m", "hk_exports_hkd_m", T["p2"], T["c2"], 900)]):
    ax.set_facecolor(SURFACE)
    bi = ax.bar([p - W / 2 for p in pos], x[ci], W, color=C_HK, edgecolor=SURFACE, lw=0.6, zorder=2)
    be = ax.bar([p + W / 2 for p in pos], x[ce], W, color=C_HK_L, edgecolor=C_HK, lw=0.0, hatch="////", zorder=2)
    ax.set_ylim(0, ymax)
    ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.set_xticks(list(pos)); ax.set_xticklabels([y[2:] if i % 2 else y for i, y in enumerate(years)], fontsize=8.5)
    ax.set_title(lab, loc="left", fontsize=10, color=INK2, pad=6)
    i22 = years.index("2022")
    ax.annotate(call, xy=(i22 - W / 2, x[ci].iloc[i22]), xytext=(i22 - 6.2, ymax * 0.93), fontsize=8.5, color=INK2,
                arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7), va="center")
fig.legend([bi, be], [T["imp"], T["exp"]], loc="upper left", bbox_to_anchor=(0.01, 0.905), ncol=2, frameon=False, fontsize=9, handlelength=1.6)
fig.text(0.01, 0.985, T["title"], fontsize=T["titlesize"], color=INK, va="top", weight="bold")
fig.text(0.01, 0.012, T["note"], fontsize=7.6, color=INK2, va="bottom", linespacing=1.35)
fig.subplots_adjust(left=0.06, right=0.98, top=0.80, bottom=0.25 if LANG == "en" else 0.21, wspace=0.18)
fig.savefig(OUT / T["file"], facecolor=SURFACE)
print("saved", T["file"], x.loc["2022"].round(1).to_dict())
