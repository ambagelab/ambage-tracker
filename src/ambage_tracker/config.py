"""設定ファイル（報告国・品目・調査）の読み込みと検証。

品目に固有の知識（品目コード、単位、漁期、単価の閾値など）はすべて設定ファイルに置き、
プログラムは品目に依存しない。品目を追加するときは config/commodities/ に YAML を1つ足す。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal, Optional, Union

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

FLOWS = ("import", "export", "domestic_export", "re_export")
EXPORT_FLOWS = ("export", "domestic_export", "re_export")
PARTNER_BASES = ("origin", "destination", "consignment")
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def normalize_code(code) -> str:
    """品目コードから区切り文字を除く（例：「0301.92-100」→「030192100」）。"""
    return re.sub(r"[^0-9A-Za-z]", "", str(code))


def check_period(value: str) -> str:
    if not PERIOD_RE.match(str(value)):
        raise ValueError(f"period must be YYYY-MM: {value!r}")
    return str(value)


class CodeMapping(BaseModel):
    """報告国・流れごとの品目コードの対応。"""

    scheme: str
    codes: list[str]
    unit: str = "KG"
    precision: Literal["exact", "broader"] = "exact"
    separation: Literal["none", "unit_value"] = "none"
    verified: bool = False
    source: str = ""
    note: str = ""
    valid_from: Optional[str] = None  # この対応が有効な最初の月（品目表の改正に対応する）
    valid_to: Optional[str] = None  # この対応が有効な最後の月

    @field_validator("valid_from", "valid_to")
    @classmethod
    def _valid_period(cls, v):
        return v if v is None else check_period(v)

    def covers(self, period: str) -> bool:
        return (self.valid_from is None or period >= self.valid_from) and (self.valid_to is None or period <= self.valid_to)

    @field_validator("codes")
    @classmethod
    def _normalize(cls, v):
        out = [normalize_code(c) for c in v]
        if not out or any(not c for c in out):
            raise ValueError("codes must be a non-empty list")
        return out

    @model_validator(mode="after")
    def _separation_required(self):
        if self.precision == "broader" and self.separation == "none":
            raise ValueError("precision 'broader' needs a separation method (unit_value)")
        return self


class Season(BaseModel):
    """漁期・会計年などの区切り。start_month=11, label=end_year なら 2025年11月〜2026年10月 = 2026。"""

    start_month: int = Field(1, ge=1, le=12)
    label: Literal["start_year", "end_year"] = "end_year"


class Window(BaseModel):
    """需給バランスの集計に使う月（例：池入数量の集計期間 11月〜翌5月）。"""

    months: list[int]
    note: str = ""

    @field_validator("months")
    @classmethod
    def _months(cls, v):
        if not v or any(m < 1 or m > 12 for m in v):
            raise ValueError("months must be within 1..12")
        return v


class ExportBan(BaseModel):
    reporter: str
    months: list[int]
    since: str
    until: Optional[str] = None
    note: str = ""

    @field_validator("since", "until")
    @classmethod
    def _periods(cls, v):
        return v if v is None else check_period(v)


class UnitValueBand(BaseModel):
    """単価（現地通貨/標準単位）による判別の閾値と、混在行の按分に使う参考単価。"""

    target_min: float
    other_max: float
    target_ref: float
    other_ref: float
    note: str = ""

    @model_validator(mode="after")
    def _order(self):
        if not (self.other_ref < self.other_max <= self.target_min < self.target_ref):
            raise ValueError("expect other_ref < other_max <= target_min < target_ref")
        return self


class Commodity(BaseModel):
    id: str
    name_ja: str
    name_en: str
    hs6: list[str]
    standard_unit: Literal["KG", "M3"] = "KG"
    season: Season = Season()
    balance_window: Optional[Window] = None
    codes: dict[str, dict[str, list[CodeMapping]]]
    unit_value_bands: dict[str, UnitValueBand] = {}
    non_producer_partners: list[str] = []
    export_bans: list[ExportBan] = []
    notes: list[str] = []

    @field_validator("codes", mode="before")
    @classmethod
    def _wrap(cls, v):
        """1つの流れに、期間の異なる複数の対応を書けるようにする（1つだけなら、そのまま書いてよい）。"""
        return {r: {f: (m if isinstance(m, list) else [m]) for f, m in (flows or {}).items()} for r, flows in (v or {}).items()}

    @field_validator("codes")
    @classmethod
    def _flows(cls, v):
        for reporter, flows in v.items():
            for flow in flows:
                if flow not in FLOWS:
                    raise ValueError(f"{reporter}: unknown flow {flow!r}")
        return v

    @model_validator(mode="after")
    def _bands_for_separation(self):
        needs = any(m.separation == "unit_value" for fl in self.codes.values() for ms in fl.values() for m in ms)
        if needs and not self.unit_value_bands:
            raise ValueError(f"{self.id}: unit_value separation requires unit_value_bands")
        return self

    def mappings_for(self, reporter: str, flow: str) -> list[CodeMapping]:
        """流れに固有の対応がなければ、輸出系の流れには 'export' の対応を使う。"""
        flows = self.codes.get(reporter, {})
        if flow in flows:
            return flows[flow]
        if flow in EXPORT_FLOWS and "export" in flows:
            return flows["export"]
        return []

    def mapping_for(self, reporter: str, flow: str) -> Optional[CodeMapping]:
        """最初の対応（期間で分かれていない場合は、その対応）。"""
        ms = self.mappings_for(reporter, flow)
        return ms[0] if ms else None


class Reporter(BaseModel):
    iso3: str
    name_ja: str
    source_id: str
    currency: str
    partner_basis: dict[str, str]
    value_basis: dict[str, str] = {}
    access: str
    licence: str
    attribution: str
    verified: list[str] = []
    unverified: list[str] = []


class MirrorPair(BaseModel):
    exporter: str
    importer: str
    import_partner_basis: Literal["origin", "consignment"] = "origin"
    # 輸出側で数える流れ。省略すれば輸出の全て（export、domestic_export、re_export）。
    # 輸入国が原産国で計上する場合、[domestic_export] とすれば、原産国の基準をそろえた比較になる
    export_flows: Optional[list[Literal["export", "domestic_export", "re_export"]]] = None
    label: str = ""
    note: str = ""


class Thresholds(BaseModel):
    mirror_rel: float = 0.25
    mirror_abs: float = 100.0
    min_volume: float = 50.0
    uv_robust_z: float = 3.5


class ValidationTarget(BaseModel):
    """集計の正しさを確かめるための既知の値（公表値など）。"""

    id: str
    description: str
    reporter: str
    flow: Literal["import", "export"]
    partner: Optional[str] = None
    aggregate: Literal["year", "season_window"]
    key: int
    expected: Optional[float] = None
    tolerance: float = 0.02
    expected_min: Optional[float] = None
    source: str = ""
    note: str = ""


class BalanceSpec(BaseModel):
    """需給バランスの設定。inputs はプロジェクトのルートからの相対パス（列は analyses/balance.py の INPUT_COLUMNS）。"""

    reporter: str
    inputs: str
    note: str = ""


class Study(BaseModel):
    id: str
    title_ja: str
    commodity: str
    period_from: str
    period_to: str
    reporters: list[str]
    hub: Optional[str] = None
    mirror_pairs: list[MirrorPair]
    thresholds: Thresholds = Thresholds()
    validation_targets: list[ValidationTarget] = []
    balance: Optional[BalanceSpec] = None

    @field_validator("period_from", "period_to")
    @classmethod
    def _period(cls, v):
        return check_period(v)

    @model_validator(mode="after")
    def _order(self):
        if self.period_from > self.period_to:
            raise ValueError("period_from must not be after period_to")
        return self


class Project(BaseModel):
    reporters: dict[str, Reporter]
    commodities: dict[str, Commodity]
    studies: dict[str, Study]

    @model_validator(mode="after")
    def _cross_refs(self):
        errors = []
        for c in self.commodities.values():
            for r in c.codes:
                if r not in self.reporters:
                    errors.append(f"commodity {c.id}: unknown reporter {r}")
            for b in c.export_bans:
                if b.reporter not in self.reporters:
                    errors.append(f"commodity {c.id}: unknown reporter in export_bans {b.reporter}")
        for s in self.studies.values():
            if s.commodity not in self.commodities:
                errors.append(f"study {s.id}: unknown commodity {s.commodity}")
            for r in s.reporters:
                if r not in self.reporters:
                    errors.append(f"study {s.id}: unknown reporter {r}")
            for p in s.mirror_pairs:
                for r in (p.exporter, p.importer):
                    if r not in s.reporters:
                        errors.append(f"study {s.id}: pair reporter {r} is not in study reporters")
            if s.balance and s.balance.reporter not in s.reporters:
                errors.append(f"study {s.id}: balance reporter {s.balance.reporter} is not in study reporters")
            if s.hub and s.hub not in s.reporters:
                errors.append(f"study {s.id}: hub {s.hub} is not in study reporters")
            for t in s.validation_targets:
                if t.reporter not in s.reporters:
                    errors.append(f"study {s.id}: validation target {t.id} uses unknown reporter {t.reporter}")
        if errors:
            raise ValueError("; ".join(errors))
        return self


def read_yaml(path: Union[str, Path]):
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_project(config_dir: Union[str, Path]) -> Project:
    config_dir = Path(config_dir)
    raw = read_yaml(config_dir / "reporters.yaml")
    reporters = {k: Reporter(iso3=k, **v) for k, v in raw["reporters"].items()}
    commodities: dict[str, Commodity] = {}
    for path in sorted((config_dir / "commodities").glob("*.yaml")):
        c = Commodity(**read_yaml(path))
        if c.id in commodities:
            raise ValueError(f"duplicate commodity id {c.id}")
        commodities[c.id] = c
    studies: dict[str, Study] = {}
    for path in sorted((config_dir / "studies").glob("*.yaml")):
        s = Study(**read_yaml(path))
        if s.id in studies:
            raise ValueError(f"duplicate study id {s.id}")
        studies[s.id] = s
    return Project(reporters=reporters, commodities=commodities, studies=studies)
