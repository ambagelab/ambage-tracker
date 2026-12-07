# 公開調査1 図1：香港の稚魚の貿易の記録（2024年）。原産国別の輸入と仕向先別の輸出を流れの図で示し、輸出国自身の記録を括弧で添える
# 使い方：python scripts/eel_2026_fig1_flow.py <追跡ツールのフォルダ> <出力のフォルダ> [ja|en]
# 前提：data/supplementary/hk_annual_03019210_2015_2025.parquet（香港の年の累計）、data/staging の米国・カナダの取り込み済みファイル、
#       reference/fx_annual_fed_g5a.csv。matplotlib と japanize-matplotlib が必要。データ（図1_データ.csv、列名は英語）は ja の実行時に書き出す。
# 配色：米国＝青緑、カナダ＝青、その他の原産国＝灰、香港と輸出＝橙（図4・図5と同じ）。輸入と輸出の差は灰の帯。名札は重ならないよう動かし、ずれたものに引出線を付ける。
import sys, glob
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.path import Path as MPath
from matplotlib.patches import PathPatch, Rectangle
import japanize_matplotlib  # noqa: F401

ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2]); LANG = sys.argv[3] if len(sys.argv) > 3 else "ja"
Y = "2024"
a = pd.read_parquet(ROOT / "data/supplementary/hk_annual_03019210_2015_2025.parquet")
a = a[(a.statistic == "annual") & (a.period == Y)]
imp = a[a.flow == "import"].groupby("partner").value.sum() / 1000
ex = a[a.flow.isin(["domestic_export", "re_export"])].pivot_table(index="partner", columns="flow", values="value", aggfunc="sum").fillna(0) / 1000
fx = pd.read_csv(ROOT / "reference/fx_annual_fed_g5a.csv", dtype={"year": str}).set_index("year")
us = pd.read_parquet(ROOT / "data/staging/us_0301920000_2015-01_2026-10.parquet")
us_rec = us[(us.partner == "HKG") & (us.period.str[:4] == Y)].value.sum() * fx.hkd_per_usd[Y] / 1e6
ca = pd.read_parquet(ROOT / f"data/staging/ca_statcan_cimt_ca_exports_{Y}_030192.parquet")
ca = ca[ca.partner == "HKG"]
ca_rate = fx.hkd_per_usd[Y] / fx.cad_per_usd[Y]
ca_rec, ca_dom = ca.value.sum() * ca_rate / 1e6, ca[ca.flow == "domestic_export"].value.sum() * ca_rate / 1e6

top_o = ["USA", "CAN", "HTI", "PHL", "MYS"]
left = [(c, imp.get(c, 0.0)) for c in top_o] + [("OTH", imp.drop(top_o, errors="ignore").sum())]
dest = ["KOR", "JPN", "CHN", "TWN"]
ex["total"] = ex.sum(axis=1)
right = [(c, ex.total.get(c, 0.0), ex.get("re_export", pd.Series(dtype=float)).get(c, 0.0)) for c in dest]
other_ex = ex.total.drop(dest, errors="ignore").sum()
tot_imp, tot_ex = sum(v for _, v in left), ex.total.sum()
gap = tot_imp - tot_ex
if LANG == "ja":
    rows = [{"side": "import_origin", "country": c, "hkd_m": v} for c, v in left]
    rows += [{"side": "export_destination", "country": c, "hkd_m": v, "of_which_reexports_hkd_m": rr} for c, v, rr in right]
    rows += [{"side": "export_destination", "country": "OTH", "hkd_m": other_ex}, {"side": "imports_less_exports", "country": "", "hkd_m": gap},
             {"side": "us_records_exports_to_hk", "country": "USA", "hkd_m": us_rec},
             {"side": "canada_records_exports_to_hk", "country": "CAN", "hkd_m": ca_rec},
             {"side": "canada_records_domestic_exports_to_hk", "country": "CAN", "hkd_m": ca_dom}]
    pd.DataFrame(rows).round(3).to_csv(OUT / "図1_データ.csv", index=False, encoding="utf-8-sig")

