# 公開調査1 付録A：香港の日本原産の稚魚の輸入（漁期＝11月〜翌5月）と、2025年4月の日本と台湾の差（第1.1版で追加）
# 使い方：python scripts/eel_2026_appendix_a_japan.py <追跡ツールのフォルダ>
# 前提：data/staging の香港（原産国別、月の値）と日本（輸出）、data/supplementary/hk_import_routes_*.parquet（積出国別、月の値）
# 漁期の計は、改められない月の値による（3.4）。追跡ツールの season_of は11月〜翌10月の全ての月を漁期に割り当てるため、ここでは用いない。
import sys, glob
from pathlib import Path
import pandas as pd

ROOT = Path(sys.argv[1]); st = ROOT / "data/staging"
hk = pd.read_parquet(st / "hk_03019210_2015-01_2026-10.parquet"); hk = hk[hk.flow == "import"]
r = pd.read_parquet(ROOT / "data/supplementary/hk_import_routes_03019210_2015-01_2026-10.parquet")
def season(d, partner, y):
    s = d[(d.partner == partner) & (d.period >= f"{y - 1}-11") & (d.period <= f"{y}-05")]
    return round(s.quantity.sum() / 1000, 3), round(s.value.sum() / 1000, 3)
for y in range(2016, 2027):
    print(y, "Japanese origin (t, HKD m):", season(hk, "JPN", y), "| consigned from Japan:", season(r, "JPN", y))
one = lambda d, p, m: (d[(d.partner == p) & (d.period == m)].quantity.sum() / 1000, d[(d.partner == p) & (d.period == m)].value.sum() / 1000)
m = "2025-04"
jo, jc, to, tc = one(hk, "JPN", m), one(r, "JPN", m), one(hk, "TWN", m), one(r, "TWN", m)
print("April 2025, Japan origin less consigned:", [round(a - b, 3) for a, b in zip(jo, jc)], "| Taiwan consigned less origin:", [round(a - b, 3) for a, b in zip(tc, to)])
