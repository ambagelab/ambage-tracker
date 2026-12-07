# 公開調査1 図2と表3：日本の香港原産の稚魚の輸入と、香港の日本向け輸出（漁期別、11月〜翌5月）、及び日本の稚魚の輸入の原産国別の内訳
# 使い方：python scripts/eel_2026_fig2_japan.py <追跡ツールのフォルダ> <出力のフォルダ> [ja|en]
# 前提：data/staging の日本（e-Stat、0301.92-100）と香港（HKHS 03019210、月の値）の取り込み済みファイル、reference/jfa_eel_balance.csv（水産庁の輸入量）。
# 配色：日本＝紫、香港＝橙（地場輸出は濃い橙、再輸出は淡い橙に斜線）、水産庁の輸入量＝黒の菱形。データと表3（列名は英語）は ja の実行時に書き出す。
import sys, glob
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import japanize_matplotlib  # noqa: F401

ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2]); LANG = sys.argv[3] if len(sys.argv) > 3 else "ja"
r1 = lambda v: str(Decimal(repr(float(v))).quantize(Decimal("0.1"), ROUND_HALF_UP))


def season(p):  # 11月〜翌5月を、翌年の漁期とする（例：2024年11月〜2025年5月＝2025年漁期）
    y, m = int(p[:4]), int(p[5:7])
    return y + 1 if m >= 11 else (y if m <= 5 else None)


jp = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(ROOT / "data/staging/jp_customs_jp_import_*_030192.parquet")))])
jp = jp[jp.national_code == "030192100"].copy()
jp["s"] = jp.period.map(season); jp = jp.dropna(subset=["s"]); jp["s"] = jp.s.astype(int); jp = jp[jp.s.between(2016, 2026)]
hk = pd.read_parquet(ROOT / "data/staging/hk_03019210_2015-01_2026-10.parquet")
hk = hk[(hk.partner == "JPN") & hk.flow.isin(["domestic_export", "re_export"])].copy()
hk["s"] = hk.period.map(season); hk = hk.dropna(subset=["s"]); hk["s"] = hk.s.astype(int); hk = hk[hk.s.between(2016, 2026)]
jfa = pd.read_csv(ROOT / "reference/jfa_eel_balance.csv").set_index("season")
seasons = list(range(2016, 2027))
q = jp.pivot_table(index="s", columns="partner", values="quantity", aggfunc="sum").reindex(seasons).fillna(0)
v = jp.pivot_table(index="s", columns="partner", values="value", aggfunc="sum").reindex(seasons).fillna(0)
h = hk.pivot_table(index="s", columns="flow", values="quantity", aggfunc="sum").reindex(seasons).fillna(0)
x = pd.DataFrame({"season": seasons, "jp_imports_hk_origin_t": (q["HKG"] / 1000).values,
                  "hk_domestic_exports_to_jp_t": (h.get("domestic_export", 0) / 1000).values,
                  "hk_reexports_to_jp_t": (h.get("re_export", 0) / 1000).values,
                  "jfa_official_imports_t": [jfa.official_imports.get(s, float("nan")) / 1000 for s in seasons]})
x["hk_exports_to_jp_t"] = x.hk_domestic_exports_to_jp_t + x.hk_reexports_to_jp_t
# 表3：日本の稚魚（0301.92-100）の輸入の原産国別の内訳（漁期別、11月〜翌5月）
t3 = pd.DataFrame({"season": seasons, "jp_fry_imports_total_t": (q.sum(axis=1) / 1000).values,
                   "hk_origin_t": (q["HKG"] / 1000).values, "philippines_t": (q.get("PHL", 0) / 1000).values,
                   "taiwan_t": (q.get("TWN", 0) / 1000).values})
t3["other_t"] = (t3.jp_fry_imports_total_t - t3.hk_origin_t - t3.philippines_t - t3.taiwan_t).clip(lower=0).round(6)
t3["hk_share_pct"] = t3.hk_origin_t / t3.jp_fry_imports_total_t * 100
t3["hk_origin_unit_value_jpy_m_per_kg"] = (v["HKG"] * 1000 / q["HKG"] / 1e6).values  # 金額は千円単位
if LANG == "ja":
    x.round(3).to_csv(OUT / "図2_データ.csv", index=False, encoding="utf-8-sig")
    t3.round(3).to_csv(OUT / "表_日本_稚魚の輸入_漁期別.csv", index=False, encoding="utf-8-sig")
    for _, rr in t3.iterrows():
        print(f"| {int(rr.season)} | {r1(rr.jp_fry_imports_total_t)} | {r1(rr.hk_origin_t)} | {round(rr.hk_share_pct)}% | "
              f"{r1(rr.philippines_t)} | {r1(rr.taiwan_t)} | {r1(rr.other_t)} | {Decimal(repr(float(rr.hk_origin_unit_value_jpy_m_per_kg))).quantize(Decimal('0.01'), ROUND_HALF_UP)} |")

