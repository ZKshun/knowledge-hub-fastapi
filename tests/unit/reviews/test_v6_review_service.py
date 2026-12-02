"""Service boundaries are derived from fixed-original direct.json, not Python outputs."""

import asyncio
import importlib
import json
from dataclasses import fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.models import Document

EVIDENCE = json.loads(
    (Path(__file__).parents[2] / "fixtures/contracts/v6/reviews/direct.json").read_text(
        encoding="utf-8"
    )
)
STAMP = datetime(2024, 1, 2, 3, 4, 5, 678000, tzinfo=UTC)
V7_ACTOR = json.loads(
    (Path(__file__).parents[2] / "fixtures/contracts/v7/actor/observed.json").read_bytes()
)
V7_NULL_NAME = next(
    case["after"]["reviews"][0]["reviewer_name"]
    for case in V7_ACTOR["observations"]
    if case["recipe"]["name"] == "approve-null-name"
)


def original(name: str) -> dict[str, Any]:
    return next(record for record in EVIDENCE["records"] if record["recipe"]["name"] == name)


def implementation() -> tuple[Any, Any, Any]:
    try:
        models = importlib.import_module("knowledge_hub.modules.reviews.models")
        service = importlib.import_module("knowledge_hub.modules.reviews.service")
        errors = importlib.import_module("knowledge_hub.modules.reviews.errors")
    except ModuleNotFoundError:
        pytest.fail("The mapped review service has not been implemented")
    return models, service, errors


class Boundary:
    """In-memory boundary for phase faults; real persistence has separate integration tests."""

    def __init__(self, recipe: dict[str, Any], models: Any) -> None:
        self.recipe, self.events = recipe, []
        self.document = (
            None
            if recipe.get("missingDocument") or recipe.get("deleted")
            else Document(
                id=DocumentId("101"),
                title="synthetic review document",
                content_id="65a000000000000000000001",
                status=recipe.get("status", 0),
                created_at=STAMP,
                updated_at=STAMP,
                publish_time=STAMP,
            )
        )
        self.review = None
        if recipe.get("pending") or (
            recipe["op"] in ("approve", "reject") and not recipe.get("missingReview")
        ):
            self.review = models.ReviewRecord(
                id="201",
                document_id=DocumentId("101"),
                before_status=recipe.get("beforeStatus", 0),
                created_at=STAMP,
                review_result=recipe.get("result"),
            )
        self.models, self.body = models, "synthetic review body"
        self.generated = 0
        self.ticks = 0

    def next_id(self) -> DocumentId:
        self.generated += 1
        self.events.append("id")
        return DocumentId("301")

    def now(self) -> datetime:
        self.ticks += 1
        self.events.append("clock")
        return STAMP.replace(second=5 + self.ticks, microsecond=678999)

    async def get_metadata(self, document_id: DocumentId) -> Document | None:
        self.events.append("get-document")
        return self.document

    async def save_metadata(self, current: Document, target: Document) -> Document:
        self.events.append("save-document")
        if self.recipe.get("documentSaveFailure"):
            raise RuntimeError("synthetic document save failure")
        self.document = target
        return target

    async def load_publication_content(self, content_id: str) -> object:
        self.events.append("load-content")
        if self.recipe.get("mongoFailure"):
            raise RuntimeError("synthetic Mongo read failure")
        return self.body

    async def find_pending(self, document_id: DocumentId, *, latest: bool = False) -> Any:
        self.events.append("find-pending")
        return self.review

    async def find_review(self, review_id: str) -> Any:
        self.events.append("find-review")
        return self.review

    async def insert_pending(
        self, review_id: str, document_id: DocumentId, before_status: int
    ) -> Any:
        self.events.append("insert-review")
        self.review = self.models.ReviewRecord(
            id=review_id, document_id=document_id, before_status=before_status, created_at=STAMP
        )
        return self.review

    async def save_review(
        self, current: Any, target: Any, *, provided_fields: frozenset[str] | None = None
    ) -> Any:
        self.events.append("save-review")
        names = provided_fields if provided_fields is not None else {f.name for f in fields(target)}
        self.review = replace(self.review, **{name: getattr(target, name) for name in names})
        return target

    async def after_publish(self, document: Document, content: object = None) -> None:
        self.events.append(("publish", document.id, content))
        if self.recipe.get("mqFailure"):
            raise RuntimeError("synthetic MQ rejection")

    async def after_unpublish(self, document_id: DocumentId) -> None:
        self.events.append(("unpublish", document_id))
        if self.recipe.get("mqFailure"):
            raise RuntimeError("synthetic MQ rejection")


def setup(name: str) -> tuple[Any, Boundary, dict[str, Any], Any]:
    models, module, errors = implementation()
    record = original(name)
    boundary = Boundary(record["recipe"], models)
    service = module.ReviewService(
        store=boundary, documents=boundary, publisher=boundary, ids=boundary, clock=boundary
    )
    return service, boundary, record, errors


async def invoke(service: Any, recipe: dict[str, Any]) -> Any:
    decision = recipe.get("decision", {})
    if recipe["op"] == "submit":
        return await service.submit_for_review(DocumentId(recipe.get("inputId", "101")))
    if recipe["op"] == "approve":
        return await service.approve(
            recipe.get("reviewId", "201"),
            reviewer_id=decision.get("reviewerId"),
            reviewer_name=decision.get("reviewerName"),
            review_comment=decision.get("reviewComment"),
        )
    return await service.reject(
        "201",
        decision.get("reviewComment"),
        reviewer_id=decision.get("reviewerId"),
        reviewer_name=decision.get("reviewerName"),
    )


