import json
from pathlib import Path

import pytest

from adaptive_ml.data.ingest import ingest
from adaptive_ml.data.validate import validate


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "data/synthetic/round1_test_session.json"
OLD_FIXTURE = FIXTURE.with_name("completed_session.json")
CURRENT_BANK = ROOT / "content/question_bank.json"
CURRENT_PLANS = ROOT / "web/src/setup/question-plans.json"
HISTORICAL_METADATA = Path(__file__).parent / "fixtures/metadata/prototype-0.4.2"
HISTORICAL_BANK = HISTORICAL_METADATA / "question_bank.json"
HISTORICAL_PLANS = HISTORICAL_METADATA / "question-plans.json"
METADATA = Path(__file__).parent / "fixtures/metadata/prototype-0.3.3"
BANK = METADATA / "question_bank.json"
PLANS = METADATA / "question-plans.json"


@pytest.fixture
def bank():
    return json.loads(BANK.read_bytes())


@pytest.fixture
def plans():
    return json.loads(PLANS.read_bytes())


@pytest.fixture
def payload():
    return json.loads(FIXTURE.read_bytes())


@pytest.fixture
def pipeline(tmp_path, bank, plans):
    def run(document, *, shape="auto", source="fixture", session_id=None, name="input.json"):
        path = tmp_path / name
        path.write_bytes(document if isinstance(document, bytes) else json.dumps(document).encode())
        original = path.read_bytes()
        raw = ingest(path, source, shape, session_id)
        result = validate(raw, {bank["bank_version"]: bank}, plans=[plans])
        assert path.read_bytes() == original
        return raw, result
    return run
