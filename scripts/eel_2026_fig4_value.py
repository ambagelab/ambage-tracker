# 公開調査1 図4（金額）：カナダの香港向け輸出（国内産・再輸出）と、香港の稚魚の輸入（カナダ原産、カナダから送られたもの）（月別、香港ドル）
# 使い方：python scripts/eel_2026_fig4_value.py <追跡ツールのフォルダ> <出力のフォルダ> [ja|en] [画像の出力先]
# 前提：ambage analyze の出力（outputs/eel_2026/rows_used.csv）、reference/fx_annual_fed_g5a.csv、data/supplementary の香港の年の累計と
#       積出国別の輸入（fetch-hk-annual、fetch-hk-routes）。matplotlib と japanize-matplotlib が必要。
# 配色：カナダ＝青（国内産は濃い青、再輸出は淡い青に斜線）、香港＝橙（図4〜5と同じ）。データ（図4_金額_データ.csv、列名は英語）は ja の実行時に書き出す。
import sys
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import japanize_matplotlib  # noqa: F401

ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2])
LANG = sys.argv[3] if len(sys.argv) > 3 else "ja"
IMG = Path(sys.argv[4]) if len(sys.argv) > 4 else OUT
fx = pd.read_csv(ROOT / "reference/fx_annual_fed_g5a.csv", dtype={"year": str}).set_index("year")
fx["r"] = fx.hkd_per_usd / fx.cad_per_usd
u = pd.read_csv(ROOT / "outputs/eel_2026/rows_used.csv", dtype={"period": str})
u = u[(u.period >= "2023-01") & (u.period <= "2026-09")].copy()
u["year"] = u.period.str[:4]; u["vl"] = u.value * u.value_scale
ca = u[(u.reporter == "CAN") & (u.partner == "HKG") & u.flow.isin(["domestic_export", "re_export"])].copy()
ca["rate"] = ca.year.map(lambda y: fx.r.get(y, fx.r["2025"]))  # 2026年は2025年の率で近似
ca["hkd"] = ca.vl * ca.rate
months = [str(p) for p in pd.period_range("2023-01", "2026-09", freq="M")]
d = ca.pivot_table(index="period", columns="flow", values="hkd", aggfunc="sum").reindex(months).fillna(0) / 1e6
hk = (u[(u.reporter == "HKG") & (u.partner == "CAN") & (u.flow == "import")].groupby("period").vl.sum() / 1e6).reindex(months).fillna(0)
# 香港の「カナダから送られた」輸入（積出国別）。月別の線は月の値、2024年の計は年の累計を用いる（第1.1版で改めた）
rt = pd.read_parquet(ROOT / "data/supplementary/hk_import_routes_03019210_2015-01_2026-10.parquet")
hc = (rt[rt.partner == "CAN"].groupby("period").value.sum() / 1000).reindex(months).fillna(0)
x = pd.DataFrame({"period": months, "ca_domestic_exports_to_hk_hkd_m": d.get("domestic_export", 0).values,
                  "ca_reexports_to_hk_hkd_m": d.get("re_export", 0).values, "hk_imports_ca_origin_fry_hkd_m": hk.values,
                  "hk_imports_consigned_from_ca_hkd_m": hc.values})
x["fx_hkd_per_cad"] = [round(fx.r.get(p[:4], fx.r["2025"]), 4) for p in months]
x["fx_note"] = ["2025 rate used (2026 annual average not yet available)" if p[:4] == "2026" else "" for p in months]
if LANG == "ja":
    x.round(3).to_csv(OUT / "図4_金額_データ.csv", index=False, encoding="utf-8-sig")
