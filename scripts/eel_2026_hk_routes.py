# 公開調査1 香港の稚魚の輸入の経路：積出国別と原産国別の比較、積出国の基準による米国・カナダとの突き合わせ（年別）
# 使い方：python scripts/eel_2026_hk_routes.py <追跡ツールのフォルダ> <出力のフォルダ>
# 前提：data/supplementary/hk_import_routes_*.parquet（fetch-hk-routes）、data/staging の香港・米国の取り込み済みファイル、
#       outputs/eel_2026/rows_used.csv（カナダ）、reference/fx_annual_fed_g5a.csv。2026年は1〜9月、為替は2025年の率で近似。
# 積出国別の値は月の値しかないため、比較の両側とも月の値の和を用いる（年の累計ではない）。列名は英語（意味は columns_glossary.csv）。
import sys
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import pandas as pd

ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2]); END = "2026-09"
fx = pd.read_csv(ROOT / "reference/fx_annual_fed_g5a.csv", dtype={"year": str}).set_index("year")
rate = lambda y, col: fx[col].get(y, fx[col]["2025"])
r = pd.read_parquet(ROOT / "data/supplementary/hk_import_routes_03019210_2015-01_2026-10.parquet")
hk = pd.read_parquet(ROOT / "data/staging/hk_03019210_2015-01_2026-10.parquet")
r = r[r.period <= END].assign(year=lambda d: d.period.str[:4], hkd_m=lambda d: d.value / 1000, t=lambda d: d.quantity / 1000)
imp = hk[(hk.flow == "import") & (hk.period <= END)].assign(year=lambda d: d.period.str[:4], hkd_m=lambda d: d.value / 1000,
                                                             t=lambda d: d.quantity / 1000)
# 1 積出国別と原産国別（主な国）
KEYS = ["CAN", "USA", "HTI", "DOM", "JPN", "TWN", "CHN", "KOR", "PHL", "MYS", "VNM"]
cons = r.groupby(["year", "partner"])[["t", "hkd_m"]].sum()
orig = imp.groupby(["year", "partner"])[["t", "hkd_m"]].sum()
both = cons.join(orig, how="outer", lsuffix="_c", rsuffix="_o").fillna(0).reset_index()
both = both[both.partner.isin(KEYS)].rename(columns={
    "partner": "country", "t_c": "hk_imports_consigned_from_t", "hkd_m_c": "hk_imports_consigned_from_hkd_m",
    "t_o": "hk_imports_origin_t", "hkd_m_o": "hk_imports_origin_hkd_m"})
both["consigned_minus_origin_hkd_m"] = both.hk_imports_consigned_from_hkd_m - both.hk_imports_origin_hkd_m
both.round(3).to_csv(OUT / "表_香港_積出国と原産国_年別.csv", index=False, encoding="utf-8-sig")

