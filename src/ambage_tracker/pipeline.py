"""取得・取り込み（staging）→ 統合（warehouse）→ 分析（outputs）の流れ。

data/
  raw/        原データと manifest.jsonl（証拠ログ。改変しない）
  staging/    取得・取り込みごとの正規化済みの行（<名前>.parquet）と取得範囲（<名前>_coverage.parquet）
  warehouse/  統合し、重複を除いた facts.parquet と coverage.parquet
  supplementary/  統合に入れない補足のデータ（年の合計、積出国別の輸入など。parquet と CSV）
outputs/<調査ID>/  分析結果の CSV と Excel
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import pandas as pd

from .analyses.balance import supply_balance
from .analyses.common import Coverage, coverage_from_facts
from .analyses.flags import collect_flags
from .analyses.hub import hub_balance, hub_by_partner
from .analyses.mirror import aggregate_mirror, build_mirror
from .analyses.validation import evaluate_targets
from .config import FLOWS, Commodity, Project
from .schema import deduplicate, empty_facts, validate_facts
from .transform import prepare

COVERAGE_COLUMNS = ["source_id", "reporter", "flow_family", "period", "code"]


def write_staging(facts: pd.DataFrame, coverage: pd.DataFrame, data_dir: Path, name: str) -> Path:
    staging = Path(data_dir) / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    facts = validate_facts(facts) if not facts.empty else empty_facts()
    path = staging / f"{name}.parquet"
    facts.to_parquet(path, index=False)
    cov = coverage if coverage is not None and not coverage.empty else pd.DataFrame(columns=COVERAGE_COLUMNS)
    cov.astype(str).to_parquet(staging / f"{name}_coverage.parquet", index=False)
    return path


def write_supplementary(facts: pd.DataFrame, coverage: pd.DataFrame, data_dir: Path, name: str, period_re=None) -> Path:
    """統合（warehouse）に入れない補足のデータを data/supplementary/ に保存する（parquet と CSV）。

    年の合計（period が YYYY）や、積出国別の輸入（原産国別の輸入と二重に数えないため）に使う。
    列は facts.parquet と同じ列に、追加の列（statistic、through_month など）を加えたものとする。
    """
    folder = Path(data_dir) / "supplementary"
    folder.mkdir(parents=True, exist_ok=True)
    if facts is None or facts.empty:
        out = empty_facts()
    else:
        f = facts.reset_index(drop=True)
        out = validate_facts(f, period_re=period_re)
        for c in f.columns:
            if c not in out.columns:
                out[c] = f[c].values
    path = folder / f"{name}.parquet"
    out.to_parquet(path, index=False)
    out.to_csv(folder / f"{name}.csv", index=False)
    cov = coverage if coverage is not None and not coverage.empty else pd.DataFrame(columns=COVERAGE_COLUMNS)
    cov.astype(str).to_parquet(folder / f"{name}_coverage.parquet", index=False)
    return path


def build_warehouse(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    staging = Path(data_dir) / "staging"
    fact_files = sorted(p for p in staging.glob("*.parquet") if not p.name.endswith("_coverage.parquet"))
    if not fact_files:
        raise FileNotFoundError(f"no staging files in {staging}")
    facts = pd.concat([pd.read_parquet(p) for p in fact_files], ignore_index=True)
    facts = deduplicate(validate_facts(facts))
    cov_files = sorted(staging.glob("*_coverage.parquet"))
    cov = pd.concat([pd.read_parquet(p) for p in cov_files], ignore_index=True) if cov_files else pd.DataFrame(columns=COVERAGE_COLUMNS)
    cov = cov.drop_duplicates().reset_index(drop=True)
    wh = Path(data_dir) / "warehouse"
    wh.mkdir(parents=True, exist_ok=True)
    facts.to_parquet(wh / "facts.parquet", index=False)
    cov.to_parquet(wh / "coverage.parquet", index=False)
    return facts, cov


def load_warehouse(data_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    wh = Path(data_dir) / "warehouse"
    if not (wh / "facts.parquet").exists():
        raise FileNotFoundError(f"{wh / 'facts.parquet'} がありません。先に ambage build を実行してください")
    facts = validate_facts(pd.read_parquet(wh / "facts.parquet"))
    cov = pd.read_parquet(wh / "coverage.parquet") if (wh / "coverage.parquet").exists() else pd.DataFrame(columns=COVERAGE_COLUMNS)
    return facts, cov


def coverage_for_commodity(cov: pd.DataFrame, commodity: Commodity) -> Coverage:
    """取得範囲のうち、品目のコードに当たるもの（前方一致、または '*'）だけを使う。"""
    out = set()
    if cov is None or cov.empty:
        return out
    for rep, fam, period, code in zip(cov["reporter"], cov["flow_family"], cov["period"], cov["code"]):
        flows = ("import",) if fam == "import" else tuple(f for f in FLOWS if f != "import")
        codes = {c for f in flows for m in commodity.mappings_for(rep, f) for c in m.codes}
        if code == "*" or any(code.startswith(c) or c.startswith(code) for c in codes):
            out.add((rep, fam, period))
    return out


OUTPUT_NOTES = """# 出力の説明