x["date"] = pd.to_datetime(x.period + "-01")
y24 = x[x.period.str[:4] == "2024"]
a = pd.read_parquet(ROOT / "data/supplementary/hk_annual_03019210_2015_2025.parquet")  # 2024年の計の香港の値は、年の累計（後の修正を含む）
a24 = a[(a.statistic == "annual") & (a.flow == "import") & (a.partner == "CAN") & (a.period == "2024")]
c = pd.read_parquet(ROOT / "data/supplementary/hk_annual_consignment_03019210_2015_2025.parquet")
c24 = c[(c.statistic == "annual") & (c.flow == "import") & (c.partner == "CAN") & (c.period == "2024")]
tot = dict(hk=a24.value.sum() / 1000, hc=c24.value.sum() / 1000, ca=(y24.ca_domestic_exports_to_hk_hkd_m + y24.ca_reexports_to_hk_hkd_m).sum(),
           dom=y24.ca_domestic_exports_to_hk_hkd_m.sum())

T = {
    "ja": dict(
        file="図4_カナダ_香港_金額.png", font=None, titlesize=11.5, datefmt="%Y年\n%-m月", call_x="2023-07-05",
        title="図4　香港の稚魚の輸入（カナダ原産、カナダから送られたもの）と、カナダの香港向け輸出：金額（月別）",
        unit="百万香港ドル／月（2023年1月〜2026年9月）", closure="カナダの漁の閉鎖（2023年4月15日〜2024年）", reopen="追跡の仕組みを導入して再開（2025年）",
        dom="カナダの記録：カナダ産の輸出", re="カナダの記録：再輸出（カナダ以外の産）", hk="香港の記録：カナダ原産の稚魚の輸入", hc="香港の記録：カナダから送られた稚魚の輸入（積出国別）",
        call="2024年の計（百万香港ドル）\n香港：カナダ原産　{hk:.1f}\n香港：カナダから送られたもの　{hc:.1f}\nカナダ：輸出の計　{ca:.1f}\n　うちカナダ産　{dom:.1f}",
        note=("出典：香港特別行政区政府 政府統計処（Trade-IDDS）、DATA.GOV.HK。為替相場：米国連邦準備制度理事会（G.5A、年平均）、FRED。Ambage Lab 集計。\n"
              "カナダの金額は、年平均の為替相場で香港ドルに換算した（2026年は2025年の率で近似）。2025年以降のカナダの値は、稚魚（0301.92.10）とその他（0301.92.90）の計。\n"
              "香港の値は HKHS 03019210（鰻の稚魚）の輸入。実線はカナダ原産、破線はカナダから送られたもの（積出国別）。2本が重なる月は両者が等しい。\n"
              "2024年の計の香港の値は、いずれも年の累計（後の修正を含む）。数量による比較は付図1。\n"
              "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2023–2026. This does not constitute an endorsement by Statistics Canada of this product.")),
    "en": dict(
        file="図4_カナダ_香港_金額_en.png", font="DejaVu Sans", titlesize=11, datefmt="%b\n%Y", call_x="2023-06-25",
        title="Figure 4. Hong Kong's imports of eel fry from Canada vs Canada's exports to Hong Kong, by value",
        unit="HKD million per month (January 2023 – September 2026)",
        closure="Canadian fishery closed (15 Apr 2023 – 2024)", reopen="Reopened with traceability measures (2025)",
        dom="Canada's records: domestic exports", re="Canada's records: re-exports (non-Canadian origin)",
        hk="Hong Kong's records: Canadian-origin fry",
        hc="Hong Kong's records: fry consigned from Canada",
        call="2024 totals, HKD million\nHong Kong, Canadian origin: {hk:.1f}\nHong Kong, consigned from Canada: {hc:.1f}\nCanada, all exports: {ca:.1f}\n  of which domestic: {dom:.1f}",
        note=("Sources: Census and Statistics Department, Government of the Hong Kong SAR (Trade-IDDS), via DATA.GOV.HK; exchange rates: Board of Governors of the\n"
              "Federal Reserve System (US), G.5A annual averages, via FRED. Compiled by Ambage Lab. Canadian values converted at annual average rates (2026 approximated by\n"
              "the 2025 rate). From 2025, Canada: elvers (0301.92.10) and other live eels (0301.92.90) combined. Hong Kong: imports under HKHS 03019210 (eel fry); solid line,\n"
              "Canadian origin; dashed line, consigned from Canada. Hong Kong's 2024 totals are year-to-date figures, which include later amendments.\n"
              "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2023–2026.\nThis does not constitute an endorsement by Statistics Canada of this product.")),
}[LANG]
SURFACE, INK, INK2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
C_CAN, C_CAN_L, C_HK = "#257de0", "#84b9f3", "#f47230"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK, "hatch.linewidth": 0.8})
if T["font"]:
    plt.rcParams["font.family"] = T["font"]
