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


def test_v7_same_historical_inputs_and_before_states_are_frozen() -> None:
    current = FIXTURES / "v7/http/regression"
    manifest = json.loads((current / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["sourceCommit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
    assert digest(FIXTURES / "v7/http/source-build.json") == manifest["sourceManifest"]["sha256"]
    assert digest(ROOT / "scripts/legacy_v7/http_regression_capture.py") == manifest["recipeSha256"]
    assert len(manifest["records"]) == 75
    assert manifest["mongoFailureAppName"] == "kh-v7-http-regression"
    assert manifest["actor"]["userId"] == "1000000000000000001"
    assert manifest["actor"]["roles"] == ["ROLE_ADMIN", "ROLE_REVIEWER"]
    for group in ("sharedRecipes", "sourceInputs"):
        for name, expected in manifest[group].items():
            assert digest(ROOT / name) == expected
    for entry in manifest["records"]:
        path = current / entry["file"]
        assert digest(path) == entry["sha256"]
        observed = json.loads(path.read_text(encoding="utf-8"))
        prior = json.loads((CURRENT / "regression" / path.name).read_text(encoding="utf-8"))
        assert observed["request"] == prior["request"]
        assert observed["before"] == prior["before"]
        assert (
            json.loads(bytes.fromhex(observed["response"]["bodyHex"]))
            == observed["response"]["body"]
        )


def test_v7_historical_sequences_keep_all_original_case_bytes() -> None:
    for group in ("default", "uri", "no-review"):
        folder = FIXTURES / "v7/http/historical" / group
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        for name, expected in manifest["outputs"].items():
            assert digest(folder / name) == expected
        for name, expected in (manifest["recipes"] | manifest["priorInput"]).items():
            assert digest(ROOT / name) == expected
        original_path = next(iter(manifest["priorInput"]))
        prior = json.loads((ROOT / original_path).read_text(encoding="utf-8"))
        actual = json.loads((folder / "observed.json").read_text(encoding="utf-8"))
        assert len(actual["observations"]) == len(prior["observations"])
        for old, new in zip(prior["observations"], actual["observations"], strict=True):
            if group == "uri":
                assert {key: old[key] for key in ("method", "path", "bodyHex")} == {
                    key: new[key] for key in ("method", "path", "bodyHex")
                }
            else:
                assert old["case"] == new["case"]
        if group != "uri":
            startup = json.loads((folder / "startup.json").read_text(encoding="utf-8"))
            recipe = "http_regression_false_launch.py" if group == "no-review" else "launch.py"
            assert digest(ROOT / "scripts/legacy_v7" / recipe) == startup["recipeSha256"]
            if group == "no-review":
                assert startup["approval"] == actual["requireApproval"] == "false"
