"""二国間のミラー比較。

輸出国の「相手国向け輸出」と、輸入国の「相手国からの輸入（原産国別）」を月ごとに突き合わせる。
比較は数量（標準単位）で行う。通貨や価額基準（CIF/FOB）の違いを避けるためである。
"""

from __future__ import annotations

from typing import Optional

import numpy as np
import pandas as pd

from ..config import EXPORT_FLOWS, Commodity, Study
from ..transform import season_of
from .common import Coverage, coverage_from_facts, fill_covered, month_range, side_totals


def totals_only_months(prepared: pd.DataFrame, exporter: str, export_flows) -> set:
    """輸出の内訳（国内産・再輸出）だけを数える比較で、輸出側の記録が合計（export）しかない月。

    例：カナダの CIMT ウェブアプリ（2022年まで）は輸出の合計しか得られない。その月を「国内産の輸出0」と
    誤らないよう、取得範囲から外す（欠損とする）。取引が1件もない月は、内訳も0であるため外さない。
    """
    if not export_flows or "export" in export_flows:
        return set()
    rows = prepared[(prepared["reporter"] == exporter) & prepared["flow"].isin(EXPORT_FLOWS)]
    present = rows.groupby("period")["flow"].agg(lambda s: set(s))
    want = set(export_flows)
    return {p for p, fl in present.items() if "export" in fl and not (fl & want)}


def build_mirror(prepared: pd.DataFrame, study: Study, coverage: Optional[Coverage] = None) -> pd.DataFrame:
    months = month_range(study.period_from, study.period_to)
    cov = coverage if coverage else coverage_from_facts(prepared)
    t = study.thresholds
    frames = []
    for pair in study.mirror_pairs:
        x_rows = prepared[
            (prepared["reporter"] == pair.exporter)
            & prepared["flow"].isin(pair.export_flows or EXPORT_FLOWS)
            & (prepared["partner"] == pair.importer)
        ]
        m_rows = prepared[
            (prepared["reporter"] == pair.importer)
            & (prepared["flow"] == "import")
            & (prepared["partner"] == pair.exporter)
            & (prepared["partner_basis"] == pair.import_partner_basis)
        ]
        x = side_totals(x_rows).reindex(months)
        m = side_totals(m_rows).reindex(months)
        df = pd.DataFrame({"period": months})
        df["exporter"], df["importer"], df["label"] = pair.exporter, pair.importer, pair.label
        totals_only = totals_only_months(prepared, pair.exporter, pair.export_flows)
        df["export_covered"] = [(pair.exporter, "export", p) in cov and p not in totals_only for p in months]
        df["import_covered"] = [(pair.importer, "import", p) in cov for p in months]
        df["export_qty"] = fill_covered(x["qty"].reset_index(drop=True), x["n_rows"].reset_index(drop=True), df["export_covered"])
        df["import_qty"] = fill_covered(m["qty"].reset_index(drop=True), m["n_rows"].reset_index(drop=True), df["import_covered"])
        df["export_cells_missing"] = x["n_qty_missing"].fillna(0).astype(int).values
        df["import_cells_missing"] = m["n_qty_missing"].fillna(0).astype(int).values
        df["estimated_cells"] = (x["n_estimated"].fillna(0) + m["n_estimated"].fillna(0)).astype(int).values
        df["gap"] = df["import_qty"] - df["export_qty"]
        avg = (df["import_qty"] + df["export_qty"]) / 2
        df["rel_gap"] = np.where(avg > 0, df["gap"] / avg.where(avg > 0), np.nan)
        df["incomplete"] = (df["export_cells_missing"] > 0) | (df["import_cells_missing"] > 0)
        big = np.fmax(df["import_qty"], df["export_qty"]) >= t.min_volume
        df["flag"] = (
            df["export_covered"]
            & df["import_covered"]
            & big
            & (df["gap"].abs() >= t.mirror_abs)
            & (df["rel_gap"].abs() >= t.mirror_rel)
        ).fillna(False).astype(bool)
        df["note"] = pair.note
        frames.append(df)
    cols = [
        "exporter", "importer", "label", "period", "export_qty", "import_qty", "gap", "rel_gap", "flag",
        "incomplete", "export_cells_missing", "import_cells_missing", "estimated_cells",
        "export_covered", "import_covered", "note",
    ]
    return pd.concat(frames, ignore_index=True)[cols] if frames else pd.DataFrame(columns=cols)


def aggregate_mirror(mirror: pd.DataFrame, commodity: Commodity) -> pd.DataFrame:
    """漁期・年度ごとに集計する。未取得の月の数も示す（部分合計であることが分かるように）。"""
    if mirror.empty:
        return mirror
    m = mirror.copy()
    m["season"] = [season_of(p, commodity.season) for p in m["period"]]
    g = m.groupby(["exporter", "importer", "label", "season"])
    out = g.agg(
        export_qty=("export_qty", lambda s: s.sum(min_count=1)),
        import_qty=("import_qty", lambda s: s.sum(min_count=1)),
        months_flagged=("flag", "sum"),
        months_incomplete=("incomplete", "sum"),
        months_export_uncovered=("export_covered", lambda s: int((~s).sum())),
        months_import_uncovered=("import_covered", lambda s: int((~s).sum())),
    ).reset_index()
    out["gap"] = out["import_qty"] - out["export_qty"]
    avg = (out["import_qty"] + out["export_qty"]) / 2
    out["rel_gap"] = np.where(avg > 0, out["gap"] / avg.where(avg > 0), np.nan)
    return out
