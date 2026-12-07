# 公開調査1 付図1（数量）：カナダ産の香港向け輸出と、香港の「カナダ原産」の輸入（月別）。本文の図4は金額による（eel_2026_fig4_value.py）
# 使い方：python scripts/eel_2026_appfig1_quantity.py <追跡ツールのフォルダ> <出力のフォルダ> [ja|en] [画像の出力先]
# 前提：ambage analyze の出力（outputs/eel_2026/mirror_monthly.csv）。matplotlib と japanize-matplotlib が必要（追跡ツールの依存には含めていない）。
# 言語：既定は ja。en で英語の図を作る。データ（付図1_データ.csv、列名は英語）は ja の実行時に書き出す。
import sys
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import japanize_matplotlib  # noqa: F401  日本語の字形（IPAexゴシック）

r1 = lambda t: str(Decimal(int(round(t * 1000))).scaleb(-3).quantize(Decimal("0.1"), ROUND_HALF_UP))  # kg の整数から四捨五入
ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2])
LANG = sys.argv[3] if len(sys.argv) > 3 else "ja"
IMG = Path(sys.argv[4]) if len(sys.argv) > 4 else OUT
m = pd.read_csv(ROOT / "outputs/eel_2026/mirror_monthly.csv").fillna({"label": ""})
x = m[(m.exporter == "CAN") & (m.importer == "HKG") & (m.label == "カナダ産のみ")]
x = x[(x.period >= "2023-01") & (x.period <= "2026-09")].copy()
x["date"] = pd.to_datetime(x.period + "-01")
x["canada_t"] = x.export_qty / 1000
x["hk_t"] = x.import_qty / 1000
if LANG == "ja":
    x[["period", "canada_t", "hk_t"]].rename(columns={"canada_t": "ca_domestic_exports_to_hk_t", "hk_t": "hk_imports_ca_origin_fry_t"}) \
        .round(3).to_csv(OUT / "付図1_データ.csv", index=False, encoding="utf-8-sig")
pt = lambda p: x[x.period == p].iloc[0]

T = {
    "ja": dict(
        file="付図1_カナダ_香港_数量.png", font=None, titlesize=11.5, datefmt="%Y年\n%-m月",
        title="付図1　カナダ産の香港向け輸出と、香港の「カナダ原産」の輸入：数量（月別、2023年1月〜2026年9月）",
        unit="トン／月", closure="カナダの漁の閉鎖（2023年4月15日〜2024年）", reopen="追跡の仕組みを導入して再開（2025年）",
        lab_hk="香港の記録", lab_can="カナダの記録",
        call="2024年2月\n香港の記録　{h}トン\nカナダの記録　{c}トン",
        leg_hk="香港の記録：カナダ原産の稚魚の輸入", leg_can="カナダの記録：カナダ産の香港向け輸出",
        note=("出典：香港特別行政区政府 政府統計処（Trade-IDDS）、DATA.GOV.HK。Ambage Lab 集計。\n"
              "カナダの値は国内産の輸出（再輸出を除く）のうち、単価で判別した稚魚。2024年までは品目 0301.92.00（稚魚と成魚の区別なし）、2025年からは 0301.92.10 と 0301.92.90。\n"
              "香港の値は HKHS 03019210（鰻の稚魚）のカナダ原産の輸入。数量は両国とも正味の重さとされるが、香港の輸入の単価は輸出よりはるかに低い（本文3.2。金額は図4）。\n"
              "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2023–2026. This does not constitute an endorsement by Statistics Canada of this product.")),
    "en": dict(
        file="付図1_カナダ_香港_数量_en.png", font="DejaVu Sans", titlesize=11, datefmt="%b\n%Y",
        title="Appendix Figure 1. Canadian-origin eel fry: Canada's vs Hong Kong's records, by quantity",
        unit="Tonnes per month (January 2023 – September 2026)",
        closure="Canadian fishery closed (15 Apr 2023 – 2024)", reopen="Reopened with traceability measures (2025)",
        lab_hk="Hong Kong's records", lab_can="Canada's\nrecords",
        call="February 2024\nHong Kong: {h} t\nCanada: {c} t",
        leg_hk="Hong Kong's records: imports of Canadian-origin eel fry", leg_can="Canada's records: domestic exports to Hong Kong",
        note=("Source: Census and Statistics Department, Government of the Hong Kong SAR (Trade-IDDS), via DATA.GOV.HK. Compiled by Ambage Lab.\n"
              "Canada: domestic exports (excluding re-exports); fry are identified by unit value within code 0301.92.00 until December 2024, and within\n"
              "0301.92.10 (elvers) and 0301.92.90 (other live eels) from January 2025. Hong Kong: imports of Canadian-origin fry (HKHS 03019210). Both agencies\n"
              "state that quantities are net weights, but Hong Kong's import unit values are far below its export unit values (Section 3.2; values in Figure 4).\n"
              "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2023–2026.\nThis does not constitute an endorsement by Statistics Canada of this product.")),
}[LANG]
SURFACE, INK, INK2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
C_CAN, C_HK = "#257de0", "#f47230"   # 検証済みの2色（色覚の違いでも区別できることを確認）
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "text.color": INK})
if T["font"]:
    plt.rcParams["font.family"] = T["font"]
