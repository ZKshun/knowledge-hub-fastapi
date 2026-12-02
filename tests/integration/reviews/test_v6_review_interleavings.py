import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text

from knowledge_hub.core.clock import SystemClock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.reviews.service import ReviewService
from knowledge_hub.modules.reviews.store import PostgresReviewStore
from tests.integration.reviews.test_v6_review_service_storage import Publisher, seed_all
from tests.integration.reviews.test_v6_review_store import CAPTURE, FIXTURES, seed, wire
from tests.support.storage import Databases

SAVE_RECORDS = json.loads((FIXTURES / "save-boundaries.json").read_text(encoding="utf-8"))[
    "records"
]


class IDs:
    def __init__(self) -> None:
        self.next = 300

    def next_id(self) -> DocumentId:
        self.next += 1
        return DocumentId(str(self.next))


@pytest.mark.parametrize("record", CAPTURE["concurrent"], ids=lambda x: x["recipe"]["name"])
async def test_concurrent_calls_both_cross_pending_read_without_cas(
    databases: Databases, record: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    await seed_all(databases, record)
    store = PostgresReviewStore(databases.postgres)
    mode = record["recipe"]["name"]
    method = "find_pending" if mode == "double-submit" else "find_review"
    real = getattr(store, method)
    gate = asyncio.Barrier(2)

    async def read(*args: Any, **kwargs: Any) -> Any:
        value = await real(*args, **kwargs)
        await gate.wait()
        return value

    monkeypatch.setattr(store, method, read)
    publisher = Publisher(False)
    service = ReviewService(
        store=store,
        documents=PostgresMongoDocumentStore(databases.postgres, databases.collection),
        publisher=publisher,
        ids=IDs(),
        clock=SystemClock(),
    )
    if mode == "double-submit":
        first, second = (
            service.submit_for_review(DocumentId("101")),
            service.submit_for_review(DocumentId("101")),
        )
    else:
        first = service.approve("201")
        second = (
            service.reject("201", "synthetic concurrent rejection")
            if mode == "approve-reject"
            else service.approve("201")
        )
    results = await asyncio.wait_for(asyncio.gather(first, second), timeout=10)
    assert len(results) == 2 and all(item["kind"] == "success" for item in record["results"])
    reviews = await store.history(DocumentId("101"))
    assert len(reviews) == len(record["after"]["reviews"])
    assert len(publisher.calls) == sum(
        item["kind"] in ("publish", "unpublish") for item in record["trace"]
    )
    if mode == "double-submit":
        assert [row.review_result for row in reviews] == [None, None]
        assert [row.before_status for row in reviews] == [0, 0]
    else:
        assert reviews[0].review_result in ({1} if mode == "double-approve" else {1, 2})


@pytest.mark.parametrize("record", SAVE_RECORDS, ids=lambda x: x["name"])
async def test_original_entity_save_reload_boundaries(
    databases: Databases, record: dict[str, Any]
) -> None:
    # Supplement uses native Date JSON rather than EJSON; convert only its date representation.
    before = [
        {
            key: {"$date": value}
            if key in ("created_at", "reviewed_at") and value is not None
            else value
            for key, value in row.items()
        }
        for row in record["before"]
    ]
    await seed(databases, before)
    store = PostgresReviewStore(databases.postgres)
    current = await store.find_review("201")
    assert current is not None
    async with databases.postgres.engine.begin() as connection:
        if record["name"] == "whole-snapshot-overwrite":
            await connection.execute(
                text(
                    "UPDATE kh_document_review SET review_result=2,review_comment='other decision',reviewer_name='concurrent name' WHERE id=201"
                )
            )
        elif record["name"] == "deleted-after-read":
            await connection.execute(text("DELETE FROM kh_document_review WHERE id=201"))
    if record["name"] == "insert-id-collision":
        await store.insert_pending("201", DocumentId("000202"), 1)
    elif record["name"] == "no-op":
        await store.save_review(current, current)
    else:
        await store.save_review(
            current,
            replace(
                current,
                review_result=1,
                reviewed_at=datetime(2024, 2, 3, 4, 5, 6, 789000, tzinfo=UTC),
            ),
        )
    actual = await store.find_review("201")
    assert actual is not None
    source = record["after"][0]
    actual_wire = wire(actual)
    for field in (
        "id",
        "document_id",
        "reviewer_id",
        "reviewer_name",
        "review_result",
        "review_comment",
        "before_status",
        "created_at",
        "reviewed_at",
    ):
        first, *rest = field.split("_")
        value = actual_wire[first + "".join(part.title() for part in rest)]
        if isinstance(value, dict) and "$date" in value:
            value = value["$date"]
        assert value == source[field]
