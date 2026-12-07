"""手作業で入手したファイル（CSV・Excel）の取り込み。

日本・中国・台湾・韓国・カナダの統計は、各国の検索画面からダウンロードしたファイルを取り込む。
列名・単位・国名の対応は統計ごとの取り込み定義（config/imports/*.yaml）に書き、プログラムは共通とする。

- layout: long … 1行が「月・相手国・品目」の1件
- layout: wide_months … 1行に12か月分の数量・金額の列がある（例：日本の統計品目別国別表）
- 国名の対応（partner_map）にない相手国は「UNMAPPED:<元の表記>」として残し、警告する（黙って捨てない）
- 横長の表で終了月を指定しない場合は、数値がある最後の月までを取得済みとみなす（公表前の月の0を取引なしと誤らないため）
- 表題や注記の行が混ざるファイル（例：カナダの CIMT ウェブアプリの report.csv）は、keep_rows_matching でデータの行だけを残す
  （除いた行の数は facts.attrs["rows_dropped"] に記録し、コマンドで表示する）
- 州などの細かい区分で行が分かれるファイルは、aggregate: true で相手国ごとに合計する（重複の除去で行を失わないため）
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal, Optional

import numpy as np
import pandas as pd
from pydantic import BaseModel, model_validator

from ..config import FLOWS, PARTNER_BASES, check_period, normalize_code, read_yaml
from ..countries import iso2_to_iso3
from ..evidence import store_raw
from ..transform import flow_family

MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LONG_COLUMNS = ("period", "partner", "national_code", "quantity", "value")
WIDE_COLUMNS = ("partner", "national_code")


class WideMonths(BaseModel):
    year_column: str
    quantity_pattern: str  # 例："Quantity1-{mon}"
    value_pattern: str  # 例："Value-{mon}"
    month_tokens: list[str] = MONTHS_EN


class FileMapping(BaseModel):
    source_id: str
    reporter: str
    code_scheme: str
    currency: str
    value_scale: float = 1.0
    partner_basis: dict[str, str]
    flow: Optional[str] = None
    flow_column: Optional[str] = None
    flow_map: dict[str, str] = {}
    quantity_unit: Optional[str] = None
    quantity_unit_column: Optional[str] = None
    layout: Literal["long", "wide_months"] = "long"
    columns: dict[str, str]
    wide: Optional[WideMonths] = None
    period_format: str = "%Y-%m"
    partner_code_type: Literal["map", "iso3", "iso2"] = "map"
    partner_map: dict[str, str] = {}
    code_filter: list[str] = []
    na_tokens: list[str] = ["x", "X", "…", "***"]
    nil_tokens: list[str] = []
    encoding: str = "utf-8"
    sheet: Optional[str] = None
    skiprows: int = 0
    code_regex: Optional[str] = None  # 品目の列から品目コードを取り出す正規表現（グループ1）
    keep_rows_matching: dict[str, str] = {}  # 列名 → 正規表現。合わない行（表題・注記など）は除く
    aggregate: bool = False  # 対応づけた後、同じキーの行を合計する（例：米国の州ごとの行）
    licence: str = ""
    verified: bool = False
    note: str = ""

    @model_validator(mode="after")
    def _check(self):
        if (self.flow is None) == (self.flow_column is None):
            raise ValueError("set exactly one of flow / flow_column")
        if self.flow is not None and self.flow not in FLOWS:
            raise ValueError(f"unknown flow {self.flow!r}")
        bad = [v for v in self.flow_map.values() if v not in FLOWS]
        if bad:
            raise ValueError(f"unknown flows in flow_map: {bad}")
        if (self.quantity_unit is None) == (self.quantity_unit_column is None):
            raise ValueError("set exactly one of quantity_unit / quantity_unit_column")
        for f, b in self.partner_basis.items():
            if f not in FLOWS or b not in PARTNER_BASES:
                raise ValueError(f"bad partner_basis entry {f}: {b}")
        need = LONG_COLUMNS if self.layout == "long" else WIDE_COLUMNS
        miss = [c for c in need if c not in self.columns]
        if miss:
            raise ValueError(f"columns lack {miss}")
        if self.layout == "wide_months" and self.wide is None:
            raise ValueError("layout 'wide_months' needs the 'wide' section")
        self.code_filter = [normalize_code(c) for c in self.code_filter]
        return self


def load_mapping(path) -> FileMapping:
    return FileMapping(**read_yaml(path))


def read_table(path: Path, m: FileMapping) -> pd.DataFrame:
    if Path(path).suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(path, sheet_name=m.sheet or 0, skiprows=m.skiprows, dtype=str)
    else:
        df = pd.read_csv(path, encoding=m.encoding, skiprows=m.skiprows, dtype=str)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _clean(series: pd.Series) -> pd.Series:
    return series.astype(object).map(lambda v: "" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v).strip())


def _numbers(raw: pd.Series, m: FileMapping):
    """数値に変換する。非公表の記号は欠損（not_available）、取引なしの記号は0とする。"""
    s = _clean(raw).str.replace(",", "", regex=False)
    na = s.isin(m.na_tokens)
    nil = s.isin(m.nil_tokens)
    num = pd.to_numeric(s.where(~(na | nil)), errors="coerce")
    num[nil] = 0.0
    return num.astype("float64"), na


def filter_rows(df: pd.DataFrame, m: FileMapping) -> tuple[pd.DataFrame, int]:
    """keep_rows_matching に合う行だけを残す。戻り値は（残した表, 除いた行の数）。"""
    if not m.keep_rows_matching:
        return df, 0
    keep = pd.Series(True, index=df.index)
    for col, pattern in m.keep_rows_matching.items():
        if col not in df.columns:
            raise ValueError(f"列が見つかりません：{col}（keep_rows_matching）。ファイルの列：{list(df.columns)}")
        keep &= _clean(df[col]).str.match(pattern).fillna(False).astype(bool)
    return df[keep].reset_index(drop=True), int((~keep).sum())


def _codes(df: pd.DataFrame, m: FileMapping) -> pd.Series:
    raw = _clean(df[m.columns["national_code"]])
    if m.code_regex:
        extracted = raw.str.extract(m.code_regex, expand=False)
        bad = sorted(set(raw[extracted.isna()]))
        if bad:
            raise ValueError(f"品目コードを取り出せない行があります（code_regex）：{bad[:5]}")
        raw = extracted
    return raw.map(normalize_code)


def _base_frame(df: pd.DataFrame, m: FileMapping) -> pd.DataFrame:
    base = pd.DataFrame(index=df.index)
    base["partner_raw"] = _clean(df[m.columns["partner"]])
    base["national_code"] = _codes(df, m)
    base["flow_raw"] = _clean(df[m.flow_column]) if m.flow_column else m.flow
    base["unit_raw"] = _clean(df[m.quantity_unit_column]) if m.quantity_unit_column else m.quantity_unit
    return base


def _check_columns(df: pd.DataFrame, m: FileMapping) -> None:
    needed = [m.columns[k] for k in (LONG_COLUMNS if m.layout == "long" else WIDE_COLUMNS)]
    needed += [c for c in (m.flow_column, m.quantity_unit_column) if c]
    if m.layout == "wide_months":
        needed.append(m.wide.year_column)
    missing = [c for c in needed if c not in df.columns]
    if missing:
        raise ValueError(f"列が見つかりません：{missing}。ファイルの列：{list(df.columns)}")


def to_long(df: pd.DataFrame, m: FileMapping) -> pd.DataFrame:
    """縦長・横長のどちらの表も、1行＝1か月の形にそろえる。"""
    _check_columns(df, m)
    base = _base_frame(df, m)
    if m.layout == "long":
        out = base.copy()
        out["period"] = pd.to_datetime(_clean(df[m.columns["period"]]), format=m.period_format).dt.strftime("%Y-%m")
        out["quantity_raw"] = df[m.columns["quantity"]]
        out["value_raw"] = df[m.columns["value"]]
        return out.reset_index(drop=True)
    w = m.wide
    years = _clean(df[w.year_column]).str[:4]
    frames = []
    for i, token in enumerate(w.month_tokens, start=1):
        qc, vc = w.quantity_pattern.format(mon=token), w.value_pattern.format(mon=token)
        if qc not in df.columns and vc not in df.columns:
            continue
        part = base.copy()
        part["period"] = years + f"-{i:02d}"
        part["quantity_raw"] = df[qc] if qc in df.columns else None
        part["value_raw"] = df[vc] if vc in df.columns else None
        frames.append(part)
    if not frames:
        raise ValueError("no month columns matched the patterns in 'wide'")
    return pd.concat(frames, ignore_index=True)


def _partner(raw: str, m: FileMapping) -> str:
    if raw in m.partner_map:
        return m.partner_map[raw]
    if m.partner_code_type == "iso3" and re.fullmatch(r"[A-Z]{3}", raw):
        return raw
    if m.partner_code_type == "iso2" and re.fullmatch(r"[A-Za-z]{2}", raw):
        return iso2_to_iso3(raw)
    return f"UNMAPPED:{raw}"


AGG_KEY = ["source_id", "reporter", "partner", "partner_basis", "flow", "period", "code_scheme", "national_code",
           "quantity_unit", "currency", "value_scale"]


def _sum_all_or_nan(s: pd.Series) -> float:
    """1件でも欠ける場合は欠損とする（部分合計を報告値として扱わない）。"""
    return float(s.sum()) if s.notna().all() else np.nan


def _status(s: pd.Series) -> str:
    if (s == "reported").all():
        return "reported"
    return "not_available" if (s == "not_available").any() else "missing"


def aggregate_facts(facts: pd.DataFrame) -> pd.DataFrame:
    """同じキーの行（例：米国の州ごとの行）を合計する。元の表記は note にまとめて残す。"""
    if facts.empty:
        return facts
    out = facts.groupby(AGG_KEY, dropna=False, sort=True).agg(
        quantity=("quantity", _sum_all_or_nan),
        value=("value", _sum_all_or_nan),
        quantity_status=("quantity_status", _status),
        note=("note", lambda s: "; ".join(sorted(set(map(str, s))))),
    ).reset_index()
    return out[list(facts.columns)]


def to_facts(df: pd.DataFrame, m: FileMapping) -> tuple[pd.DataFrame, list]:
    df, dropped = filter_rows(df, m)
    long = to_long(df, m)
    if m.code_filter:
        long = long[long["national_code"].map(lambda c: c.startswith(tuple(m.code_filter)))]
    flows = long["flow_raw"].map(lambda v: m.flow_map.get(v, v))
    bad = sorted(set(flows[~flows.isin(FLOWS)].astype(str)))
    if bad:
        raise ValueError(f"unmapped flow values (add them to flow_map): {bad}")
    qty, qty_na = _numbers(long["quantity_raw"], m)
    val, _ = _numbers(long["value_raw"], m)
    partners = long["partner_raw"].map(lambda r: _partner(r, m))
    unmapped = sorted(set(long.loc[partners.str.startswith("UNMAPPED:"), "partner_raw"]))
    facts = pd.DataFrame(
        {
            "source_id": m.source_id,
            "reporter": m.reporter,
            "partner": partners.values,
            "partner_basis": flows.map(lambda f: m.partner_basis.get(f, m.partner_basis.get("export" if f != "import" else "import"))).values,
            "flow": flows.values,
            "period": long["period"].values,
            "code_scheme": m.code_scheme,
            "national_code": long["national_code"].values,
            "quantity": qty.values,
            "quantity_unit": long["unit_raw"].values,
            "value": val.values,
            "currency": m.currency,
            "value_scale": m.value_scale,
            "quantity_status": np.where(qty_na.values, "not_available", np.where(np.isnan(qty.values), "missing", "reported")),
            "note": long["partner_raw"].values,
        }
    )
    if m.aggregate:
        facts = aggregate_facts(facts)
    facts = facts.reset_index(drop=True)
    facts.attrs["rows_dropped"] = dropped
    return facts, unmapped


def _last_month_with_numbers(facts: pd.DataFrame) -> Optional[str]:
    has = facts[(facts["quantity"].fillna(0) != 0) | (facts["value"].fillna(0) != 0)]
    return None if has.empty else str(has["period"].max())


def import_file(
    path: Path,
    mapping: FileMapping,
    data_dir: Path,
    period_from: Optional[str] = None,
    period_to: Optional[str] = None,
):
    """ファイルを証拠ログに保存し、正規化した行・カバレッジ・未対応の国名を返す。"""
    path = Path(path)
    content = path.read_bytes()
    rec = store_raw(
        content,
        data_dir=data_dir,
        source_id=mapping.source_id,
        filename=path.name,
        url=f"file://{path.name}",
        params={"mapping_source": mapping.source_id, "layout": mapping.layout},
        licence=mapping.licence,
        note="手作業で取得したファイル",
    )
    facts, unmapped = to_facts(read_table(path, mapping), mapping)
    dropped = facts.attrs.get("rows_dropped", 0)
    if period_from:
        facts = facts[facts["period"] >= check_period(period_from)]
    if period_to is None and mapping.layout == "wide_months":
        period_to = _last_month_with_numbers(facts)
    if period_to:
        facts = facts[facts["period"] <= check_period(period_to)]
    facts = facts.reset_index(drop=True)
    facts["retrieved_at"], facts["raw_sha256"], facts["source_url"] = rec["retrieved_at"], rec["sha256"], rec["url"]

    coverage = []
    if not facts.empty:
        start = period_from or facts["period"].min()
        end = period_to or facts["period"].max()
        codes = mapping.code_filter or sorted(set(facts["national_code"]))
        for family in sorted(set(facts["flow"].map(flow_family))):
            for p in pd.period_range(start, end, freq="M"):
                for code in codes:
                    coverage.append(
                        {"source_id": mapping.source_id, "reporter": mapping.reporter, "flow_family": family, "period": str(p), "code": code}
                    )
    facts.attrs["rows_dropped"] = dropped
    return facts, pd.DataFrame(coverage, columns=["source_id", "reporter", "flow_family", "period", "code"]), unmapped
