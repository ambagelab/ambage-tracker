"""品目の差し替え：設定ファイルを足すだけで、別の品目（単位が m3 の木材）を同じ処理で分析できることを確かめる。"""

import math
import textwrap

from ambage_tracker.analyses.mirror import build_mirror
from ambage_tracker.config import load_project
from ambage_tracker.transform import prepare


def _write(path, text):
    path.write_text(textwrap.dedent(text), encoding="utf-8")


def test_swap_commodity_without_code_change(tmp_path, make_facts):
    cfg = tmp_path / "config"
    (cfg / "commodities").mkdir(parents=True)
    (cfg / "studies").mkdir()
    _write(cfg / "reporters.yaml", """
        reporters:
          JPN: {name_ja: 日本, source_id: jp, currency: JPY, partner_basis: {import: origin, export: destination}, access: test, licence: test, attribution: test}
          IDN: {name_ja: インドネシア, source_id: id, currency: USD, partner_basis: {import: origin, export: destination}, access: test, licence: test, attribution: test}
    """)
    _write(cfg / "commodities" / "sawn.yaml", """
        id: sawn_test
        name_ja: 製材（試験用）
        name_en: Sawn wood (test)
        hs6: ["440710"]
        standard_unit: M3
        season: {start_month: 4, label: start_year}
        codes:
          JPN: {import: {scheme: JP-9, codes: ["4407.10"]}}
          IDN: {export: {scheme: ID-8, codes: ["44071000"]}}
    """)
    _write(cfg / "studies" / "s.yaml", """
        id: sawn_study
        title_ja: 試験
        commodity: sawn_test
        period_from: "2024-03"
        period_to: "2024-04"
        reporters: [JPN, IDN]
        mirror_pairs: [{exporter: IDN, importer: JPN}]
        thresholds: {mirror_rel: 0.2, mirror_abs: 10, min_volume: 10}
    """)
    proj = load_project(cfg)
    c, s = proj.commodities["sawn_test"], proj.studies["sawn_study"]
    f = make_facts(
        dict(reporter="IDN", flow="export", partner="JPN", partner_basis="destination", code_scheme="ID-8",
             national_code="44071000", quantity=100.0, quantity_unit="MTQ", currency="USD", value_scale=1.0, period="2024-04"),
        dict(reporter="JPN", partner="IDN", code_scheme="JP-9", national_code="440710100", quantity=130.0,
             quantity_unit="M3", currency="JPY", period="2024-04"),
    )
    p = prepare(f, c)
    assert list(p["season"]) == [2024, 2024]
    m = build_mirror(p, s).set_index("period")
    assert m.loc["2024-04", "gap"] == 30 and bool(m.loc["2024-04", "flag"])
    assert math.isnan(m.loc["2024-03", "import_qty"])  # 未取得の月
