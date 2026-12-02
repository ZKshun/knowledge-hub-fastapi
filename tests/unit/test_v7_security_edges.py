import hashlib
import json
from pathlib import Path

import pytest

from tests.unit.test_v7_security import observed, tokens

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/contracts/v7/security-edge"
ORIGINAL = json.loads((FIXTURES / "original.json").read_text(encoding="utf-8"))


def test_additional_original_key_constraints_and_signature_inputs_are_bound():
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["count"] == 26
    assert manifest["pythonGeneratesInputsOnly"] and not manifest["privateKeysArchived"]
    assert manifest["sourceCommit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
    for recipe in manifest["recipes"]:
        assert hashlib.sha256((ROOT / recipe["path"]).read_bytes()).hexdigest() == recipe["sha256"]
    assert (
        hashlib.sha256((FIXTURES / "original.json").read_bytes()).hexdigest()
        == manifest["evidenceSha256"]
    )
    assert (
        hashlib.sha256((FIXTURES / "source-build-manifest.json").read_bytes()).hexdigest()
        == manifest["buildManifestSha256"]
    )
    assert all(case["service"] == case["passport"] for case in ORIGINAL["verification"])


@pytest.mark.parametrize("case", ORIGINAL["verification"], ids=lambda case: case["name"])
def test_configured_key_constraints_and_bad_ec_signatures_match_original(case):
    codec = tokens(case["input"]["secret"])
    assert observed(lambda: codec.verify(case["input"]["token"])) == case["service"]
