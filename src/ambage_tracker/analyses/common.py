"""分析に共通の道具：月の範囲、取得済みの範囲（カバレッジ）、集計。"""

from __future__ import annotations

from typing import Iterable, Optional

import pandas as pd

from ..transform import flow_family

Coverage = set  # {(reporter, flow_family, period)}


def month_range(start: str, end: str) -> list[str]:
    return [str(p) for p in pd.period_range(pd.Period(start, "M"), pd.Period(end, "M"), freq="M")]


def coverage_from_facts(facts: pd.DataFrame) -> Coverage:
    """データがある（報告国, 流れ, 月）の組を推定する。

    取得元が範囲を記録していない場合の代替。取引が1件もない月は「未取得」と区別できないため、
    取得時に記録したカバレッジ（data/staging/*_coverage.parquet）を優先して使う。
    """
    return set(zip(facts["reporter"], facts["flow"].map(flow_family), facts["period"]))


def coverage_from_table(table: Optional[pd.DataFrame]) -> Coverage:
    if table is None or table.empty:
        return set()
    return set(zip(table["reporter"], table["flow_family"], table["period"]))


def side_totals(rows: pd.DataFrame) -> pd.DataFrame:
    """月ごとの対象数量の合計と、欠損・推計の件数。"""
    if rows.empty:
        return pd.DataFrame({c: pd.Series(dtype="float64") for c in ["qty", "n_rows", "n_qty_missing", "n_estimated"]})
    g = rows.groupby("period")
    return pd.DataFrame(
        {
            "qty": g["qty_in_scope"].sum(min_count=1),
            "n_rows": g.size(),
            "n_qty_missing": g["qty_in_scope"].apply(lambda s: int(s.isna().sum())),
            "n_estimated": g["qty_estimated"].sum().astype(int),
        }
    )


def fill_covered(qty: pd.Series, n_rows: pd.Series, covered: Iterable[bool]) -> pd.Series:
    """取得済みで行がない月は0、未取得の月は欠損とする。行があって数量が欠損の月は欠損のまま。"""
    covered = pd.Series(list(covered), index=qty.index)
    out = qty.copy()
    out[covered & n_rows.isna()] = 0.0
    out[~covered] = float("nan")
    return out
