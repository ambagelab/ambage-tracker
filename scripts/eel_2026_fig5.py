# 公開調査1 図5（10月〜翌1月の「米国原産」の稚魚：香港の輸入と、米国・カナダの香港向け輸出）
# 使い方：python scripts/eel_2026_fig5.py <出力のフォルダ> [ja|en] [画像の出力先]
# 前提：eel_2026_us_hk_tables.py の出力（表_米国_香港_10月〜1月.csv、列名は英語）。matplotlib と japanize-matplotlib が必要。
# 配色：香港＝橙、カナダ＝青（図4と同じ）、米国＝アクア。3色は色覚の違いを含めて検証済み（全ての組）。
# 言語：既定は ja。en で英語の図を作る。
import sys
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import japanize_matplotlib  # noqa: F401

r1 = lambda t: str(Decimal(int(round(t * 1000))).scaleb(-3).quantize(Decimal("0.1"), ROUND_HALF_UP))  # kg の整数から四捨五入
OUT = Path(sys.argv[1]); LANG = sys.argv[2] if len(sys.argv) > 2 else "ja"
IMG = Path(sys.argv[3]) if len(sys.argv) > 3 else OUT
w = pd.read_csv(OUT / "表_米国_香港_10月〜1月.csv")
S = w["season_oct_jan"].tolist()
us = w["us_exports_to_hk_t"].to_numpy()
ca = w["ca_reexports_to_hk_t"].fillna(0).to_numpy()
hk = w["hk_imports_us_origin_fry_t"].to_numpy()

T = {
    "ja": dict(
        file="図5_米国_香港_10月〜1月.png", font=None, titlesize=11, call_dx=2.6,
        title="図5　10月〜翌1月の「米国原産」の稚魚（重さ）：香港の輸入と、米国・カナダの香港向け輸出（2015/16〜2025/26年）",
        unit="トン（10月〜翌1月の計）",
        hk="香港の記録：米国原産の稚魚の輸入", us="米国の記録：香港向けの輸出（生きたウナギの全量）", ca="カナダの記録：香港向けの再輸出（カナダ以外の産）",
        bracket="香港の記録が米国の記録を上回る（2017/18〜2025/26年の9期すべて。計：香港 {h}トン、米国 {u}トン）",
        call="{s}年\n香港の記録　{h}トン\n米国の記録　{u}トン\nカナダの再輸出　{c}トン",
        note=("出典：U.S. Census Bureau（International Trade API）、香港特別行政区政府 政府統計処（Trade-IDDS）、DATA.GOV.HK。Ambage Lab 集計。\n"
              "米国の値は生きたウナギの全量（成魚を含む。国内産と再輸出の計）。値が0の期は棒がない。カナダの値は香港向けの再輸出の全量で、2023/24年から。\n"
              "香港の値は HKHS 03019210（鰻の稚魚）の米国原産の輸入。各期は10月から翌年1月まで。同じ期間の金額による比較は、本文の4.4に示す。\n"
              "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2023–2026. This does not constitute an endorsement by Statistics Canada of this product.\n"
              "This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.")),
    "en": dict(
        file="図5_米国_香港_10月〜1月_en.png", font="DejaVu Sans", titlesize=11, call_dx=2.6,
        title="Figure 5. US-origin eel fry, October–January, by weight: Hong Kong's and exporters' records",
        unit="Tonnes (October–January total), seasons 2015/16 – 2025/26",
        hk="Hong Kong's records: imports of US-origin eel fry", us="US records: exports to Hong Kong (all live eels)",
        ca="Canada's records: re-exports to Hong Kong (non-Canadian origin)",
        bracket="Hong Kong's records exceed US records in all nine seasons from 2017/18 (total: {h} t vs {u} t)",
        call="{s}\nHong Kong: {h} t\nUS: {u} t\nCanada: {c} t",
        note=("Sources: U.S. Census Bureau (International Trade API); Census and Statistics Department, Government of the Hong Kong SAR (Trade-IDDS), via DATA.GOV.HK.\n"
              "Compiled by Ambage Lab. US: all live eels (including adults; domestic exports and re-exports); no bar where the value is zero.\n"
              "Canada: all re-exports to Hong Kong, from 2023/24. Hong Kong: imports under HKHS 03019210 (eel fry) of US origin.\n"
              "Seasons run from October to January. Section 4.4 compares the same periods by value.\n"
              "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2023–2026.\nThis does not constitute an endorsement by Statistics Canada of this product.\n"
              "This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.")),
}[LANG]
SURFACE, INK, INK2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
C_HK, C_CAN, C_US = "#f47230", "#257de0", "#00b894"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK})
if T["font"]:
    plt.rcParams["font.family"] = T["font"]
fig, ax = plt.subplots(figsize=(9, 4.8), dpi=200)
fig.patch.set_facecolor(SURFACE); ax.set_facecolor(SURFACE)

x = np.arange(len(S)); bw, off = 0.36, 0.21
b_hk = ax.bar(x - off, hk, bw, color=C_HK, edgecolor=SURFACE, lw=1.0, zorder=3)
b_us = ax.bar(x + off, us, bw, color=C_US, edgecolor=SURFACE, lw=1.0, zorder=3)
b_ca = ax.bar(x + off, ca, bw, bottom=us, color=C_CAN, edgecolor=SURFACE, lw=1.0, zorder=3)

# 9期連続を示す括弧
i0, i1 = S.index("2017/18"), S.index("2025/26")
yb = 31.0
ax.plot([i0 - 0.45, i0 - 0.45, i1 + 0.45, i1 + 0.45], [yb - 0.8, yb, yb, yb - 0.8], color=INK2, lw=0.8, zorder=2)
sel = slice(i0, i1 + 1)
ax.text((i0 + i1) / 2, yb + 0.5, T["bracket"].format(h=r1(hk[sel].sum()), u=r1(us[sel].sum())), ha="center", va="bottom", fontsize=9, color=INK2)

# 2024/25年の数字
k = S.index("2024/25")
ax.text(k - T["call_dx"], 26.0, T["call"].format(s=S[k], h=r1(hk[k]), u=("0" if us[k] == 0 else r1(us[k])), c=r1(ca[k])),
        ha="left", va="top", fontsize=9, color=INK2, linespacing=1.35)

ax.set_ylim(0, 35); ax.set_yticks([0, 10, 20, 30]); ax.set_xlim(-0.6, len(S) - 0.4)
ax.set_xticks(x); ax.set_xticklabels(S)
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
for s_ in ("top", "right", "left"):
    ax.spines[s_].set_visible(False)
ax.tick_params(axis="y", length=0); ax.tick_params(axis="x", length=0)
ax.legend([b_hk, b_us, b_ca], [T["hk"], T["us"], T["ca"]], loc="upper left", bbox_to_anchor=(0.0, 0.74),
          frameon=False, fontsize=9, handlelength=1.2, handleheight=0.9)
fig.text(0.01, 0.985, T["title"], fontsize=T["titlesize"], color=INK, va="top", weight="bold")
fig.text(0.01, 0.895, T["unit"], fontsize=9, color=INK2, va="bottom")
fig.text(0.01, 0.012, T["note"], fontsize=7.6, color=INK2, va="bottom", linespacing=1.35)
fig.subplots_adjust(left=0.05, right=0.98, top=0.88, bottom=0.28 if LANG == "ja" else 0.31)
fig.savefig(IMG / T["file"], facecolor=SURFACE)
print("saved", T["file"], S[k], r1(hk[k]), r1(ca[k]), r1(hk[sel].sum()), r1(us[sel].sum()))
