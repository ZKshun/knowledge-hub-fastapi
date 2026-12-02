"""Freeze original v6 re-observations of unchanged historical HTTP inputs."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/contracts"
CURRENT = FIXTURES / "v6/http"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_historical_inputs_and_new_original_responses_are_frozen() -> None:
    manifest = json.loads((CURRENT / "regression/manifest.json").read_text(encoding="utf-8"))
    assert manifest["sourceCommit"] == "95917a30f695cb8df97e1f7f0060aeba033b50ab"
    assert digest(CURRENT / "source-build.json") == manifest["sourceManifest"]["sha256"]
    assert digest(ROOT / "scripts/legacy_v6/http_regression_capture.py") == manifest["recipeSha256"]
    assert len(manifest["records"]) == 75
    for record in manifest["records"]:
        path = CURRENT / "regression" / record["file"]
        assert digest(path) == record["sha256"]
        current = json.loads(path.read_text(encoding="utf-8"))
        original_path = FIXTURES / "v1" / record["file"]
        original = json.loads(original_path.read_text(encoding="utf-8"))
        assert digest(original_path) == current["legacyInputSha256"]
        assert current["request"] == original["request"]
        assert (
            json.loads(bytes.fromhex(current["response"]["bodyHex"])) == current["response"]["body"]
        )


def test_additional_original_dto_observations_are_frozen() -> None:
    manifest = json.loads((CURRENT / "regression-extra-manifest.json").read_text(encoding="utf-8"))
    assert digest(CURRENT / "regression-extra.json") == manifest["observedSha256"]
    assert (
        digest(ROOT / "scripts/legacy_v6/http_regression_supplement.py") == manifest["recipeSha256"]
    )
    observed = json.loads((CURRENT / "regression-extra.json").read_text(encoding="utf-8"))
    assert len(observed["observations"]) == manifest["count"] == 9