f1 = lambda v: f"{v:,.1f}"
CENSUS = "This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau."
T = {
    "ja": dict(file="図1_香港_流れ_2024.png", font=None, titlesize=11.5,
               title="図1　香港の稚魚の貿易の記録（2024年）：原産国別の輸入と仕向先別の輸出",
               unit="百万香港ドル（括弧内は輸出国自身の記録）",
               names={"USA": "米国", "CAN": "カナダ", "HTI": "ハイチ", "PHL": "フィリピン", "MYS": "マレーシア", "OTH": "その他",
                      "KOR": "韓国", "JPN": "日本", "CHN": "中国本土", "TWN": "台湾"},
               us_note="（米国の記録：{v}）", ca_note="（カナダの記録：{v}、\nうちカナダ産 {d}）", re_note="（うち再輸出 {v}）",
               hk="香港\n輸入 {i}\n輸出 {e}", gap="輸入と輸出の差 {v}",
               note=("出典：香港特別行政区政府 政府統計処（Trade-IDDS、HKHS 03019210、年の累計）、DATA.GOV.HK。U.S. Census Bureau（International Trade API）。\n"
                     "為替相場：米国連邦準備制度理事会（G.5A、年平均）、FRED。Ambage Lab 集計。輸出は地場輸出と再輸出の計。括弧内は、輸出国の記録による香港向けの輸出の全量\n"
                     "（米国、カナダとも成魚を含む生きたウナギの全量）。図は記録の総額を並べたもので、個々の貨物の流れを示すものではない。「輸入と輸出の差」は差額であり、\n"
                     "記録されない取引の量を示すものではない（考察 5.2）。\n"
                     "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2024. This does not constitute an endorsement by Statistics Canada of this product.\n" + CENSUS)),
    "en": dict(file="図1_香港_流れ_2024_en.png", font="DejaVu Sans", titlesize=11,
               title="Figure 1. Hong Kong's recorded trade in eel fry, 2024: imports by origin and exports by destination",
               unit="HKD million (exporting countries' own records in brackets)",
               names={"USA": "United States", "CAN": "Canada", "HTI": "Haiti", "PHL": "Philippines", "MYS": "Malaysia", "OTH": "Others",
                      "KOR": "Republic of Korea", "JPN": "Japan", "CHN": "Mainland China", "TWN": "Taiwan"},
               us_note="(US records: {v})", ca_note="(Canada's records: {v};\nCanadian origin: {d})", re_note="(re-exports: {v})",
               hk="Hong Kong\nimports {i}\nexports {e}", gap="Imports less exports {v}",
               note=("Sources: Census and Statistics Department, Government of the Hong Kong SAR (Trade-IDDS, HKHS 03019210, year-to-date figures), via DATA.GOV.HK;\n"
                     "U.S. Census Bureau (International Trade API); exchange rates: Board of Governors of the Federal Reserve System (US), G.5A annual averages, via FRED.\n"
                     "Compiled by Ambage Lab. Exports are domestic exports and re-exports combined. Bracketed figures are the exporters' records of all their exports of live eels to\n"
                     "Hong Kong, including adult eels. The figure sets recorded totals side by side; it does not trace individual consignments. 'Imports less exports' is a difference,\n"
                     "not a measure of unrecorded trade (Section 5.2). " + CENSUS + "\n"
                     "Adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2024. This does not constitute an endorsement by Statistics Canada of this product.")),
}[LANG]
SURFACE, INK, INK2, LEAD = "#ffffff", "#191919", "#666666", "#9a9a9a"
COL = {"USA": "#00b894", "CAN": "#257de0", "HTI": "#a6a6a6", "PHL": "#bcbcbc", "MYS": "#cfcfcf", "OTH": "#dedede"}
C_HK, C_HK_L, C_GAP = "#f47230", "#f9b994", "#d9d9d9"  # 輸入と輸出の差は灰
FS, LS = 9, 1.25  # 名札の文字の大きさと行間
plt.rcParams.update({"font.size": FS, "text.color": INK, "hatch.linewidth": 0.8})
if T["font"]:
    plt.rcParams["font.family"] = T["font"]
FIG_W, FIG_H, AX_B, AX_H = 9, 5.35, 0.172, 0.651
fig = plt.figure(figsize=(FIG_W, FIG_H), dpi=200)
fig.patch.set_facecolor(SURFACE)
ax = fig.add_axes([0.0, AX_B, 1.0, AX_H]); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
LINE = FS * LS / 72 / (FIG_H * AX_H)  # 名札1行の高さ（軸の単位）

XL, XH, XR, NW = 0.34, 0.53, 0.70, 0.016  # 左の節・香港・右の節の位置と幅
TOP, H, G = 0.94, 0.80, 0.022            # 上端、高さ、節の間隔
s = (H - G * (len(left) - 1)) / tot_imp   # 金額→高さ


def band(x0, y0t, y0b, x1, y1t, y1b, color, alpha, hatch=None):
    xm = (x0 + x1) / 2
    verts = [(x0, y0t), (xm, y0t), (xm, y1t), (x1, y1t), (x1, y1b), (xm, y1b), (xm, y0b), (x0, y0b), (x0, y0t)]
    codes = [MPath.MOVETO, MPath.CURVE4, MPath.CURVE4, MPath.CURVE4, MPath.LINETO, MPath.CURVE4, MPath.CURVE4, MPath.CURVE4, MPath.CLOSEPOLY]
    ax.add_patch(PathPatch(MPath(verts, codes), facecolor=color, alpha=alpha, edgecolor="none", hatch=hatch, zorder=1))


