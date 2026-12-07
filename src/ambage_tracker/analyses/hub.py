"""中継拠点（例：香港）の通過整合。

拠点の輸入（原産国別）と、地場輸出・再輸出（仕向先別）を月ごとに並べる。
対象品目を産出しない拠点が「地場輸出」を計上している場合は、それ自体を検出の対象とする（flags.py）。
"""

from __future__ import annotations

from typing import Optional

import pandas as pd

from ..config import Study
from .common import Coverage, coverage_from_facts, fill_covered, month_range, side_totals

HUB_FLOWS = {"imports": "import", "domestic_exports": "domestic_export", "re_exports": "re_export"}


def hub_balance(prepared: pd.DataFrame, study: Study, coverage: Optional[Coverage] = None) -> pd.DataFrame:
    if not study.hub:
        return pd.DataFrame()
    months = month_range(study.period_from, study.period_to)
    cov = coverage if coverage else coverage_from_facts(prepared)
    h = prepared[prepared["reporter"] == study.hub]
    df = pd.DataFrame({"period": months})
    missing = pd.Series(0, index=range(len(months)))
    covered = {fam: [(study.hub, fam, p) in cov for p in months] for fam in ("import", "export")}
    for name, flow in HUB_FLOWS.items():
        totals = side_totals(h[h["flow"] == flow]).reindex(months)
        family = "import" if flow == "import" else "export"
        df[name] = fill_covered(totals["qty"].reset_index(drop=True), totals["n_rows"].reset_index(drop=True), covered[family]).values
        missing = missing + totals["n_qty_missing"].fillna(0).astype(int).reset_index(drop=True)
    df["cells_missing"] = missing.values
    both = pd.Series(covered["import"]) & pd.Series(covered["export"])
    net = df["imports"] - df["domestic_exports"].fillna(0) - df["re_exports"].fillna(0)
    df["imports_minus_exports"] = net.where(both.values)
    df.insert(0, "hub", study.hub)
    return df


def hub_by_partner(prepared: pd.DataFrame, study: Study) -> pd.DataFrame:
    """拠点の流れ別・相手国別・年別の合計（上位の原産国・仕向先を見るため）。"""
    if not study.hub:
        return pd.DataFrame()
    h = prepared[prepared["reporter"] == study.hub]
    if h.empty:
        return pd.DataFrame(columns=["hub", "flow", "partner", "year", "qty", "cells_missing"])
    g = h.groupby(["flow", "partner", "year"])
    out = pd.DataFrame(
        {
            "qty": g["qty_in_scope"].sum(min_count=1),
            "cells_missing": g["qty_in_scope"].apply(lambda s: int(s.isna().sum())),
        }
    ).reset_index()
    out.insert(0, "hub", study.hub)
    return out.sort_values(["flow", "year", "qty"], ascending=[True, True, False]).reset_index(drop=True)
