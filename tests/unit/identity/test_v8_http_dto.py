"""Direct fixed Nest v8 DTO/primitive results, independent of Python expected output."""

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.documents.schemas import LegacyValidationError
from knowledge_hub.modules.identity.transport import primitive_query_string
from knowledge_hub.modules.identity.validation import transform_identity_dto

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests/fixtures/contracts/v8/http"
INPUT = json.loads((FIXTURES / "sdk/inputs.json").read_text(encoding="utf-8"))
OBSERVED = json.loads((FIXTURES / "sdk/observed.json").read_text(encoding="utf-8"))
DTO_RESULTS = {row["name"]: row for row in OBSERVED["dtos"]}
PRIMITIVE_RESULTS = {row["name"]: row for row in OBSERVED["primitives"]}


def encode(value: object) -> object:
    if value is UNDEFINED:
        return {"__undefined": True}
    if isinstance(value, float) and not math.isfinite(value):
        return {
            "__number": "NaN" if math.isnan(value) else "Infinity" if value > 0 else "-Infinity"
        }
    if isinstance(value, list):
        return [encode(item) for item in value]
    if isinstance(value, dict):
        return {key: encode(item) for key, item in value.items()}
    return value


def test_v8_original_http_archives_and_recipes_are_frozen() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["sourceCommit"] == "7c36ac86e3860f240c0dc9740177c6d505aaff52"
    for name, expected in manifest["files"].items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == expected, name
    for mode in ("default", "email-verify", "no-review", "sdk"):
        provenance_path = (
            FIXTURES / mode / ("manifest.json" if mode == "sdk" else "provenance.json")
        )
        provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
        for name, expected in provenance["recipes"].items():
            recipe = ROOT / name
            if name == "scripts/legacy_v8/http_sdk_capture.py":
                recipe = ROOT / "scripts/legacy_v8/archives/http_sdk_capture-before-ci.py.txt"
            assert hashlib.sha256(recipe.read_bytes()).hexdigest() == expected, name


def test_sorted_sdk_recipe_recapture_preserves_all_original_observations() -> None:
    current = FIXTURES / "sdk-ci"
    assert current.is_dir(), "The sorted recipe requires a new actual original SDK capture"
    provenance = json.loads((current / "manifest.json").read_bytes())
    original = json.loads((FIXTURES / "sdk/manifest.json").read_bytes())
    for field in ("sourceCommit", "kind", "sourceManifestSha256"):
        assert provenance[field] == original[field]
    assert provenance["capturedAt"] > original["capturedAt"]
    assert set(provenance["recipes"]) == set(original["recipes"])
    for name, expected in provenance["recipes"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected, name
    assert (
        provenance["recipes"]["scripts/legacy_v8/http_sdk_capture.py"]
        != original["recipes"]["scripts/legacy_v8/http_sdk_capture.py"]
    )
    assert set(provenance["outputs"]) == {"inputs.json", "observed.json"}
    for name, expected in provenance["outputs"].items():
        actual = (current / name).read_bytes()
        assert hashlib.sha256(actual).hexdigest() == expected, name
        assert actual == (FIXTURES / "sdk" / name).read_bytes(), name
    observed = json.loads((current / "observed.json").read_bytes())
    assert len(observed["dtos"]) == 632 and len(observed["primitives"]) == 13
    run = json.loads((current / "capture-run.json").read_bytes())
    assert run["exitCode"] == 0
    assert run["recipeHashesBefore"] == run["recipeHashesAfter"] == provenance["recipes"]
    assert (
        run["sourceManifestSha256Before"]
        == run["sourceManifestSha256After"]
        == provenance["sourceManifestSha256"]
    )
    assert run["node"] == observed["node"] == "v22.23.2"
    assert (
        run["collectorManifestSha256"]
        == hashlib.sha256((current / "manifest.json").read_bytes()).hexdigest()
    )


@pytest.mark.parametrize("case", INPUT["dtos"], ids=lambda row: row["name"])
def test_v8_original_dto(case: dict[str, Any]) -> None:
    value = UNDEFINED if case.get("undefined") else case["value"]
    try:
        result = transform_identity_dto(case["dto"], value)
    except LegacyValidationError as error:
        actual: dict[str, object] = {
            "name": case["name"],
            "ok": False,
            "error": {
                "name": "BadRequestException",
                "message": "Bad Request Exception",
                "status": 400,
                "response": {"message": error.messages, "error": "Bad Request", "statusCode": 400},
            },
        }
    else:
        actual = {"name": case["name"], "ok": True, "value": encode(result)}
    assert actual == DTO_RESULTS[case["name"]]


@pytest.mark.parametrize("case", INPUT["primitives"], ids=lambda row: row["name"])
def test_v8_original_named_string_query(case: dict[str, Any]) -> None:
    value = UNDEFINED if case.get("undefined") else case["value"]
    try:
        result = primitive_query_string(value)
    except TypeError as error:
        actual: dict[str, object] = {
            "name": case["name"],
            "ok": False,
            "error": {"name": "TypeError", "message": str(error)},
        }
    else:
        actual = {"name": case["name"], "ok": True, "value": encode(result)}
    assert actual == PRIMITIVE_RESULTS[case["name"]]
