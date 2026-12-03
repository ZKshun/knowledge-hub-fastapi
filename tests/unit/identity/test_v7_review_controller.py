"""Replay the original controller's actor forwarding boundary, without claiming HTTP."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from starlette.requests import Request

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.modules.identity.models import AuthUser
from knowledge_hub.modules.reviews.router import ReviewServices, approve, reject
from knowledge_hub.modules.reviews.schemas import ReviewDecisionRequest
from knowledge_hub.modules.reviews.service import ReviewService

ROOT = Path(__file__).resolve().parents[3]
ACTOR = ROOT / "tests/fixtures/contracts/v7/actor"
ORIGINAL = json.loads((ACTOR / "observed.json").read_text(encoding="utf-8"))["controller"]


class RecordingReview:
    def __init__(self) -> None:
        self.calls: list[list[object]] = []

    async def approve(self, *args: object) -> Document:
        self.calls.append(list(args))
        return self.document()

    async def reject(self, *args: object) -> Document:
        self.calls.append(list(args))
        return self.document()

    def document(self) -> Document:
        return Document(
            id=DocumentId("9007199254741037"),
            title="synthetic",
            content_id="6b0f93a25b30433c7dcd7a92",
            created_at=datetime(2025, 1, 2, tzinfo=UTC),
            updated_at=datetime(2025, 1, 2, tzinfo=UTC),
        )


@pytest.mark.parametrize("case", ORIGINAL, ids=lambda item: item["name"])
async def test_original_controller_actor_arguments(case: dict[str, Any]) -> None:
    raw = case["user"]
    actor = AuthUser(
        permissions=[],
        user_id=raw["userId"],
        username=raw["username"],
        roles=raw["roles"],
        real_name=raw.get("realName"),
    )
    request = Request({"type": "http", "state": {"auth_user": actor}})
    service = RecordingReview()
    endpoint = approve if case["name"].startswith("approve") else reject
    result = await endpoint(
        "9007199254742037",
        ReviewServices(cast(ReviewService, service)),
        request,
        ReviewDecisionRequest(reviewComment=" Comment "),
    )
    assert service.calls == case["calls"]
    assert result.id == "9007199254741037"


def test_v7_review_regression_provenance() -> None:
    folder = ROOT / "tests/fixtures/contracts/v7/http/review-regression"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest["outputs"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
    for field in ("recipes", "originalInputs"):
        for name, digest in manifest[field].items():
            assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
    assert manifest["sourceCommit"] == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
