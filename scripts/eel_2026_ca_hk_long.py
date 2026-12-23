# 公開調査1 カナダ→香港の長期の比較（2015〜2026年、年別）：数量・金額・単価
# 使い方：python scripts/eel_2026_ca_hk_long.py <追跡ツールのフォルダ> <出力のフォルダ>
# 前提：ambage analyze の出力（outputs/eel_2026/rows_used.csv）と、reference/fx_annual_fed_g5a.csv（為替の年平均）
#       香港の値は、年の累計（後の修正を含む。data/supplementary/hk_annual_*、fetch-hk-annual）を用いる。2026年は9月までの累計（第1.1版で改めた）
# 列名は英語（意味は columns_glossary.csv）。
import sys
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import pandas as pd

r1 = lambda t: str(Decimal(int(round(t * 1000))).scaleb(-3).quantize(Decimal("0.1"), ROUND_HALF_UP))
ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2]); END = "2026-09"
u = pd.read_csv(ROOT / "outputs/eel_2026/rows_used.csv", dtype={"period": str})
u = u[u.period <= END]
u["year"] = u.period.str[:4]
fx = pd.read_csv(ROOT / "reference/fx_annual_fed_g5a.csv", dtype={"year": str}).set_index("year")
fx["hkd_per_cad"] = fx.hkd_per_usd / fx.cad_per_usd

u["value_local"] = u.value * u.value_scale
ca = u[(u.reporter == "CAN") & (u.partner == "HKG") & u.flow.isin(["export", "domestic_export", "re_export"])]
hk = u[(u.reporter == "HKG") & (u.partner == "CAN") & (u.flow == "import")]
t = pd.DataFrame({
    "ca_exports_to_hk_all_live_eels_t": ca.groupby("year").quantity_std.sum() / 1000,
    "ca_exports_to_hk_fry_est_t": ca.groupby("year").qty_in_scope.sum() / 1000,
    "ca_exports_to_hk_value_cad_m": ca.groupby("year").value_local.sum() / 1e6,
    "hk_imports_ca_origin_fry_t": hk.groupby("year").quantity_std.sum() / 1000,
    "hk_imports_ca_origin_fry_value_hkd_m": hk.groupby("year").value_local.sum() / 1e6,
}).fillna(0)
# 香港の年の値は年の累計で置き換える（2026年は9月までの累計）
a = pd.read_parquet(ROOT / "data/supplementary/hk_annual_03019210_2015_2025.parquet")
a = a[(a.statistic == "annual") | ((a.statistic == "ytd") & (a.through_month == END))]
a = a[(a.flow == "import") & (a.partner == "CAN")].set_index("period")
for y in a.index.intersection(t.index):
    t.loc[y, "hk_imports_ca_origin_fry_t"] = a.loc[y, "quantity"] / 1000
    t.loc[y, "hk_imports_ca_origin_fry_value_hkd_m"] = a.loc[y, "value"] / 1000
t["hk_annual_basis"] = ["year_to_date" if y in a.index else "monthly_sum" for y in t.index]
t["ca_basis"] = ["total_exports" if y <= "2022" else "domestic_plus_reexports" for y in t.index]
t["ca_unit_value_cad_per_kg"] = (t.ca_exports_to_hk_value_cad_m * 1e6 / (t.ca_exports_to_hk_all_live_eels_t * 1000)).round(0)
t["hk_unit_value_hkd_per_kg"] = (t.hk_imports_ca_origin_fry_value_hkd_m * 1e6 / (t.hk_imports_ca_origin_fry_t * 1000)).round(0)
t["hkd_per_cad"] = fx.hkd_per_cad.reindex(t.index)
t["ca_exports_to_hk_value_hkd_m"] = t.ca_exports_to_hk_value_cad_m * t.hkd_per_cad
t["qty_ratio_hk_to_ca"] = t.hk_imports_ca_origin_fry_t / t.ca_exports_to_hk_all_live_eels_t
t["value_ratio_hk_to_ca"] = t.hk_imports_ca_origin_fry_value_hkd_m / t.ca_exports_to_hk_value_hkd_m
t.index.name = "year"
t.round(4).to_csv(OUT / "表_カナダ_香港_年別.csv", encoding="utf-8-sig")
show = pd.DataFrame({
    "CA_all_t": t.ca_exports_to_hk_all_live_eels_t.map(r1), "CA_fry_est_t": t.ca_exports_to_hk_fry_est_t.map(r1),
    "HK_t": t.hk_imports_ca_origin_fry_t.map(r1), "CA_CAD/kg": t.ca_unit_value_cad_per_kg, "HK_HKD/kg": t.hk_unit_value_hkd_per_kg,
    "CA_HKDm": t.ca_exports_to_hk_value_hkd_m.round(1), "HK_HKDm": t.hk_imports_ca_origin_fry_value_hkd_m.round(1),
    "qty_HK/CA": t.qty_ratio_hk_to_ca.round(2), "val_HK/CA": t.value_ratio_hk_to_ca.round(2), "basis": t.ca_basis,
})
print(show.to_string())
