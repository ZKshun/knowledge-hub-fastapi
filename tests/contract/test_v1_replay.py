import hashlib
import json
from pathlib import Path

import pytest

from tests.support.v1_replay import replay_case

FIXTURES = Path(__file__).parents[1] / "fixtures/contracts/v1"
CURRENT = FIXTURES.parent / "v6/http/regression"
RECORDS = sorted(FIXTURES.glob("[0-9]*.json"))


@pytest.mark.parametrize("path", RECORDS, ids=lambda path: path.stem)
async def test_historical_inputs_match_current_v6_http_and_database_evidence(storage, path):
    original = json.loads(path.read_text(encoding="utf-8"))
    case = json.loads((CURRENT / path.name).read_text(encoding="utf-8"))
    assert case["legacyInputSha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert case["request"] == original["request"]
    # Each original before-state was independently seeded, including failure/tie setup.
    await replay_case(storage, path.stem, case, case["before"])
