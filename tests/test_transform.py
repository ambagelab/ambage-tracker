import math

import pytest

from ambage_tracker.config import Season, UnitValueBand
from ambage_tracker.transform import add_standard_quantity, assign_commodity, classify_unit_value, prepare, season_of

BAND = UnitValueBand(target_min=300000, other_max=15000, target_ref=1000000, other_ref=3000)


def test_season_labelled_by_end_year():
    s = Season(start_month=11, label="end_year")
    assert season_of("2025-11", s) == 2026
    assert season_of("2026-10", s) == 2026
    assert season_of("2026-11", s) == 2027


def test_season_start_year_and_calendar_year():
    assert season_of("2025-11", Season(start_month=11, label="start_year")) == 2025
    assert season_of("2025-03", Season(start_month=1)) == 2025


def test_assign_by_reporter_flow_scheme_and_prefix(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    f = make_facts(
        dict(reporter="JPN", code_scheme="JP-9", national_code="030192100", currency="JPY"),
        dict(reporter="JPN", code_scheme="JP-9", national_code="030192200", currency="JPY"),
        dict(reporter="JPN", code_scheme="HS-6", national_code="030192", currency="JPY"),
        dict(flow="re_export", partner="JPN", partner_basis="destination"),
        dict(national_code="03019290"),
    )
    out = assign_commodity(f, c)
    assert sorted(out["national_code"]) == sorted(["030192100", "03019210"])


def test_unit_conversion(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    out = add_standard_quantity(make_facts(dict(quantity=2.0, quantity_unit="T"), dict(quantity=5.0, quantity_unit="M3")), c)
    assert out["quantity_std"].iloc[0] == 2000.0
    assert math.isnan(out["quantity_std"].iloc[1]) and not out["unit_ok"].iloc[1]


def test_classify_target_other_mixed():
    assert classify_unit_value(10, 10 * 1_200_000, "unit_value", BAND)[:2] == ("target", 10.0)
    assert classify_unit_value(10, 10 * 4_000, "unit_value", BAND)[:2] == ("other", 0.0)
    cls, qty, est = classify_unit_value(10, 1 * 1_000_000 + 9 * 3_000, "unit_value", BAND)
    assert cls == "mixed" and est and qty == pytest.approx(1.0)


def test_classify_edge_cases():
    assert classify_unit_value(float("nan"), 1, "unit_value", BAND)[0] == "unknown_quantity"
    assert classify_unit_value(0, 0, "unit_value", BAND)[:2] == ("zero", 0.0)
    assert classify_unit_value(5, float("nan"), "none", None)[:2] == ("target", 5.0)
    assert classify_unit_value(5, float("nan"), "unit_value", BAND)[0] == "unknown_unit_value"


def test_prepare_separates_japanese_exports(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    # 日本の輸出（金額は千円単位）。1 kg の稚魚と 9 kg の成魚が同じ行に混在する場合
    f = make_facts(
        dict(reporter="JPN", flow="export", partner="HKG", partner_basis="destination", code_scheme="JP-9",
             national_code="030192000", quantity=10.0, value=(1_000_000 + 9 * 3_000) / 1000, currency="JPY",
             value_scale=1000.0, period="2025-12")
    )
    out = prepare(f, c)
    assert out.loc[0, "uv_class"] == "mixed"
    assert out.loc[0, "qty_in_scope"] == pytest.approx(1.0)
    assert out.loc[0, "season"] == 2026 and bool(out.loc[0, "in_balance_window"])


def test_mapping_validity_periods_for_canada(project, make_facts):
    """カナダは2025年1月に品目表を改めた。期間ごとに異なる対応が選ばれること。"""
    c = project.commodities["anguilla_glass_eel"]
    ca = dict(reporter="CAN", flow="export", partner="HKG", partner_basis="destination", code_scheme="CA-CEC8",
              currency="CAD", value_scale=1.0, quantity=100.0, value=100 * 4500.0)
    f = make_facts(
        {**ca, "period": "2024-06", "national_code": "03019200"},   # 旧コード（生きたウナギ全体）
        {**ca, "period": "2025-03", "national_code": "03019210"},   # 新コード（Elvers）
        {**ca, "period": "2025-03", "national_code": "03019290"},   # 新コード（その他）は上限の比較に含め、単価で判別する（2026-12-05）
        {**ca, "period": "2025-03", "national_code": "03019200"},   # 廃止後の旧コードは対象外
        {**ca, "period": "2024-06", "national_code": "03019290", "value": 100 * 20.0},  # 改正前の新コードは対象外
    )
    out = prepare(f, c).set_index(["period", "national_code"])
    assert len(out) == 3
    assert out.loc[("2024-06", "03019200"), "mapping_precision"] == "broader"
    assert out.loc[("2024-06", "03019200"), "uv_class"] == "target"
    assert out.loc[("2025-03", "03019210"), "mapping_precision"] == "exact"
    assert out.loc[("2025-03", "03019290"), "mapping_precision"] == "broader"
    assert out.loc[("2025-03", "03019290"), "uv_class"] == "target"
