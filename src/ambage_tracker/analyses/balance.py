"""需給バランス：外部の公表値（例：池入数量・採捕報告）と貿易統計から、出所を説明できない量を求める。

  説明できる量 = 採捕報告 + 輸入（統計） − 輸出（統計）
  残差 = 公表された投入量（池入数量など） − 説明できる量

輸入・輸出は、品目の balance_window（例：11月〜翌5月）に含まれる月だけを漁期ごとに合計する。
取得済みの月が1か月もない漁期は、0ではなく欠損とする。
集計期間の一部の月しか取得していない漁期は complete=False とし、部分合計であることを示す。
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from ..config import EXPORT_FLOWS, Commodity
from ..transform import periods_of_season
from .common import Coverage, coverage_from_facts

INPUT_COLUMNS = ["season", "pond_input", "reported_catch", "official_imports", "official_exports", "source"]


def _season_sum(rows: pd.DataFrame, season: int, n_covered: int) -> float:
    if n_covered == 0:
        return np.nan
    sub = rows[rows["season"] == season]
    if sub.empty:
        return 0.0
    return float(sub["qty_in_scope"].sum(min_count=1)) if sub["qty_in_scope"].notna().any() else np.nan


def supply_balance(
    prepared: pd.DataFrame,
    commodity: Commodity,
    reporter: str,
    inputs: pd.DataFrame,
    coverage: Optional[Coverage] = None,
) -> pd.DataFrame:
    missing = [c for c in INPUT_COLUMNS if c not in inputs.columns]
    if missing:
        raise ValueError(f"balance inputs lack columns: {missing}")
    cov = coverage if coverage else coverage_from_facts(prepared)
    w = prepared[(prepared["reporter"] == reporter) & prepared["in_balance_window"].astype(bool)]
    imp_rows, exp_rows = w[w["flow"] == "import"], w[w["flow"].isin(EXPORT_FLOWS)]

    out = inputs[INPUT_COLUMNS].copy()
    out["season"] = out["season"].astype(int)
    extra = []
    for s in out["season"]:
        periods = periods_of_season(s, commodity.season, commodity.balance_window)
        n_imp = sum((reporter, "import", p) in cov for p in periods)
        n_exp = sum((reporter, "export", p) in cov for p in periods)
        extra.append(
            {
                "imports_stat": _season_sum(imp_rows, s, n_imp),
                "exports_stat": _season_sum(exp_rows, s, n_exp),
                "months_in_window": len(periods),
                "import_months_covered": n_imp,
                "export_months_covered": n_exp,
            }
        )
    out = pd.concat([out.reset_index(drop=True), pd.DataFrame(extra)], axis=1)
    out["complete"] = (out["import_months_covered"] == out["months_in_window"]) & (
        out["export_months_covered"] == out["months_in_window"]
    )
    out["explained"] = out["reported_catch"] + out["imports_stat"] - out["exports_stat"]
    out["residual"] = out["pond_input"] - out["explained"]
    out["residual_share"] = out["residual"] / out["pond_input"]
    out["imports_minus_official"] = out["imports_stat"] - out["official_imports"]
    out["exports_minus_official"] = out["exports_stat"] - out["official_exports"]
    return out
