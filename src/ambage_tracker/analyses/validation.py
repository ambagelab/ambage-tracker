"""検算：既知の公表値を、集計で再現できるかを確かめる。

status
  pass     目標値と一致する（expected_min の場合は下限以上）
  fail     取得の範囲が揃っているのに一致しない
  partial  取得の範囲が一部の月に限られ、判定できない（部分合計）
  no_data  取得した月がない
  info     目標値がない（参考の集計）
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from ..config import EXPORT_FLOWS, Commodity, Study
from ..transform import periods_of_season
from .common import Coverage, coverage_from_facts


def _target_periods(t, commodity: Optional[Commodity]) -> list[str]:
    if t.aggregate == "year":
        return [f"{t.key}-{m:02d}" for m in range(1, 13)]
    if commodity is None:
        raise ValueError("season_window targets need the commodity")
    return periods_of_season(t.key, commodity.season, commodity.balance_window)


def evaluate_targets(
    prepared: pd.DataFrame,
    study: Study,
    commodity: Optional[Commodity] = None,
    coverage: Optional[Coverage] = None,
) -> pd.DataFrame:
    cov = coverage if coverage else coverage_from_facts(prepared)
    rows = []
    for t in study.validation_targets:
        sub = prepared[prepared["reporter"] == t.reporter]
        sub = sub[sub["flow"] == "import"] if t.flow == "import" else sub[sub["flow"].isin(EXPORT_FLOWS)]
        if t.partner:
            sub = sub[sub["partner"] == t.partner]
        if t.aggregate == "year":
            sub = sub[sub["year"] == t.key]
        else:
            sub = sub[(sub["season"] == t.key) & sub["in_balance_window"].astype(bool)]
        periods = _target_periods(t, commodity) if (commodity or t.aggregate == "year") else []
        family = "import" if t.flow == "import" else "export"
        n_cov = sum((t.reporter, family, p) in cov for p in periods)
        actual = sub["qty_in_scope"].sum(min_count=1)
        if pd.isna(actual) and n_cov > 0:
            actual = 0.0
        missing_cells = int(sub["qty_in_scope"].isna().sum())
        complete = bool(periods) and n_cov == len(periods)
        if n_cov == 0 and pd.isna(actual):
            status = "no_data"
        elif t.expected is not None:
            ok = abs(actual - t.expected) <= t.tolerance * t.expected
            status = "pass" if ok and complete else ("fail" if complete else "partial")
        elif t.expected_min is not None:
            status = "pass" if actual >= t.expected_min else ("fail" if complete else "partial")
        else:
            status = "info"
        rows.append(
            {
                "id": t.id,
                "description": t.description,
                "actual": actual,
                "expected": t.expected,
                "expected_min": t.expected_min,
                "status": status,
                "months_covered": n_cov,
                "months_expected": len(periods),
                "missing_cells": missing_cells,
                "source": t.source,
                "note": t.note,
            }
        )
    return pd.DataFrame(rows)
