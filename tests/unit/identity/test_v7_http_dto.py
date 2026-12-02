"""Replay the fixed original ValidationPipe and Passport results without a Node runtime."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from knowledge_hub.modules.documents.schemas import LegacyValidationError
from knowledge_hub.modules.identity.guards import bearer_token
from knowledge_hub.modules.identity.schemas import validate_auth_body
from knowledge_hub.modules.reviews.schemas import validate_decision

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests/fixtures/contracts/v7/http"
INPUT = json.loads((FIXTURES / "sdk-inputs.json").read_text(encoding="utf-8"))
OBSERVED = json.loads((FIXTURES / "sdk.json").read_text(encoding="utf-8"))
EXPECTED = {item["name"]: item for item in OBSERVED["dtos"]}


def test_v7_http_original_files_are_frozen() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest["outputs"].items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == digest, name
    for name, digest in manifest["recipes"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    assert manifest["sourceCommit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
    additional = json.loads((FIXTURES / "additional/manifest.json").read_text(encoding="utf-8"))
    assert additional["priorSha256"] == manifest["outputs"]["default.json"]
    for name, digest in additional["outputs"].items():
        assert hashlib.sha256((FIXTURES / "additional" / name).read_bytes()).hexdigest() == digest
    for name, digest in additional["recipes"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("case", INPUT["dtos"], ids=lambda case: case["name"])
def test_v7_original_dto(case: dict[str, Any]) -> None:
    expected = EXPECTED[case["name"]]
    try:
        value = (
            validate_decision(case.get("value"))
            if case["dto"] == "ReviewDecisionDto"
            else validate_auth_body(case["dto"], case.get("value"))
        )
    except LegacyValidationError as error:
        actual = {
            "ok": False,
            "response": {"message": error.messages, "error": "Bad Request", "statusCode": 400},
        }
    else:
        actual = {"ok": True, "value": value}
    target = (
        {"ok": True, "value": expected["value"]}
        if expected["ok"]
        else {"ok": False, "response": expected["error"]["response"]}
    )
    assert actual == target


@pytest.mark.parametrize("case", OBSERVED["headers"], ids=lambda case: repr(case["value"]))
def test_v7_original_bearer_extractor(case: dict[str, Any]) -> None:
    assert bearer_token(case["value"]) == case["token"]
