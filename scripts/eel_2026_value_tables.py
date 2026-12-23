# 公開調査1 金額による表（表5：米国→香港、表6：香港の稚魚の輸入と輸出）
# 使い方：python scripts/eel_2026_value_tables.py <追跡ツールのフォルダ> <出力のフォルダ>
# 前提：data/staging の米国・香港・カナダの取り込み済みファイルと reference/fx_annual_fed_g5a.csv。2026年は1〜9月、為替は2025年の率で近似。
#       香港の年の値は、年の累計（後の修正を含む。data/supplementary/hk_annual_*）を用いる。2026年は9月までの累計（第1.1版で改めた）。
#       10月〜翌1月の集計は月の値による
# 列名は英語（意味は columns_glossary.csv）。
import sys, glob
from pathlib import Path
import pandas as pd

ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2]); END = "2026-09"
st = ROOT / "data/staging"
fx = pd.read_csv(ROOT / "reference/fx_annual_fed_g5a.csv", dtype={"year": str}).set_index("year")
rate = lambda y, col: fx[col].get(y, fx[col]["2025"])
hk = pd.read_parquet(st / "hk_03019210_2015-01_2026-10.parquet"); hk = hk[hk.period <= END].copy()
hk["year"] = hk.period.str[:4]; hk["hkd_m"] = hk.value * hk.value_scale / 1e6
us = pd.read_parquet(st / "us_0301920000_2015-01_2026-10.parquet"); us = us[(us.partner == "HKG") & (us.period <= END)].copy()
us["year"] = us.period.str[:4]; us["hkd_m"] = [v * rate(y, "hkd_per_usd") / 1e6 for v, y in zip(us.value, us.year)]
ca = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(st / "ca_statcan_cimt_ca_exports_*_030192.parquet")))])
ca = ca[(ca.partner == "HKG") & (ca.flow == "re_export") & (ca.period <= END)].copy(); ca["year"] = ca.period.str[:4]
ca["hkd_m"] = [v * rate(y, "hkd_per_usd") / rate(y, "cad_per_usd") / 1e6 for v, y in zip(ca.value, ca.year)]

# 香港の年の累計（2015〜2025年と、2026年9月までの累計）
a = pd.read_parquet(ROOT / "data/supplementary/hk_annual_03019210_2015_2025.parquet")
a = a[(a.statistic == "annual") | ((a.statistic == "ytd") & (a.through_month == END))]
def ytd(flows, partner=None):
    d = a[a.flow.isin(flows)]
    return (d[d.partner == partner] if partner else d).groupby("period")[["quantity", "value"]].sum()

# 表5：米国→香港（金額）
hu = hk[(hk.flow == "import") & (hk.partner == "USA")]
t5 = pd.DataFrame({"us_exports_to_hk_hkd_m": us.groupby("year").hkd_m.sum(),
                   "ca_reexports_to_hk_hkd_m": ca.groupby("year").hkd_m.sum(),
                   "hk_imports_us_origin_fry_hkd_m": hu.groupby("year").hkd_m.sum()}).fillna(0)
t5.loc[t5.index < "2023", "ca_reexports_to_hk_hkd_m"] = float("nan")  # カナダの再輸出は2023年から
yu = ytd(["import"], "USA")
for y in yu.index.intersection(t5.index):
    t5.loc[y, "hk_imports_us_origin_fry_hkd_m"] = yu.loc[y, "value"] / 1000
t5["ratio_hk_to_us"] = t5.hk_imports_us_origin_fry_hkd_m / t5.us_exports_to_hk_hkd_m
t5.index.name = "year"
t5.round(3).to_csv(OUT / "表_米国_香港_金額_年別.csv", encoding="utf-8-sig")

# 表6：香港の稚魚の輸入と輸出（数量・金額・単価）
imp = hk[hk.flow == "import"].groupby("year").agg(q=("quantity", "sum"), v=("hkd_m", "sum"))
exp = hk[hk.flow.isin(["domestic_export", "re_export"])].groupby("year").agg(q=("quantity", "sum"), v=("hkd_m", "sum"))
t6 = pd.DataFrame({"hk_imports_t": imp.q / 1000, "hk_exports_t": exp.q / 1000, "hk_imports_hkd_m": imp.v, "hk_exports_hkd_m": exp.v})
yi, ye = ytd(["import"]), ytd(["domestic_export", "re_export"])
for y in t6.index:
    if y in yi.index:
        t6.loc[y, ["hk_imports_t", "hk_imports_hkd_m"]] = [yi.loc[y, "quantity"] / 1000, yi.loc[y, "value"] / 1000]
    if y in ye.index:
        t6.loc[y, ["hk_exports_t", "hk_exports_hkd_m"]] = [ye.loc[y, "quantity"] / 1000, ye.loc[y, "value"] / 1000]
t6["import_unit_value_hkd_per_kg"] = t6.hk_imports_hkd_m * 1e6 / (t6.hk_imports_t * 1000)
t6["export_unit_value_hkd_per_kg"] = t6.hk_exports_hkd_m * 1e6 / (t6.hk_exports_t * 1000)
t6["unit_value_ratio_export_to_import"] = t6.export_unit_value_hkd_per_kg / t6.import_unit_value_hkd_per_kg
t6["value_gap_import_minus_export_share"] = (t6.hk_imports_hkd_m - t6.hk_exports_hkd_m) / t6.hk_imports_hkd_m
t6.index.name = "year"
t6.round(4).to_csv(OUT / "表_香港_出入り_年別.csv", encoding="utf-8-sig")

# 10月〜翌1月（金額）
def win(p):
    y, m = int(p[:4]), int(p[5:])
    return f"{y}/{str(y + 1)[2:]}" if m >= 10 else (f"{y - 1}/{str(y)[2:]}" if m == 1 else None)
w = pd.DataFrame({"hk": hu.assign(w=hu.period.map(win)).groupby("w").hkd_m.sum(),
                  "us": us.assign(w=us.period.map(win)).groupby("w").hkd_m.sum()}).fillna(0).loc["2017/18":"2025/26"]
print(t5.round(2).to_string()); print(t6.round(2).to_string())
print("Oct-Jan 2017/18-2025/26:", w.sum().round(1).to_dict(), "| all seasons HK>US:", bool((w.hk > w.us).all()))
