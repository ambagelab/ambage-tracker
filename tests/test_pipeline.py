import pandas as pd
import pytest

from ambage_tracker.pipeline import build_warehouse, coverage_for_commodity, run_study, write_staging
from ambage_tracker.schema import deduplicate, validate_facts


def test_end_to_end(tmp_path, project, root, make_facts):
    data, out = tmp_path / "data", tmp_path / "out"
    months = [f"2022-{m:02d}" for m in range(1, 13)]
    facts = make_facts(*[dict(period=p, quantity=43416 / 12) for p in months])
    cov = pd.DataFrame([{"source_id": "test", "reporter": "HKG", "flow_family": "import", "period": p, "code": "03019210"} for p in months])
    write_staging(facts, cov, data, "hk_test")
    build_warehouse(data)
    res = run_study(project, "eel_2026", data, out, root)
    v = res["validation"].set_index("id")
    assert v.loc["V3", "status"] == "pass"
    assert v.loc["V4", "status"] == "no_data"
    for name in ("mirror_monthly", "mirror_by_season", "hub_monthly", "flags", "validation", "supply_balance"):
        assert (out / "eel_2026" / f"{name}.csv").exists()
    assert (out / "eel_2026" / "eel_2026_results.xlsx").exists()


def test_coverage_matches_commodity_codes(project):
    c = project.commodities["anguilla_glass_eel"]
    cov = pd.DataFrame([
        {"source_id": "a", "reporter": "HKG", "flow_family": "import", "period": "2024-01", "code": "03019210"},
        {"source_id": "a", "reporter": "HKG", "flow_family": "import", "period": "2024-02", "code": "03019290"},
        {"source_id": "b", "reporter": "JPN", "flow_family": "import", "period": "2024-01", "code": "030192"},
        {"source_id": "c", "reporter": "KOR", "flow_family": "export", "period": "2024-01", "code": "*"},
    ])
    assert coverage_for_commodity(cov, c) == {("HKG", "import", "2024-01"), ("JPN", "import", "2024-01"), ("KOR", "export", "2024-01")}


def test_deduplicate_keeps_latest(make_facts):
    f = make_facts(dict(quantity=1.0, retrieved_at="2026-01-01T00:00:00Z"), dict(quantity=2.0, retrieved_at="2026-02-01T00:00:00Z"))
    d = deduplicate(f)
    assert len(d) == 1 and d["quantity"].iloc[0] == 2.0


def test_total_and_split_exports_are_not_mixed(make_facts):
    with pytest.raises(ValueError):
        validate_facts(pd.concat([
            make_facts(dict(flow="export", partner="JPN", partner_basis="destination")),
            make_facts(dict(flow="re_export", partner="JPN", partner_basis="destination")),
        ]))


def test_supplementary_files_stay_out_of_warehouse(tmp_path, make_facts):
    """年の合計や積出国別の輸入は data/supplementary/ に保存され、統合（build）では読まれないこと。"""
    from ambage_tracker.pipeline import write_supplementary
    from ambage_tracker.schema import YEAR_RE

    data = tmp_path / "data"
    write_staging(make_facts(dict(quantity=100.0)), None, data, "hk_test")
    routes = make_facts(dict(partner="CAN", partner_basis="consignment", origin="USA", quantity=40.0))
    write_supplementary(routes, None, data, "hk_routes_test")
    annual = pd.DataFrame([{**make_facts(dict()).iloc[0].to_dict(), "period": "2024", "statistic": "annual", "through_month": "2024-12"}])
    p = write_supplementary(annual, None, data, "hk_annual_test", period_re=YEAR_RE)
    assert (data / "supplementary" / "hk_annual_test.csv").exists()
    saved = pd.read_parquet(p)
    assert list(saved["period"]) == ["2024"] and list(saved["statistic"]) == ["annual"]
    facts, _ = build_warehouse(data)
    assert len(facts) == 1 and set(facts["partner_basis"]) == {"origin"}
