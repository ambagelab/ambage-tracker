# 公開調査1 米国→香港の突き合わせの表（年別、10月〜翌1月）
# 使い方：python scripts/eel_2026_us_hk_tables.py <追跡ツールのフォルダ> <出力のフォルダ>
# 前提：data/staging の米国・香港・カナダの取り込み済みファイル。pandas と pyarrow（追跡ツールの依存に含まれる）。
#       年の表の香港の値は、年の累計（後の修正を含む。data/supplementary/hk_annual_*）を用いる。2026年は9月までの累計（第1.1版で改めた）。10月〜翌1月は月の値による
# 列名は英語とし、意味は columns_glossary.csv（Zenodo の記録に収録）に日英で記す（2026年12月1日決定）。
import sys, glob
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP
import pandas as pd

r1 = lambda t: str(Decimal(int(round(t * 1000))).scaleb(-3).quantize(Decimal("0.1"), ROUND_HALF_UP))  # kg の整数から四捨五入
ROOT = Path(sys.argv[1]); OUT = Path(sys.argv[2]); END = "2026-09"
st = ROOT / "data/staging"
us = pd.read_parquet(st / "us_0301920000_2015-01_2026-10.parquet")
hk = pd.read_parquet(st / "hk_03019210_2015-01_2026-10.parquet")
ca = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(st / "ca_statcan_cimt_ca_exports_*_030192.parquet")))])
us = us[(us.partner == "HKG") & (us.period <= END)]
hk = hk[(hk.flow == "import") & (hk.partner == "USA") & (hk.period <= END)]
ca = ca[(ca.partner == "HKG") & (ca.flow == "re_export") & (ca.period <= END)]
US, CA, HK = "us_exports_to_hk_t", "ca_reexports_to_hk_t", "hk_imports_us_origin_fry_t"
UNKNOWN = [CA, "upper_bound_t", "excess_over_upper_bound_t"]  # カナダの値が未取得の行は空欄にする

def table(key):
    t = pd.DataFrame({
        US: us.groupby(us.period.map(key)).quantity.sum() / 1000,
        CA: ca.groupby(ca.period.map(key)).quantity.sum() / 1000,
        HK: hk.groupby(hk.period.map(key)).quantity.sum() / 1000,
    })
    t = t[t.index.notna()].fillna(0)
    t["hk_minus_us_t"] = t[HK] - t[US]
    t["upper_bound_t"] = t[US] + t[CA]
    t["excess_over_upper_bound_t"] = (t[HK] - t["upper_bound_t"]).clip(lower=0)
    return t

year = table(lambda p: p[:4])
a = pd.read_parquet(ROOT / "data/supplementary/hk_annual_03019210_2015_2025.parquet")
a = a[(a.statistic == "annual") | ((a.statistic == "ytd") & (a.through_month == END))]
a = a[(a.flow == "import") & (a.partner == "USA")].set_index("period")
for y in a.index.intersection(year.index):
    year.loc[y, HK] = a.loc[y, "quantity"] / 1000
year["hk_minus_us_t"] = year[HK] - year[US]
year["excess_over_upper_bound_t"] = (year[HK] - year["upper_bound_t"]).clip(lower=0)
year.loc[year.index < "2023", UNKNOWN] = float("nan")  # カナダの一括ファイルは2023年から
year.index.name = "year"

def win(p):
    y, m = int(p[:4]), int(p[5:])
    return f"{y}/{str(y + 1)[2:]}" if m >= 10 else (f"{y - 1}/{str(y)[2:]}" if m == 1 else None)

w = table(win)
w = w[w.index >= "2015/16"]  # 2014/15 は2014年10〜12月が未取得
w.loc[w.index < "2023/24", UNKNOWN] = float("nan")  # 2022年10〜12月までのカナダの値が未取得
w.index.name = "season_oct_jan"
year.round(3).to_csv(OUT / "表_米国_香港_年別.csv", encoding="utf-8-sig")
w.round(3).to_csv(OUT / "表_米国_香港_10月〜1月.csv", encoding="utf-8-sig")
print(year.loc["2020":].round(1).to_string()); print(w.round(1).to_string())
s = w.loc["2017/18":]
print("2017/18〜2025/26 計：香港", r1(s[HK].sum()), "米国", r1(s[US].sum()))
mm = lambda d, a, b: r1(d[(d.period >= a) & (d.period <= b)].quantity.sum() / 1000)
print("2024-10〜2025-03：香港", mm(hk, "2024-10", "2025-03"), "米国", mm(us, "2024-10", "2025-03"), "カナダ再輸出", mm(ca, "2024-10", "2025-03"))