この出力は分析の作業結果であり、暫定である。公表に使う数値は、原データ（data/raw）と照合してから用いる。

- mirror_monthly.csv：輸出国と輸入国の数量の月ごとの突き合わせ（gap＝輸入−輸出、flag＝閾値を超えた月）
- mirror_by_season.csv：漁期（年度）ごとの合計。未取得の月の数を併記する
- hub_monthly.csv：中継拠点の輸入・地場輸出・再輸出の月ごとの数量
- hub_by_partner.csv：中継拠点の流れ別・相手国別・年別の数量
- supply_balance.csv：公表された投入量（池入数量など）と、採捕報告・輸入・輸出から説明できる量の差（complete=False の漁期は部分合計）
- flags.csv：検出ルール（R01〜R06）に当たった行（alert → warn → info の順）
- validation.csv：既知の公表値を集計で再現できるかの検算（pass・fail・partial〔取得が一部の月のみ〕・no_data）
- rows_used.csv：分析に使った行（品目の割り当て・単価による判別の結果を含む）

数量の欠損（未取得・非公表）は0として扱っていない。部分合計の箇所は cells_missing などの列で示す。
"""


def run_study(project: Project, study_id: str, data_dir: Path, out_dir: Path, root: Path) -> dict:
    study = project.studies[study_id]
    commodity = project.commodities[study.commodity]
    facts, cov_table = load_warehouse(data_dir)
    facts = facts[
        facts["reporter"].isin(study.reporters)
        & (facts["period"] >= study.period_from)
        & (facts["period"] <= study.period_to)
    ]
    prepared = prepare(facts, commodity)
    coverage = coverage_for_commodity(cov_table, commodity) or coverage_from_facts(prepared)

    mirror = build_mirror(prepared, study, coverage)
    results = {
        "mirror_monthly": mirror,
        "mirror_by_season": aggregate_mirror(mirror, commodity),
        "hub_monthly": hub_balance(prepared, study, coverage),
        "hub_by_partner": hub_by_partner(prepared, study),
    }
    if study.balance:
        inputs = pd.read_csv(Path(root) / study.balance.inputs)
        results["supply_balance"] = supply_balance(prepared, commodity, study.balance.reporter, inputs, coverage)
    results["flags"] = collect_flags(prepared, commodity, study, mirror)
    results["validation"] = evaluate_targets(prepared, study, commodity, coverage)
    results["rows_used"] = prepared

    target = Path(out_dir) / study.id
    target.mkdir(parents=True, exist_ok=True)
    for name, df in results.items():
        df.to_csv(target / f"{name}.csv", index=False, encoding="utf-8-sig")
    with pd.ExcelWriter(target / f"{study.id}_results.xlsx", engine="openpyxl") as xw:
        for name, df in results.items():
            df.to_excel(xw, sheet_name=name[:31], index=False)
    (target / "README.md").write_text(OUTPUT_NOTES, encoding="utf-8")
    return results