T = {
    "ja": dict(file="図2_日本_香港_漁期別.png", font=None, titlesize=11.5,
               title="図2　日本の香港原産の稚魚の輸入と、香港の日本向け輸出：漁期別（11月〜翌5月）",
               unit="トン（2016〜2026年漁期）", jp="日本の記録：香港原産の稚魚の輸入", dom="香港の記録：日本向けの地場輸出（香港原産）",
               re="香港の記録：日本向けの再輸出（香港以外の原産）", jfa="水産庁：ニホンウナギと判断した輸入量",
               call="2023年漁期\n日本の記録：香港原産 10.4トン\n香港の記録：輸出 10.2トン\n（うち再輸出 4.8トン）",
               note=("出典：財務省「貿易統計」（e-Stat。品目 0301.92-100、養魚用の稚魚）を加工して作成。香港特別行政区政府 政府統計処（Trade-IDDS、HKHS 03019210）、\n"
                     "DATA.GOV.HK。水産庁。Ambage Lab 集計。漁期は11月から翌5月まで（例：2025年漁期は2024年11月〜2025年5月）。香港の値は月の値の和。\n"
                     "水産庁の値は、原産国と価格からニホンウナギと判断した輸入量（2025年漁期3.4トン、2026年漁期5.9トン）。")),
    "en": dict(file="図2_日本_香港_漁期別_en.png", font="DejaVu Sans", titlesize=11,
               title="Figure 2. Japan's imports of Hong Kong-origin eel fry and Hong Kong's exports to Japan, by season",
               unit="Tonnes (November–May seasons, 2016–2026)", jp="Japan's records: imports of Hong Kong-origin fry",
               dom="Hong Kong's records: domestic exports to Japan (Hong Kong origin)",
               re="Hong Kong's records: re-exports to Japan (non-Hong Kong origin)",
               jfa="Fisheries Agency of Japan: imports judged to be Japanese eel",
               call="2023 season\nJapan: Hong Kong origin 10.4 t\nHong Kong: exports 10.2 t\n(of which re-exports 4.8 t)",
               note=("Sources: Ministry of Finance, Japan, Trade Statistics of Japan (e-Stat; code 0301.92-100, eel fry for aquaculture), processed by Ambage Lab;\n"
                     "Census and Statistics Department, Government of the Hong Kong SAR (Trade-IDDS, HKHS 03019210), via DATA.GOV.HK; Fisheries Agency of Japan.\n"
                     "Compiled by Ambage Lab. Seasons run from November to May (e.g. the 2025 season is November 2024 – May 2025). Hong Kong: sums of monthly figures.\n"
                     "Fisheries Agency: imports judged by origin and price.")),
}[LANG]
SURFACE, INK, INK2, GRID = "#ffffff", "#191919", "#666666", "#e6e6e6"
C_JP, C_HK, C_HK_L = "#6a4ce2", "#f47230", "#f9b994"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK, "hatch.linewidth": 0.8})
if T["font"]:
    plt.rcParams["font.family"] = T["font"]
fig, ax = plt.subplots(figsize=(9, 4.8), dpi=200)
fig.patch.set_facecolor(SURFACE); ax.set_facecolor(SURFACE)
W = 0.36
pos = list(range(len(seasons)))
bj = ax.bar([p - W / 2 for p in pos], x.jp_imports_hk_origin_t, W, color=C_JP, edgecolor=SURFACE, lw=0.6, zorder=2)
bd = ax.bar([p + W / 2 for p in pos], x.hk_domestic_exports_to_jp_t, W, color=C_HK, edgecolor=SURFACE, lw=0.6, zorder=2)
br = ax.bar([p + W / 2 for p in pos], x.hk_reexports_to_jp_t, W, bottom=x.hk_domestic_exports_to_jp_t, color=C_HK_L,
            edgecolor=C_HK, lw=0.0, hatch="////", zorder=2)
mk = x.jfa_official_imports_t.notna()
(lj,) = ax.plot([p - W / 2 for p, m in zip(pos, mk) if m], x.jfa_official_imports_t[mk], ls="none", marker="D", ms=6,
                color=INK, mec=SURFACE, mew=0.9, zorder=4)  # 菱形の中心が値の位置
i23 = seasons.index(2023)
ax.annotate(T["call"], xy=(i23 - W / 2, x.jp_imports_hk_origin_t.iloc[i23]), xytext=(i23 - 6.4, 14.6), fontsize=8.5, color=INK2,
            va="top", linespacing=1.35, arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7))
ax.set_ylim(0, 16); ax.set_yticks([0, 4, 8, 12, 16])
ax.yaxis.grid(True, color=GRID, lw=0.8); ax.set_axisbelow(True)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.set_xticks(pos); ax.set_xticklabels([str(s) for s in seasons], fontsize=9)
leg = ax.legend([bj, bd, br, lj], [T["jp"], T["dom"], T["re"], T["jfa"]], loc="upper right", bbox_to_anchor=(1.0, 1.0),
                frameon=False, fontsize=8.6, handlelength=1.6)
fig.text(0.01, 0.985, T["title"], fontsize=T["titlesize"], color=INK, va="top", weight="bold")
fig.text(0.01, 0.895, T["unit"], fontsize=9, color=INK2, va="bottom")
fig.text(0.01, 0.012, T["note"], fontsize=7.6, color=INK2, va="bottom", linespacing=1.35)
fig.subplots_adjust(left=0.05, right=0.98, top=0.88, bottom=0.22 if LANG == "ja" else 0.27)
fig.savefig(OUT / T["file"], facecolor=SURFACE)
print("saved", T["file"])
