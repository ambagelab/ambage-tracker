from pathlib import Path

import pandas as pd
import pytest

from ambage_tracker.config import load_project
from ambage_tracker.schema import validate_facts

ROOT = Path(__file__).resolve().parents[1]

# 試験用の行の既定値（香港の、カナダ原産の稚魚の輸入）
BASE = dict(
    source_id="test", reporter="HKG", partner="CAN", partner_basis="origin", flow="import", period="2024-01",
    code_scheme="HKHS-8", national_code="03019210", quantity=100.0, quantity_unit="KG", value=1000.0,
    currency="HKD", value_scale=1000.0,
)


@pytest.fixture(scope="session")
def root():
    return ROOT


@pytest.fixture(scope="session")
def project():
    return load_project(ROOT / "config")


@pytest.fixture
def make_facts():
    def _make(*rows):
        return validate_facts(pd.DataFrame([{**BASE, **r} for r in rows]))

    return _make
