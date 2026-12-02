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
            assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected, name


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
