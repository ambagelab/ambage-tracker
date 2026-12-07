import pytest
from pydantic import ValidationError

from ambage_tracker.config import CodeMapping, UnitValueBand


def test_project_loads(project):
    assert set(project.reporters) == {"JPN", "HKG", "CHN", "TWN", "KOR", "CAN", "USA"}
    study = project.studies["eel_2026"]
    assert study.commodity == "anguilla_glass_eel"
    assert study.balance.reporter == "JPN"
    assert [t.id for t in study.validation_targets] == ["V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8"]


def test_mapping_fallback_to_export(project):
    c = project.commodities["anguilla_glass_eel"]
    assert c.mapping_for("HKG", "re_export").codes == ["03019210"]
    assert c.mapping_for("JPN", "domestic_export").codes == ["030192000"]
    assert c.mapping_for("USA", "import") is None


def test_codes_are_normalized(project):
    c = project.commodities["anguilla_glass_eel"]
    assert c.codes["JPN"]["import"][0].codes == ["030192100"]
    assert c.codes["CAN"]["import"][0].codes == ["0301920010"]


def test_broader_mapping_needs_separation():
    with pytest.raises(ValidationError):
        CodeMapping(scheme="X", codes=["1"], precision="broader")


def test_unit_value_band_order():
    with pytest.raises(ValidationError):
        UnitValueBand(target_min=10, other_max=20, target_ref=30, other_ref=1)
