"""品目の割り当て、単位の換算、単価による判別、漁期の付与。

prepare() が、ファクト表から1つの品目の分析用の表を作る入口である。
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from .config import FLOWS, Commodity, Season, UnitValueBand, Window, normalize_code

# 単位 → (次元, 標準単位への換算係数)
UNIT_FACTORS = {
    "KG": ("KG", 1.0), "KGM": ("KG", 1.0), "KGS": ("KG", 1.0), "KILOGRAM": ("KG", 1.0), "KILOGRAMS": ("KG", 1.0),
    "G": ("KG", 0.001), "GRM": ("KG", 0.001),
    "T": ("KG", 1000.0), "TNE": ("KG", 1000.0), "MT": ("KG", 1000.0), "TON": ("KG", 1000.0),
    "LB": ("KG", 0.45359237), "LBS": ("KG", 0.45359237),
    "M3": ("M3", 1.0), "MTQ": ("M3", 1.0), "CBM": ("M3", 1.0),
}


def season_of(period: str, season: Season) -> int:
    """月（YYYY-MM）が属する漁期・年度を返す。"""
    year, month = int(period[:4]), int(period[5:7])
    if season.start_month == 1:
        return year
    start_year = year if month >= season.start_month else year - 1
    return start_year + 1 if season.label == "end_year" else start_year


def in_window(period: str, window: Optional[Window]) -> bool:
    return window is None or int(period[5:7]) in window.months


def periods_of_season(key: int, season: Season, window: Optional[Window] = None) -> list[str]:
    """漁期・年度（key）に属する月（YYYY-MM）の一覧。window を与えれば、その月だけに絞る。"""
    start_year = key - 1 if (season.label == "end_year" and season.start_month != 1) else key
    first = pd.Period(f"{start_year}-{season.start_month:02d}", "M")
    periods = [str(first + i) for i in range(12)]
    return [p for p in periods if in_window(p, window)]


def assign_commodity(facts: pd.DataFrame, commodity: Commodity) -> pd.DataFrame:
    """品目コードの対応（設定ファイル）に従って、対象品目の行を取り出す。

    対応は「報告国・流れ・コード体系」が一致し、品目コードが設定のコードで始まり、
    月が対応の有効期間（valid_from〜valid_to）に入る行とする。
    """
    codes = facts["national_code"].map(lambda c: normalize_code(c) if c is not None else "")
    selected = pd.Series(False, index=facts.index)
    precision = pd.Series(None, index=facts.index, dtype=object)
    separation = pd.Series(None, index=facts.index, dtype=object)
    verified = pd.Series(None, index=facts.index, dtype=object)
    for reporter in commodity.codes:
        for flow in FLOWS:
            for m in commodity.mappings_for(reporter, flow):
                prefixes = tuple(m.codes)
                sel = (
                    (facts["reporter"] == reporter)
                    & (facts["flow"] == flow)
                    & (facts["code_scheme"] == m.scheme)
                    & codes.map(lambda c: c.startswith(prefixes))
                    & facts["period"].map(lambda p: m.covers(p) if p else False)
                ).astype(bool)
                selected |= sel
                precision.loc[sel] = m.precision
                separation.loc[sel] = m.separation
                verified.loc[sel] = m.verified
    out = facts.loc[selected].copy()
    out["commodity_id"] = commodity.id
    out["mapping_precision"] = precision[selected].values
    out["mapping_separation"] = separation[selected].values
    out["mapping_verified"] = verified[selected].values
    return out.reset_index(drop=True)


def add_standard_quantity(df: pd.DataFrame, commodity: Commodity) -> pd.DataFrame:
    """数量を品目の標準単位（KG など）に換算する。次元が違う単位は換算せず欠損にする。"""
    out = df.copy()
    std, ok = [], []
    for q, unit in zip(out["quantity"], out["quantity_unit"]):
        dim = UNIT_FACTORS.get(str(unit).strip().upper()) if unit is not None else None
        good = dim is not None and dim[0] == commodity.standard_unit
        ok.append(good)
        std.append(float(q) * dim[1] if good and pd.notna(q) else np.nan)
    out["quantity_std"] = np.array(std, dtype="float64")
    out["unit_ok"] = ok
    return out


def classify_unit_value(q: float, v: float, separation: str, band: Optional[UnitValueBand]):
    """単価で対象品目の数量を判別する。戻り値は（区分, 対象数量, 推計か）。

    - target：単価が対象品目の下限以上 → 全量を対象とする
    - other：単価が対象外の上限以下 → 対象数量は0
    - mixed：中間 → 参考単価で数量を按分する（推計）
    """
    if pd.isna(q):
        return "unknown_quantity", np.nan, False
    if q == 0:
        return "zero", 0.0, False
    if separation != "unit_value":
        return "target", float(q), False
    if band is None or pd.isna(v):
        return "unknown_unit_value", np.nan, False
    uv = v / q
    if uv >= band.target_min:
        return "target", float(q), False
    if uv <= band.other_max:
        return "other", 0.0, False
    qt = (v - q * band.other_ref) / (band.target_ref - band.other_ref)
    return "mixed", float(min(max(qt, 0.0), q)), True


def separate_by_unit_value(df: pd.DataFrame, commodity: Commodity) -> pd.DataFrame:
    out = df.copy()
    value_local = out["value"] * out["value_scale"]
    out["unit_value_local"] = (value_local / out["quantity_std"]).where(out["quantity_std"] > 0)
    classes, qtys, ests = [], [], []
    for q, v, sep, cur in zip(out["quantity_std"], value_local, out["mapping_separation"], out["currency"]):
        band = commodity.unit_value_bands.get(cur) if cur is not None else None
        c, qt, e = classify_unit_value(q, v, sep, band)
        classes.append(c)
        qtys.append(qt)
        ests.append(e)
    out["uv_class"] = classes
    out["qty_in_scope"] = np.array(qtys, dtype="float64")
    out["qty_estimated"] = ests
    return out


def prepare(facts: pd.DataFrame, commodity: Commodity) -> pd.DataFrame:
    """ファクト表から、1つの品目の分析用の表を作る。"""
    df = assign_commodity(facts, commodity)
    df = add_standard_quantity(df, commodity)
    df = separate_by_unit_value(df, commodity)
    df["season"] = pd.Series([season_of(p, commodity.season) for p in df["period"]], index=df.index, dtype="Int64")
    df["year"] = pd.Series([int(p[:4]) for p in df["period"]], index=df.index, dtype="Int64")
    df["in_balance_window"] = [in_window(p, commodity.balance_window) for p in df["period"]]
    return df


def flow_family(flow: str) -> str:
    return "import" if flow == "import" else "export"
