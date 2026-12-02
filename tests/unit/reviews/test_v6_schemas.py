"""Replay original HTTP DTO outcomes separately from parser and business rejections."""

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

import pytest
from pydantic import BaseModel

from knowledge_hub.modules.documents.schemas import (
    CreateDocumentRequest,
    LegacyValidationError,
    UpdateDocumentRequest,
    create_command,
)
from knowledge_hub.modules.reviews.schemas import ReviewDecisionRequest, ReviewTasksQueryRequest

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/contracts/v6/http"
ORIGINAL = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))["observations"]
V7_REVIEW = FIXTURES.parents[1] / "v7/http/review-regression"
V7_INPUTS = {
    item["name"]: item
    for item in json.loads((V7_REVIEW / "inputs.json").read_text(encoding="utf-8"))["dtos"]
}
V7_OUTCOMES = {
    item["name"]: item
    for item in json.loads((V7_REVIEW / "observed.json").read_text(encoding="utf-8"))["dtos"]
}


def selected(record: dict[str, Any]) -> bool:
    name = record["case"]["name"]
    return bool(
        name.startswith(("query-", "create-status-", "patch-status-", "decision-order-"))
        or name.startswith(("decision-approve-review", "decision-reject-review"))
        or name
        in {
            f"decision-root-{action}-{index}"
            for action in ("approve", "reject")
            for index in (2, 3, 4)
        }
    )


def input_and_model(record: dict[str, Any]) -> tuple[object, type[BaseModel]]:
    case = record["case"]
    name = case["name"]
    if name.startswith("query-"):
        data: dict[str, object] = {}
        for key, item in parse_qsl(case["path"].partition("?")[2], keep_blank_values=True):
            previous = data.get(key)
            data[key] = (
                [*previous, item]
                if isinstance(previous, list)
                else [previous, item]
                if key in data
                else item
            )
        return data, ReviewTasksQueryRequest
    body = json.loads(bytes.fromhex(case["body_hex"]))
    model = (
        CreateDocumentRequest
        if name.startswith("create-")
        else UpdateDocumentRequest
        if name.startswith("patch-")
        else ReviewDecisionRequest
    )
    return body, model


@pytest.mark.parametrize(
    "record", [r for r in ORIGINAL if selected(r)], ids=lambda r: r["case"]["name"]
)
def test_dto_matches_original_http_stage(record: dict[str, Any]) -> None:
    expected = json.loads(bytes.fromhex(record["response"]["bodyHex"]))
    messages = expected.get("message")
    body, model = input_and_model(record)
    if model is ReviewDecisionRequest:
        name = record["case"]["name"]
        assert V7_INPUTS[name]["originalBodyHex"] == record["case"]["body_hex"]
        current = V7_OUTCOMES[name]
        messages = None if current["ok"] else current["error"]["response"]["message"]
        if isinstance(body, dict) and not {"reviewerId", "reviewerName"}.intersection(body):
            # The removed identity fields alone may change the old DTO outcome.
            prior_messages = expected.get("message")
            assert messages == (prior_messages if isinstance(prior_messages, list) else None)
    if isinstance(messages, list):
        with pytest.raises(LegacyValidationError) as error:
            model.model_validate(body)
        assert error.value.messages == messages
    else:
        parsed = model.model_validate(body)
        if isinstance(parsed, ReviewTasksQueryRequest):
            assert parsed.page == expected["page"]
            assert parsed.page_size == expected["pageSize"]
        if isinstance(parsed, (CreateDocumentRequest, UpdateDocumentRequest)):
            assert isinstance(body, dict)
            assert parsed.status == body["status"]


@pytest.mark.parametrize("label", ["Draft", "Published", "Archived", "PendingReview"])
def test_valid_enum_label_reaches_new_service_business_validation(label: str) -> None:
    request = CreateDocumentRequest.model_validate(
        {"title": "synthetic", "content": "", "status": label}
    )
    assert create_command(request).status == label