fig, ax = plt.subplots(figsize=(9, 4.8), dpi=200)
fig.patch.set_facecolor(SURFACE); ax.set_facecolor(SURFACE)
TOP = 28  # 目盛りは25まで。上の余白に期間の説明を置く

ax.axvspan(pd.Timestamp("2023-04-15"), pd.Timestamp("2024-12-31"), color="#f2f2f2", zorder=0, lw=0)
ax.text(pd.Timestamp("2023-04-25"), 26.9, T["closure"], color=INK2, fontsize=9, va="center")
ax.axvline(pd.Timestamp("2025-03-01"), color=INK2, lw=0.8, ls=(0, (2, 2)), zorder=1)
ax.text(pd.Timestamp("2025-03-15"), 26.9, T["reopen"], color=INK2, fontsize=9, va="center")

(l_hk,) = ax.plot(x.date, x.hk_t, color=C_HK, lw=2, marker="o", ms=3.5, zorder=3, solid_capstyle="round")
(l_can,) = ax.plot(x.date, x.canada_t, color=C_CAN, lw=2, marker="o", ms=3.5, zorder=4, solid_capstyle="round")

# 直接のラベル（色だけに頼らない。文字は本文の色）
a = pt("2023-04"); ax.text(pd.Timestamp("2023-04-20"), a.hk_t, T["lab_hk"], color=INK, fontsize=9.5, va="center")
c = pt("2026-06"); ax.text(pd.Timestamp("2026-06-20"), c.canada_t, T["lab_can"], color=INK, fontsize=9.5, va="center")
f = pt("2024-02")
ax.text(pd.Timestamp("2024-02-20"), 24.0, T["call"].format(h=r1(f.hk_t), c=r1(f.canada_t)),
        color=INK2, fontsize=9, va="top", linespacing=1.35)

ax.set_ylim(0, TOP); ax.set_yticks([0, 5, 10, 15, 20, 25])
ax.set_xlim(pd.Timestamp("2022-12-15"), pd.Timestamp("2026-11-15"))
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
ax.xaxis.set_major_formatter(mdates.DateFormatter(T["datefmt"]))
ax.legend([l_hk, l_can], [T["leg_hk"], T["leg_can"]], loc="upper right",
          bbox_to_anchor=(1.0, 0.86), frameon=False, fontsize=9)
fig.text(0.01, 0.985, T["title"], fontsize=T["titlesize"], color=INK, va="top", weight="bold")
fig.text(0.01, 0.895, T["unit"], fontsize=9, color=INK2, va="bottom")
fig.text(0.01, 0.015, T["note"], fontsize=7.8, color=INK2, va="bottom")
fig.subplots_adjust(left=0.05, right=0.98, top=0.88, bottom=0.255 if LANG == "ja" else 0.285)
fig.savefig(IMG / T["file"], facecolor=SURFACE)
print("saved", T["file"], r1(x.hk_t.sum()), r1(x.canada_t.sum()))
