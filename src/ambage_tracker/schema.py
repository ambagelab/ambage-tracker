"""正規化した貿易統計（ファクト表）の列定義と検証。

1行は「取得元・報告国・相手国・流れ・月・品目コード」ごとの数量と金額を表す。
数量が非公表（N.A.）などで得られない場合は quantity を欠損とし、quantity_status に理由を記録する。
欠損を0とは扱わない（0と「不明」を区別する）。
"""

from __future__ import annotations

import re

import pandas as pd

from .config import EXPORT_FLOWS, FLOWS, PARTNER_BASES, PERIOD_RE

# 年の値（年の合計など）の period。統合（warehouse）には入れず、補足のデータ（data/supplementary/）として保存する
YEAR_RE = re.compile(r"^\d{4}$")

# 列名: (型, 必須か)
COLUMNS = {
    "source_id": ("str", True),
    "reporter": ("str", True),
    "partner": ("str", True),
    "partner_basis": ("str", True),
    "flow": ("str", True),
    "period": ("str", True),
    "code_scheme": ("str", True),
    "national_code": ("str", True),
    "quantity": ("float", True),
    "quantity_unit": ("str", True),
    "value": ("float", True),
    "currency": ("str", True),
    "value_scale": ("float", True),
    "origin": ("str", False),
    "quantity_status": ("str", False),
    "value_basis": ("str", False),
    "retrieved_at": ("str", False),
    "raw_sha256": ("str", False),
    "source_url": ("str", False),
    "note": ("str", False),
}

# 同じ統計値を表す行のキー（取得し直した場合は retrieved_at が新しい行を残す）
KEY = ["source_id", "reporter", "partner", "partner_basis", "flow", "period", "national_code", "origin"]


def _as_str(series: pd.Series) -> pd.Series:
    return series.astype(object).map(lambda v: None if pd.isna(v) else str(v))


def validate_facts(df: pd.DataFrame, period_re=None) -> pd.DataFrame:
    """列と値を検証し、型をそろえたコピーを返す。

    period は月（YYYY-MM）とする。period_re を与えた場合はその形式で検証する（年の値など、補足のデータに使う）。
    """
    pattern = period_re or PERIOD_RE
    expect = "YYYY-MM" if pattern is PERIOD_RE else pattern.pattern
    missing = [c for c, (_, req) in COLUMNS.items() if req and c not in df.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")
    out = df.copy()
    for col, (kind, _) in COLUMNS.items():
        if col not in out.columns:
            out[col] = None
        if kind == "float":
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
        else:
            out[col] = _as_str(out[col])

    bad = ~out["flow"].isin(FLOWS)
    if bad.any():
        raise ValueError(f"unknown flow values: {sorted(set(out.loc[bad, 'flow'].astype(str)))}")
    bad = ~out["partner_basis"].isin(PARTNER_BASES)
    if bad.any():
        raise ValueError(f"unknown partner_basis values: {sorted(set(out.loc[bad, 'partner_basis'].astype(str)))}")
    bad = ~out["period"].map(lambda p: bool(p) and bool(pattern.match(p)))
    if bad.any():
        raise ValueError(f"bad period values (expect {expect}): {sorted(set(out.loc[bad, 'period'].astype(str)))[:5]}")

    status = out["quantity_status"]
    out["quantity_status"] = [
        s if s is not None else ("reported" if pd.notna(q) else "missing")
        for s, q in zip(status, out["quantity"])
    ]

    # 二重計上の防止：同じ取得元・報告国・月で「export（合計）」と内訳（地場輸出・再輸出）を混在させない
    exp = out[out["flow"].isin(EXPORT_FLOWS)]
    if not exp.empty:
        kinds = exp.groupby(["source_id", "reporter", "period"])["flow"].agg(set)
        mixed = kinds[kinds.map(lambda s: "export" in s and bool(s & {"domestic_export", "re_export"}))]
        if len(mixed):
            raise ValueError(f"'export' rows mixed with domestic/re-export rows: {list(mixed.index)[:5]}")

    return out[list(COLUMNS)].reset_index(drop=True)


def empty_facts() -> pd.DataFrame:
    return validate_facts(pd.DataFrame({c: [] for c, (_, req) in COLUMNS.items() if req}))


def deduplicate(df: pd.DataFrame) -> pd.DataFrame:
    """同じキーの行が複数回取得されている場合、最も新しい取得を残す。"""
    if df.empty:
        return df
    ordered = df.assign(_r=df["retrieved_at"].fillna("")).sort_values("_r", kind="stable")
    return ordered.drop_duplicates(subset=KEY, keep="last").drop(columns="_r").reset_index(drop=True)
