import math

import pandas as pd

from ambage_tracker.analyses.balance import supply_balance
from ambage_tracker.analyses.flags import collect_flags, flag_export_bans, flag_non_producer
from ambage_tracker.analyses.hub import hub_balance
from ambage_tracker.analyses.mirror import aggregate_mirror, build_mirror
from ambage_tracker.analyses.validation import evaluate_targets
from ambage_tracker.config import MirrorPair, Study
from ambage_tracker.transform import prepare

# 2024年のカナダの輸出は旧コード 03019200（生きたウナギ全体）で記録され、単価で稚魚を判別する
CAN_EXPORT = dict(reporter="CAN", flow="export", partner="HKG", partner_basis="destination", code_scheme="CA-CEC8",
                  national_code="03019200", currency="CAD", value_scale=1.0)


def _study(**kw):
    base = dict(id="t", title_ja="試験", commodity="anguilla_glass_eel", period_from="2024-01", period_to="2024-03",
                reporters=["CAN", "HKG", "JPN", "TWN"], mirror_pairs=[MirrorPair(exporter="CAN", importer="HKG")])
    base.update(kw)
    return Study(**base)


def test_mirror_gap_flag_and_coverage(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    f = make_facts(
        {**CAN_EXPORT, "period": "2024-01", "quantity": 1000.0, "value": 1000 * 4500.0},
        dict(period="2024-01", quantity=3000.0),
        dict(period="2024-02", quantity=500.0),
        dict(period="2024-03", quantity=800.0),
    )
    cov = {("CAN", "export", "2024-01"), ("CAN", "export", "2024-02"),
           ("HKG", "import", "2024-01"), ("HKG", "import", "2024-02"), ("HKG", "import", "2024-03")}
    m = build_mirror(prepare(f, c), _study(), cov).set_index("period")
    assert m.loc["2024-01", "gap"] == 2000 and bool(m.loc["2024-01", "flag"])
    assert m.loc["2024-02", "export_qty"] == 0 and bool(m.loc["2024-02", "flag"])  # 取得済みで行がない月は0
    assert math.isnan(m.loc["2024-03", "export_qty"]) and not bool(m.loc["2024-03", "flag"])  # 未取得の月は欠損
    agg = aggregate_mirror(m.reset_index(), c)
    assert int(agg["months_export_uncovered"].sum()) == 1


def test_non_producer_rules(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    f = make_facts(
        dict(flow="domestic_export", partner="JPN", partner_basis="destination", quantity=100.0),
        dict(flow="domestic_export", partner="KOR", partner_basis="destination", quantity=float("nan"),
             quantity_status="not_available"),
        dict(reporter="JPN", partner="HKG", code_scheme="JP-9", national_code="030192100", currency="JPY", quantity=50.0),
    )
    fl = flag_non_producer(prepare(f, c), c)
    assert sorted(zip(fl["reporter"], fl["severity"])) == [("HKG", "alert"), ("HKG", "info"), ("JPN", "alert")]


def test_export_ban(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    tw = dict(reporter="TWN", flow="export", partner="HKG", partner_basis="destination", code_scheme="TW-CCC11",
              national_code="03019210000", currency="TWD", value_scale=1.0, quantity=10.0, value=10 * 400000)
    f = make_facts(
        {**tw, "period": "2024-12"},
        {**tw, "period": "2024-05"},
        dict(partner="TWN", period="2025-01", quantity=20.0, value=20 * 30.0),
    )
    fl = flag_export_bans(prepare(f, c), c)
    assert sorted(zip(fl["reporter"], fl["period"], fl["severity"])) == [("HKG", "2025-01", "warn"), ("TWN", "2024-12", "alert")]


def test_hub_balance_requires_both_sides(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    study = _study(period_to="2024-02", hub="HKG", mirror_pairs=[])
    f = make_facts(
        dict(period="2024-01", quantity=1000.0),
        dict(period="2024-01", flow="re_export", partner="JPN", partner_basis="destination", quantity=300.0),
    )
    cov = {("HKG", "import", "2024-01"), ("HKG", "export", "2024-01"), ("HKG", "import", "2024-02")}
    h = hub_balance(prepare(f, c), study, cov).set_index("period")
    assert h.loc["2024-01", "imports_minus_exports"] == 700
    assert h.loc["2024-02", "imports"] == 0
    assert math.isnan(h.loc["2024-02", "imports_minus_exports"])


def test_supply_balance(project, make_facts, root):
    c = project.commodities["anguilla_glass_eel"]
    jp = dict(reporter="JPN", code_scheme="JP-9", currency="JPY", value_scale=1000.0, national_code="030192100")
    f = make_facts(
        {**jp, "period": "2025-11", "partner": "CHN", "quantity": 3000.0},
        {**jp, "period": "2026-01", "partner": "HKG", "quantity": 2900.0},
        {**jp, "period": "2026-07", "partner": "CHN", "quantity": 999.0},  # 集計期間（11月〜5月）の外
        {**jp, "period": "2025-12", "flow": "export", "partner": "HKG", "partner_basis": "destination",
         "national_code": "030192000", "quantity": 2400.0, "value": 2400.0 * 1_000_000 / 1000},
    )
    months = ["2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-07"]
    cov = {("JPN", fam, m) for fam in ("import", "export") for m in months}
    inputs = pd.read_csv(root / "reference" / "jfa_eel_balance.csv")
    b = supply_balance(prepare(f, c), c, "JPN", inputs, cov).set_index("season")
    assert b.loc[2026, "imports_stat"] == 5900
    assert b.loc[2026, "exports_stat"] == 2400
    assert b.loc[2026, "explained"] == 11800 + 5900 - 2400
    assert b.loc[2026, "residual"] == 16600 - 15300
    assert math.isnan(b.loc[2025, "imports_stat"])  # 取得していない漁期は0ではなく欠損


def test_validation_and_flag_collection(project, make_facts):
    c = project.commodities["anguilla_glass_eel"]
    study = project.studies["eel_2026"]
    f = make_facts(*[dict(period=f"2022-{m:02d}", quantity=43416 / 12) for m in range(1, 13)])
    p = prepare(f, c)
    v = evaluate_targets(p, study).set_index("id")
    assert v.loc["V3", "status"] == "pass"
    assert v.loc["V4", "status"] == "no_data"
    flags = collect_flags(p, c, study, build_mirror(p, study))
    assert list(flags.columns)[:2] == ["rule_id", "severity"]


def test_periods_of_season(project):
    c = project.commodities["anguilla_glass_eel"]
    from ambage_tracker.transform import periods_of_season

    assert periods_of_season(2026, c.season, c.balance_window) == [
        "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05"]
    assert len(periods_of_season(2026, c.season)) == 12


def test_partial_season_is_marked(project, make_facts, root):
    c = project.commodities["anguilla_glass_eel"]
    study = project.studies["eel_2026"]
    jp = dict(reporter="JPN", code_scheme="JP-9", currency="JPY", value_scale=1000.0, national_code="030192100", partner="CHN")
    f = make_facts({**jp, "period": "2026-01", "quantity": 2000.0}, {**jp, "period": "2026-02", "quantity": 500.0})
    cov = {("JPN", fam, m) for fam in ("import", "export") for m in ("2026-01", "2026-02")}
    p = prepare(f, c)
    b = supply_balance(p, c, "JPN", pd.read_csv(root / "reference" / "jfa_eel_balance.csv"), cov).set_index("season")
    assert b.loc[2026, "import_months_covered"] == 2 and b.loc[2026, "months_in_window"] == 7
    assert not bool(b.loc[2026, "complete"])
    v = evaluate_targets(p, study, c, cov).set_index("id")
    assert v.loc["V1", "status"] == "partial" and v.loc["V1", "months_covered"] == 2


def test_mirror_can_restrict_exporter_flows(project, make_facts):
    """原産国の基準をそろえるため、輸出側を国内産の輸出だけに絞れること。"""
    c = project.commodities["anguilla_glass_eel"]
    ca = dict(CAN_EXPORT, period="2024-02", value=0.0)
    f = make_facts(
        {**ca, "flow": "domestic_export", "quantity": 10.0, "value": 10 * 4500.0},
        {**ca, "flow": "re_export", "quantity": 140.0, "value": 140 * 4500.0},
        dict(period="2024-02", quantity=23610.0),
    )
    study = _study(period_from="2024-02", period_to="2024-02", mirror_pairs=[
        MirrorPair(exporter="CAN", importer="HKG"),
        MirrorPair(exporter="CAN", importer="HKG", export_flows=["domestic_export"], label="カナダ産のみ"),
    ])
    m = build_mirror(prepare(f, c), study).set_index("label")
    assert m.loc["", "export_qty"] == 150 and m.loc["カナダ産のみ", "export_qty"] == 10
    agg = aggregate_mirror(m.reset_index(), c)
    assert set(agg["label"]) == {"", "カナダ産のみ"}


def test_mirror_marks_totals_only_months_uncovered(project, make_facts):
    """輸出の合計しかない月は、国内産だけの比較では欠損とする（0と誤らない）。合計の比較には使う。"""
    c = project.commodities["anguilla_glass_eel"]
    f = make_facts(
        dict(CAN_EXPORT, period="2024-01", quantity=100.0, value=100 * 4500.0),  # 合計だけ（例：ウェブアプリ）
        dict(CAN_EXPORT, period="2024-02", flow="domestic_export", quantity=10.0, value=10 * 4500.0),
        dict(period="2024-01", quantity=80.0),
        dict(period="2024-02", quantity=30.0),
    )
    study = _study(period_from="2024-01", period_to="2024-03", mirror_pairs=[
        MirrorPair(exporter="CAN", importer="HKG"),
        MirrorPair(exporter="CAN", importer="HKG", export_flows=["domestic_export"], label="カナダ産のみ"),
    ])
    cov = {(r, fam, p) for r, fam in (("CAN", "export"), ("HKG", "import")) for p in ("2024-01", "2024-02", "2024-03")}
    m = build_mirror(prepare(f, c), study, cov).set_index(["label", "period"])
    assert m.loc[("", "2024-01"), "export_qty"] == 100
    assert math.isnan(m.loc[("カナダ産のみ", "2024-01"), "export_qty"])
    assert not m.loc[("カナダ産のみ", "2024-01"), "export_covered"]
    assert m.loc[("カナダ産のみ", "2024-02"), "export_qty"] == 10
    assert m.loc[("カナダ産のみ", "2024-03"), "export_qty"] == 0  # 取引のない月は0のまま