@pytest.mark.parametrize(
    "name",
    [
        "submit-status-2",
        "submit-status-3",
        "submit-status-9",
        "submit-missing",
        "submit-deleted",
        "submit-pending",
        "submit-status-precedes-pending",
        "approve-result-0",
        "approve-result-1",
        "approve-result-2",
        "approve-result-9",
        "approve-review-missing",
        "reject-default-missing-comment",
        "reject-null-comment",
        "reject-blank-comment",
        "reject-comment-precedes-missing",
        "reject-review-missing",
    ],
)
async def test_original_rejection_and_phase_precedence(name: str) -> None:
    service, boundary, record, _ = setup(name)
    with pytest.raises(Exception) as caught:
        await invoke(service, record["recipe"])
    assert str(caught.value) == record["result"]["message"]
    assert not any(
        x in boundary.events
        for x in ("save-review", "insert-review", "save-document", "load-content")
    )
    assert boundary.generated == 0
    if name.startswith("reject-") and "comment" in name:
        assert boundary.events == []
    if name == "submit-status-precedes-pending":
        assert boundary.events == ["get-document"]


@pytest.mark.parametrize(
    "name", ["submit-status-0", "submit-status-1", "submit-id-000101", "submit-mq-reject"]
)
async def test_submit_commits_review_then_document_then_original_id_hook(name: str) -> None:
    service, boundary, record, _ = setup(name)
    result = await invoke(service, record["recipe"])
    assert result.status == record["result"]["value"]["status"] == 3
    assert boundary.review.before_status == record["after"]["reviews"][0]["before_status"]
    assert boundary.events[:5] == [
        "get-document",
        "find-pending",
        "id",
        "insert-review",
        "save-document",
    ]
    expected = (
        []
        if record["recipe"].get("status", 0) == 0
        else [("unpublish", record["recipe"].get("inputId", "101"))]
    )
    assert boundary.events[5:] == expected


@pytest.mark.parametrize(
    "name",
    [
        "approve-defaults",
        "approve-empty-values",
        "approve-explicit-null",
        "approve-status-9",
        "approve-mq-reject",
    ],
)
async def test_approval_defaults_two_clock_calls_and_post_commit_content(name: str) -> None:
    service, boundary, record, _ = setup(name)
    result = await invoke(service, record["recipe"])
    expected = record["after"]["reviews"][0]
    # v6 phase/clock/content expectations remain immutable. v7 removed only the
    # old reviewer-name fallback; explicit null is proven by the new source R.
    expected_name = (
        expected["reviewer_name"]
        if record["recipe"].get("decision", {}).get("reviewerName") is not None
        else V7_NULL_NAME
    )
    assert (
        boundary.review.review_result,
        boundary.review.reviewer_name,
        boundary.review.review_comment,
    ) == (expected["review_result"], expected_name, expected["review_comment"])
    assert result.status == 1
    assert boundary.review.reviewed_at.microsecond == 678000
    assert result.publish_time > boundary.review.reviewed_at
    assert boundary.events == [
        "find-review",
        "clock",
        "save-review",
        "get-document",
        "clock",
        "save-document",
        "load-content",
        ("publish", "101", boundary.body),
    ]


@pytest.mark.parametrize("body", [False, 0, {"synthetic": True}, STAMP])
async def test_approval_passes_raw_content_to_publisher(body: object) -> None:
    service, boundary, _, _ = setup("approve-defaults")
    boundary.body = body
    await service.approve("201")
    assert boundary.events[-1] == ("publish", "101", body)


@pytest.mark.parametrize(
    "name",
    [
        "approve-document-missing",
        "approve-document-deleted",
        "approve-document-save-failure",
        "approve-mongo-failure",
        "reject-document-missing",
        "reject-document-deleted",
        "reject-document-save-failure",
        "submit-pg-document-failure",
    ],
)
async def test_failed_later_phase_preserves_committed_review(name: str) -> None:
    service, boundary, record, _ = setup(name)
    with pytest.raises(Exception) as caught:
        await invoke(service, record["recipe"])
    assert str(caught.value) == record["result"]["message"]
    assert boundary.review.review_result == record["after"]["reviews"][0]["review_result"]
    assert not any(isinstance(x, tuple) for x in boundary.events)
    if name == "approve-mongo-failure":
        assert boundary.document.status == 1


@pytest.mark.parametrize("name", ["reject-normal", "reject-before-published", "reject-status-9"])
async def test_rejection_trims_js_whitespace_then_drafts_without_content_or_hook(name: str) -> None:
    service, boundary, record, _ = setup(name)
    result = await invoke(service, record["recipe"])
    assert boundary.review.review_comment == record["after"]["reviews"][0]["review_comment"]
    assert result.status == 0 and result.publish_time == STAMP
    assert boundary.events == [
        "find-review",
        "clock",
        "save-review",
        "get-document",
        "save-document",
    ]


async def test_python_cancellation_after_commits_is_not_swallowed_as_mq_failure() -> None:
    service, boundary, _, _ = setup("approve-defaults")
    entered = asyncio.Event()
    hold = asyncio.Event()

    async def held_publish(_document: Document, _content: object = None) -> None:
        entered.set()
        await hold.wait()

    boundary.after_publish = held_publish
    task = asyncio.create_task(service.approve("201"))
    await asyncio.wait_for(entered.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert boundary.review.review_result == 1
    assert boundary.document.status == 1
    assert boundary.events.count("save-review") == boundary.events.count("save-document") == 1