fig, ax = plt.subplots(figsize=(9, 4.8), dpi=200)
fig.patch.set_facecolor(SURFACE); ax.set_facecolor(SURFACE)
TOP = 215
ax.axvspan(pd.Timestamp("2023-04-15"), pd.Timestamp("2024-12-31"), color="#f2f2f2", zorder=0, lw=0)
ax.text(pd.Timestamp("2023-04-25"), 205, T["closure"], color=INK2, fontsize=9, va="center")
ax.axvline(pd.Timestamp("2025-03-01"), color=INK2, lw=0.8, ls=(0, (2, 2)), zorder=1)
ax.text(pd.Timestamp("2025-03-15"), 205, T["reopen"], color=INK2, fontsize=9, va="center")

W = 20  # 棒の幅（日）
b_dom = ax.bar(x.date, x.ca_domestic_exports_to_hk_hkd_m, W, color=C_CAN, edgecolor=SURFACE, lw=0.6, zorder=2)
b_re = ax.bar(x.date, x.ca_reexports_to_hk_hkd_m, W, bottom=x.ca_domestic_exports_to_hk_hkd_m, color=C_CAN_L,
              edgecolor=C_CAN, lw=0.0, hatch="////", zorder=2)
(l_hc,) = ax.plot(x.date, x.hk_imports_consigned_from_ca_hkd_m, color=C_HK, lw=1.6, ls=(0, (4, 2)), marker="o", ms=4.2,
                  mfc=SURFACE, mec=C_HK, mew=1.2, zorder=3)
(l_hk,) = ax.plot(x.date, x.hk_imports_ca_origin_fry_hkd_m, color=C_HK, lw=2, marker="o", ms=3.5, zorder=4, solid_capstyle="round")

call = ax.text(pd.Timestamp(T["call_x"]), 172, T["call"].format(**tot), color=INK2, fontsize=9, va="top", linespacing=1.35)

ax.set_ylim(0, TOP); ax.set_yticks([0, 50, 100, 150, 200])
ax.set_xlim(pd.Timestamp("2022-12-10"), pd.Timestamp("2026-10-20"))
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
ax.xaxis.set_major_formatter(mdates.DateFormatter(T["datefmt"]))
leg = ax.legend([l_hk, l_hc, b_dom, b_re], [T["hk"], T["hc"], T["dom"], T["re"]], loc="upper right", bbox_to_anchor=(1.0, 0.90),
          frameon=False, fontsize=9, handlelength=1.6)
fig.text(0.01, 0.985, T["title"], fontsize=T["titlesize"], color=INK, va="top", weight="bold")
fig.text(0.01, 0.895, T["unit"], fontsize=9, color=INK2, va="bottom")
fig.text(0.01, 0.012, T["note"], fontsize=7.6, color=INK2, va="bottom", linespacing=1.35)
fig.subplots_adjust(left=0.06, right=0.98, top=0.88, bottom=0.305 if LANG == "ja" else 0.335)
# 呼出しと凡例が重ならないことを確かめる
fig.canvas.draw()
rend = fig.canvas.get_renderer()
if call.get_window_extent(rend).overlaps(leg.get_window_extent(rend)):
    print("WARNING: callout overlaps legend")
fig.savefig(IMG / T["file"], facecolor=SURFACE)
print("saved", T["file"], {k: round(v, 1) for k, v in tot.items()})