def dodge(desired, nlines, pad=0.008):
    """名札の中心（上から順）を、重ならないよう動かす。重なる名札はまとめ、その中心を元の位置の平均に合わせる。"""
    hh = [n * LINE / 2 for n in nlines]

    def layout(c):
        i0, i1 = c
        rel = [0.0]
        for k in range(i0 + 1, i1 + 1):
            rel.append(rel[-1] - (hh[k - 1] + hh[k] + pad))
        off = sum(desired[k] - rel[k - i0] for k in range(i0, i1 + 1)) / (i1 - i0 + 1)
        return [off + r for r in rel]

    cl = []
    for i in range(len(desired)):
        cl.append([i, i])
        while len(cl) > 1:
            a, b = cl[-2], cl[-1]
            if layout(a)[-1] - hh[a[1]] - pad < layout(b)[0] + hh[b[0]]:
                cl[-2:] = [[a[0], b[1]]]
            else:
                break
    return [y for c in cl for y in layout(c)]


def put_labels(items, x_node, side):
    """items: (文字列, 節の中心)。左は右寄せ、右は左寄せ。ずれた名札には引出線を付ける。"""
    ys = dodge([c for _, c in items], [t.count("\n") + 1 for t, _ in items])
    sgn = -1 if side == "left" else 1
    for (txt, c), y in zip(items, ys):
        x_txt = x_node + sgn * 0.014
        if abs(y - c) > 0.012:
            ax.plot([x_node + sgn * 0.002, x_node + sgn * 0.011], [c, y], color=LEAD, lw=0.6, zorder=2)
        ax.text(x_txt, y, txt, ha="right" if side == "left" else "left", va="center", fontsize=FS, color=INK, linespacing=LS)


# 左：原産国別の輸入
y, hk_y = TOP, TOP - (H - tot_imp * s) / 2
hk_top = hk_y
items = []
for c, v in left:
    h = v * s
    ax.add_patch(Rectangle((XL - NW, y - h), NW, h, color=COL[c], zorder=3))
    band(XL, y, y - h, XH - NW / 2, hk_y, hk_y - h, COL[c], 0.45)
    nm = f"{T['names'][c]}  {f1(v)}"
    if c == "USA":
        nm += "\n" + T["us_note"].format(v=f1(us_rec))
    elif c == "CAN":
        nm += "\n" + T["ca_note"].format(v=f1(ca_rec), d=f1(ca_dom))
    items.append((nm, y - h / 2))
    y -= h + G; hk_y -= h
put_labels(items, XL - NW, "left")
ax.add_patch(Rectangle((XH - NW / 2, hk_top - tot_imp * s), NW, tot_imp * s, color=C_HK, zorder=3))
# 右：仕向先別の輸出と、輸入と輸出の差
outs = right + ([("OTHX", other_ex, 0.0)] if other_ex >= 0.05 else [])
y_hk = hk_top
yr = TOP - (H - tot_imp * s - G * len(outs)) / 2
items = []
for c, v, rr in outs:
    h = v * s
    ax.add_patch(Rectangle((XR, yr - h), NW, h, color=C_HK, zorder=3))
    band(XH + NW / 2, y_hk, y_hk - h, XR, yr, yr - h, C_HK_L, 0.55)
    txt = f"{T['names'].get(c, c)}  {f1(v)}"
    if rr >= 1:
        txt += "\n" + T["re_note"].format(v=f1(rr))
    items.append((txt, yr - h / 2))
    y_hk -= h; yr -= h + G
hg = gap * s
band(XH + NW / 2, y_hk, y_hk - hg, XR, yr, yr - hg, C_GAP, 0.7)
items.append((T["gap"].format(v=f1(gap)), yr - hg / 2))
put_labels(items, XR + NW, "right")
ax.text(XH, hk_top + 0.012, T["hk"].format(i=f1(tot_imp), e=f1(tot_ex)), ha="center", va="bottom", fontsize=9.2, color=INK,
        weight="bold", linespacing=1.2)
fig.text(0.01, 0.985, T["title"], fontsize=T["titlesize"], color=INK, va="top", weight="bold")
fig.text(0.01, 0.917, T["unit"], fontsize=9, color=INK2, va="bottom")
fig.text(0.01, 0.012, T["note"], fontsize=7.2, color=INK2, va="bottom", linespacing=1.35)
fig.savefig(OUT / T["file"], facecolor=SURFACE)
print("saved", T["file"], round(tot_imp, 1), round(tot_ex, 1), round(gap, 1), round(us_rec, 1), round(ca_rec, 1), round(ca_dom, 1))