# 2 積出国の基準による突き合わせ：香港の「米国（カナダ）から送られた」輸入と、米国（カナダ）の香港向け輸出
us = pd.read_parquet(ROOT / "data/staging/us_0301920000_2015-01_2026-10.parquet")
us = us[(us.partner == "HKG") & (us.period <= END)].assign(year=lambda d: d.period.str[:4])
us["hkd_m"] = [v * rate(y, "hkd_per_usd") / 1e6 for v, y in zip(us.value, us.year)]
u = pd.read_csv(ROOT / "outputs/eel_2026/rows_used.csv", dtype={"period": str})
ca = u[(u.reporter == "CAN") & (u.partner == "HKG") & u.flow.isin(["export", "domestic_export", "re_export"]) & (u.period <= END)].copy()
ca["year"] = ca.period.str[:4]
ca["hkd_m"] = [v * s * rate(y, "hkd_per_usd") / rate(y, "cad_per_usd") / 1e6 for v, s, y in zip(ca.value, ca.value_scale, ca.year)]
g = lambda d, c: d[d.partner == c].groupby("year").hkd_m.sum()
m = pd.DataFrame({
    "us_exports_to_hk_hkd_m": us.groupby("year").hkd_m.sum(),
    "hk_imports_consigned_from_us_hkd_m": g(r, "USA"),
    "hk_imports_us_origin_hkd_m": g(imp, "USA"),
    "ca_exports_to_hk_hkd_m": ca.groupby("year").hkd_m.sum(),
    "hk_imports_consigned_from_ca_hkd_m": g(r, "CAN"),
    "hk_imports_ca_origin_hkd_m": g(imp, "CAN"),
}).fillna(0)
m["ratio_hk_consigned_to_us_exports"] = m.hk_imports_consigned_from_us_hkd_m / m.us_exports_to_hk_hkd_m
m["ratio_hk_consigned_to_ca_exports"] = m.hk_imports_consigned_from_ca_hkd_m / m.ca_exports_to_hk_hkd_m
m["fx_note"] = ["2025 rate used (2026 annual average not yet available); January-September" if y == "2026" else "" for y in m.index]
m.index.name = "year"
m.round(4).to_csv(OUT / "表_積出国基準_米国カナダ_香港_年別.csv", encoding="utf-8-sig")

# 3 ハイチ原産の稚魚：ハイチ以外から送られた分と、米国・カナダから送られた「原産国以外の分」
hh = pd.DataFrame({
    "hk_imports_haiti_origin_hkd_m": g(imp, "HTI"),
    "hk_imports_consigned_from_haiti_hkd_m": g(r, "HTI"),
    "us_consigned_minus_us_origin_hkd_m": g(r, "USA").sub(g(imp, "USA"), fill_value=0),
    "ca_consigned_minus_ca_origin_hkd_m": g(r, "CAN").sub(g(imp, "CAN"), fill_value=0),
}).fillna(0)
hh["haiti_origin_not_consigned_from_haiti_hkd_m"] = hh.hk_imports_haiti_origin_hkd_m - hh.hk_imports_consigned_from_haiti_hkd_m
hh["us_plus_ca_excess_hkd_m"] = hh.us_consigned_minus_us_origin_hkd_m + hh.ca_consigned_minus_ca_origin_hkd_m
hh.index.name = "year"
hh.round(3).to_csv(OUT / "表_ハイチ原産_積出国_年別.csv", encoding="utf-8-sig")

pd.set_option("display.width", 220)
# 報告書の表7・表8の行（丸める前の値から、四捨五入で作る）
q = lambda x, d: f"{Decimal(repr(float(x))).quantize(Decimal(d), ROUND_HALF_UP):,}"
print("Table 7")
for y in m.index:
    if y == "2026":
        continue
    a = m.loc[y]
    print(f"| {y} | {q(a.us_exports_to_hk_hkd_m, '0.1')} | {q(a.hk_imports_consigned_from_us_hkd_m, '0.1')} | "
          f"{q(a.ratio_hk_consigned_to_us_exports, '0.01')} | {q(a.ca_exports_to_hk_hkd_m, '0.1')} | "
          f"{q(a.hk_imports_consigned_from_ca_hkd_m, '0.1')} | {q(a.ratio_hk_consigned_to_ca_exports, '0.01')} |")
print("Table 8")
for y in [str(v) for v in range(2018, 2026)]:
    a = hh.loc[y]
    print(f"| {y} | {q(a.hk_imports_haiti_origin_hkd_m, '0.1')} | {q(a.hk_imports_consigned_from_haiti_hkd_m, '0.1')} | "
          f"{q(a.haiti_origin_not_consigned_from_haiti_hkd_m, '0.1')} | {q(a.us_consigned_minus_us_origin_hkd_m, '0.1')} | "
          f"{q(a.ca_consigned_minus_ca_origin_hkd_m, '0.1')} | {q(a.us_plus_ca_excess_hkd_m, '0.1')} |")
print(m.drop(columns="fx_note").round(2).to_string())
print(hh.round(1).to_string())
