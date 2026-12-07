"""異常の検出ルール。

ルールは品目に依存しない。品目ごとの条件（産出しない国、輸出禁止の期間など）は設定ファイルから読む。

  R01 非産出国：対象品目を産出しない国・地域を原産とする輸入、またはその国・地域の地場輸出
  R02 ミラーの食い違い：輸出国と輸入国の数量の差が閾値を超える月
  R03 輸出禁止期間：輸出が禁止されている月に、その国の輸出、またはその国を原産とする輸入がある
  R04 単価の外れ値：同じ報告国・流れ・通貨の中で、単価が大きく外れている行
  R05 推計：単価による按分で対象数量を推計した行
  R06 数量非公表：数量が公表されていない行（集計は部分合計になる）
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import EXPORT_FLOWS, Commodity, Study

FLAG_COLUMNS = ["rule_id", "severity", "reporter", "flow", "partner", "period", "quantity", "detail"]


def _concat(frames) -> pd.DataFrame:
    frames = [f for f in frames if f is not None and not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=FLAG_COLUMNS)


def _rows(df: pd.DataFrame, rule: str, severity: str, detail) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=FLAG_COLUMNS)
    out = pd.DataFrame(
        {
            "rule_id": rule,
            "severity": severity,
            "reporter": df["reporter"].values,
            "flow": df["flow"].values,
            "partner": df["partner"].values,
            "period": df["period"].values,
            "quantity": df["qty_in_scope"].values,
        }
    )
    out["detail"] = [detail(r) for _, r in df.iterrows()] if callable(detail) else detail
    return out


def flag_non_producer(prepared: pd.DataFrame, commodity: Commodity) -> pd.DataFrame:
    npp = set(commodity.non_producer_partners)
    if not npp or prepared.empty:
        return pd.DataFrame(columns=FLAG_COLUMNS)
    qty = prepared["qty_in_scope"]
    imp = prepared[
        (prepared["flow"] == "import")
        & prepared["partner"].isin(npp)
        & (prepared["partner_basis"] == "origin")
        & (qty.fillna(0) > 0)
    ]
    dom = prepared[(prepared["flow"] == "domestic_export") & prepared["reporter"].isin(npp)]
    dom_pos = dom[dom["qty_in_scope"].fillna(0) > 0]
    dom_na = dom[dom["qty_in_scope"].isna()]
    return _concat(
        [
            _rows(imp, "R01", "alert", lambda r: f"{r['partner']}を原産とする輸入（{commodity.name_ja}を産出しない国・地域）"),
            _rows(dom_pos, "R01", "alert", lambda r: f"{r['reporter']}による地場輸出（{commodity.name_ja}を産出しない国・地域）"),
            _rows(dom_na, "R01", "info", lambda r: f"{r['reporter']}による地場輸出（数量非公表）"),
        ]
    )


def flag_export_bans(prepared: pd.DataFrame, commodity: Commodity) -> pd.DataFrame:
    if prepared.empty or not commodity.export_bans:
        return pd.DataFrame(columns=FLAG_COLUMNS)
    frames = []
    for ban in commodity.export_bans:
        month = prepared["period"].str[5:7].astype(int)
        in_period = (prepared["period"] >= ban.since) & (
            prepared["period"] <= ban.until if ban.until else True
        )
        hit_month = month.isin(ban.months) & in_period
        positive = prepared["qty_in_scope"].fillna(0) > 0
        exp = prepared[(prepared["reporter"] == ban.reporter) & prepared["flow"].isin(EXPORT_FLOWS) & hit_month & positive]
        imp = prepared[
            (prepared["flow"] == "import")
            & (prepared["partner"] == ban.reporter)
            & (prepared["partner_basis"] == "origin")
            & hit_month
            & positive
        ]
        frames += [
            _rows(exp, "R03", "alert", f"輸出禁止期間中の{ban.reporter}の輸出（{ban.note}）"),
            _rows(imp, "R03", "warn", f"輸出禁止期間中に{ban.reporter}を原産とする輸入（{ban.note}）"),
        ]
    return _concat(frames)


def flag_unit_value_outliers(prepared: pd.DataFrame, z_threshold: float = 3.5, min_rows: int = 8) -> pd.DataFrame:
    """対数単価の頑健なzスコア（中央値とMADによる）が閾値を超える行。"""
    base = prepared[(prepared["uv_class"] == "target") & (prepared["unit_value_local"] > 0)].copy()
    if base.empty:
        return pd.DataFrame(columns=FLAG_COLUMNS)
    base["log_uv"] = np.log(base["unit_value_local"])
    frames = []
    for _, grp in base.groupby(["reporter", "flow", "currency"]):
        if len(grp) < min_rows:
            continue
        med = grp["log_uv"].median()
        mad = (grp["log_uv"] - med).abs().median()
        if mad == 0 or pd.isna(mad):
            continue
        z = 0.6745 * (grp["log_uv"] - med) / mad
        out = grp[z.abs() > z_threshold].copy()
        out["_z"] = z[z.abs() > z_threshold]
        out["_med"] = float(np.exp(med))
        frames.append(
            _rows(out, "R04", "warn", lambda r: f"単価 {r['unit_value_local']:.0f} {r['currency']}/単位（中央値 {r['_med']:.0f}、z={r['_z']:.1f}）")
        )
    return _concat(frames)


def flags_from_mirror(mirror: pd.DataFrame) -> pd.DataFrame:
    hit = mirror[mirror["flag"]] if not mirror.empty else mirror
    if hit.empty:
        return pd.DataFrame(columns=FLAG_COLUMNS)
    return pd.DataFrame(
        {
            "rule_id": "R02",
            "severity": "warn",
            "reporter": hit["importer"].values,
            "flow": "import",
            "partner": hit["exporter"].values,
            "period": hit["period"].values,
            "quantity": hit["gap"].values,
            "detail": [
                f"輸入{i:.0f} vs 輸出{e:.0f}（差{g:+.0f}、相対差{r:+.0%}）{'・一部の数量が非公表' if inc else ''}"
                for i, e, g, r, inc in zip(hit["import_qty"], hit["export_qty"], hit["gap"], hit["rel_gap"], hit["incomplete"])
            ],
        }
    )


def flag_estimated_and_missing(prepared: pd.DataFrame) -> pd.DataFrame:
    est = prepared[prepared["qty_estimated"].astype(bool)]
    na = prepared[prepared["quantity_status"] == "not_available"]
    return _concat(
        [
            _rows(est, "R05", "info", "単価による按分で対象数量を推計"),
            _rows(na, "R06", "info", "数量非公表（集計は部分合計）"),
        ]
    )


def collect_flags(prepared: pd.DataFrame, commodity: Commodity, study: Study, mirror: pd.DataFrame) -> pd.DataFrame:
    parts = [
        flag_non_producer(prepared, commodity),
        flags_from_mirror(mirror),
        flag_export_bans(prepared, commodity),
        flag_unit_value_outliers(prepared, study.thresholds.uv_robust_z),
        flag_estimated_and_missing(prepared),
    ]
    out = _concat(parts)
    if out.empty:
        return out
    order = {"alert": 0, "warn": 1, "info": 2}
    out["_o"] = out["severity"].map(order)
    return out.sort_values(["_o", "rule_id", "period"]).drop(columns="_o").reset_index(drop=True)
