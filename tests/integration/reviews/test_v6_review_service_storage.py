"""Replay original review use cases through real Python PG/Mongo adapters."""

import json
import logging
from collections import deque
from copy import deepcopy
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from bson import json_util
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.errors import DocumentNotFound
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.reviews.errors import ReviewNotAllowed, ReviewNotFound
from knowledge_hub.modules.reviews.service import ReviewService
from knowledge_hub.modules.reviews.store import PostgresReviewStore
from tests.integration.reviews.test_v6_review_store import RECORDS, date, seed
from tests.support.storage import Databases

WRITE_CASES = [
    name
    for name, record in RECORDS.items()
    if record["recipe"]["op"] in ("submit", "approve", "reject")
]
STAMP_FIELDS = {"created_at", "updated_at", "publish_time", "reviewed_at"}
ID_FIELDS = {
    "id",
    "document_id",
    "reviewer_id",
    "category_id",
    "team_id",
    "author_id",
    "create_by",
    "update_by",
}
V7_ACTOR = json.loads(Path("tests/fixtures/contracts/v7/actor/observed.json").read_bytes())
V7_NULL_NAME = next(
    case["after"]["reviews"][0]["reviewer_name"]
    for case in V7_ACTOR["observations"]
    if case["recipe"]["name"] == "approve-null-name"
)


def expected_storage_for_version(record: dict[str, Any]) -> dict[str, Any]:
    expected = deepcopy({key: record["after"][key] for key in ("documents", "reviews")})
    recipe = record["recipe"]
    if (
        recipe["op"] in ("approve", "reject")
        and recipe.get("decision", {}).get("reviewerName") is None
    ):
        for review in expected["reviews"]:
            if review["review_result"] is not None:
                # Fixed v7 original removed the old name fallback. Keep the
                # immutable v6 record and all other phase/storage expectations.
                review["reviewer_name"] = V7_NULL_NAME
    return expected


def ejson(value: Any) -> Any:
    return json.loads(json_util.dumps(value, json_options=json_util.RELAXED_JSON_OPTIONS))


def camel(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(word.title() for word in rest)


def database_value(name: str, value: Any) -> Any:
    if value is None:
        return None
    if name in ID_FIELDS:
        return int(value)
    if name in STAMP_FIELDS:
        return date(value).replace(tzinfo=None)
    return value


async def seed_all(databases: Databases, record: dict[str, Any]) -> None:
    await seed(databases, record["before"]["reviews"])
    async with databases.postgres.engine.begin() as connection:
        for row in record["before"]["documents"]:
            columns = list(row)
            await connection.exec_driver_sql(
                f"INSERT INTO kh_document({','.join(columns)}) VALUES ({','.join('$' + str(i + 1) for i in range(len(columns)))})",
                tuple(database_value(name, row[name]) for name in columns),
            )
        if record["recipe"].get("documentSaveFailure"):
            await connection.execute(
                text(
                    "CREATE FUNCTION review_document_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic document save failure'; END $$"
                )
            )
            await connection.execute(
                text(
                    "CREATE TRIGGER review_document_failure BEFORE UPDATE ON kh_document FOR EACH ROW EXECUTE FUNCTION review_document_failure()"
                )
            )
    content = json_util.loads(json.dumps(record["before"]["content"]))
    await databases.collection.insert_many(content)


class Inputs:
    def __init__(self, record: dict[str, Any]) -> None:
        self.record = record
        self.times: deque[datetime] = deque()
        if record["recipe"]["op"] in ("approve", "reject"):
            reviews = record["after"]["reviews"]
            reviewed = date(reviews[0]["reviewed_at"]) if reviews else None
            if reviewed is not None:
                self.times.append(reviewed)
            documents = record["after"]["documents"]
            if record["recipe"]["op"] == "approve" and documents and documents[0]["status"] == 1:
                self.times.append(date(documents[0]["publish_time"]))
        self.fallback = datetime(2024, 2, 3, tzinfo=UTC)

    def now(self) -> datetime:
        return self.times.popleft() if self.times else self.fallback

    def next_id(self) -> DocumentId:
        return DocumentId(self.record["after"]["reviews"][0]["id"])


class Publisher:
    def __init__(self, fail: bool) -> None:
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    async def after_publish(self, document: Document, content: object = None) -> None:
        self.calls.append(
            {
                "kind": "publish",
                "document": {camel(k): ejson(v) for k, v in asdict(document).items()},
                "content": ejson(content),
            }
        )
        if self.fail:
            raise RuntimeError("synthetic MQ rejection")

    async def after_unpublish(self, document_id: DocumentId) -> None:
        self.calls.append({"kind": "unpublish", "id": document_id})
        if self.fail:
            raise RuntimeError("synthetic MQ rejection")


def query_phase(statement: str) -> tuple[str, str] | None:
    operation = statement.lstrip().split(" ", 1)[0].upper()
    if statement.startswith("WITH review_update AS \n(UPDATE kh_document_review"):
        # The local parameter-validation projection remains one logical
        # UPDATE/round trip; retain the original trace's operation assertion.
        return "UPDATE", "review"
    if operation not in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        return None
    table = "review" if "kh_document_review" in statement else "document"
    return operation, table


async def invoke(service: ReviewService, recipe: dict[str, Any]) -> Document:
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


def normalize_database_clock(
    actual: Any, expected: Any, before: Any, window: tuple[datetime, datetime]
) -> None:
    """Normalize only documented new DB timestamps, with real timing assertions first."""
    for actual_row, expected_row in zip(actual["documents"], expected["documents"], strict=True):
        old = before["documents"][0]
        if expected_row["updated_at"] != old["updated_at"]:
            value = date(actual_row["updated_at"])
            assert window[0] <= value <= window[1]
            actual_row["updated_at"] = expected_row["updated_at"]
    for actual_row, expected_row in zip(actual["reviews"], expected["reviews"], strict=True):
        if not before["reviews"]:
            value = date(actual_row["created_at"])
            assert window[0] <= value <= window[1]
            actual_row["created_at"] = expected_row["created_at"]


def assert_outcome(
    expected: dict[str, Any],
    result: Document | None,
    error: Exception | None,
    start: datetime,
    end: datetime,
) -> None:
    if expected["kind"] == "success":
        assert error is None, error
        assert result is not None
        result_wire = {camel(k): ejson(v) for k, v in asdict(result).items()}
        if result_wire["updatedAt"] != expected["value"]["updatedAt"]:
            assert start <= result.updated_at.replace(tzinfo=UTC) <= end
            result_wire["updatedAt"] = expected["value"]["updatedAt"]
        assert result_wire == expected["value"]
        return
    assert error is not None
    if expected["status"] in (400, 404):
        expected_type = (
            (DocumentNotFound, ReviewNotFound) if expected["status"] == 404 else (ReviewNotAllowed,)
        )
        assert isinstance(error, expected_type)
        assert str(error) == expected["message"]
    elif expected["code"]:
        assert isinstance(error, DBAPIError)
        assert error.orig.sqlstate == expected["code"]
    else:
        assert str(error) == expected["message"]


@pytest.mark.parametrize("name", WRITE_CASES)
async def test_original_service_outcomes_real_storage_and_save_order(
    databases: Databases,
    name: str,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    record = RECORDS[name]
    recipe = record["recipe"]
    await seed_all(databases, record)
    documents = PostgresMongoDocumentStore(databases.postgres, databases.collection)
    reads: list[str] = []
    real_load = documents.load_publication_content

    async def load(content_id: str) -> Any:
        reads.append(content_id)
        if recipe.get("mongoFailure"):
            raise RuntimeError("synthetic Mongo read failure")
        return await real_load(content_id)

    monkeypatch.setattr(documents, "load_publication_content", load)
    publisher = Publisher(recipe.get("mqFailure", False))
    inputs = Inputs(record)
    service = ReviewService(
        store=PostgresReviewStore(databases.postgres),
        documents=documents,
        publisher=publisher,
        ids=inputs,
        clock=inputs,
    )
    statements: list[str] = []

    def listener(_c: Any, _u: Any, statement: str, _p: Any, _x: Any, _m: Any) -> None:
        statements.append(statement)

    event.listen(databases.postgres.engine.sync_engine, "before_cursor_execute", listener)
    caplog.set_level(logging.INFO, logger="knowledge_hub.modules.reviews.service")
    start = datetime.now(UTC)
    start = start.replace(microsecond=start.microsecond // 1000 * 1000)
    error: Exception | None = None
    result: Document | None = None
    try:
        result = await invoke(service, recipe)
    except Exception as caught:
        error = caught
    end = datetime.now(UTC)
    event.remove(databases.postgres.engine.sync_engine, "before_cursor_execute", listener)
    assert_outcome(record["result"], result, error, start, end)
    assert [query_phase(q) for q in statements if query_phase(q)] == [
        query_phase(item["query"])
        for item in record["trace"]
        if item["kind"] == "sql" and query_phase(item["query"])
    ]
    assert all("kh_document_operation" not in statement for statement in statements)
    assert len(reads) == sum(item["kind"] == "mongo-read" for item in record["trace"])
    expected_calls = [item for item in record["trace"] if item["kind"] in ("publish", "unpublish")]
    for call, expected_call in zip(publisher.calls, expected_calls, strict=True):
        if call["kind"] == "publish":
            call["document"]["updatedAt"] = expected_call["document"]["updatedAt"]
        assert call == expected_call
    actual_logs = [
        item.getMessage()
        for item in caplog.records
        if item.name == "knowledge_hub.modules.reviews.service"
    ]
    assert actual_logs == [
        item["message"] for item in record["trace"] if item["kind"] in ("log", "warn")
    ]
    actual: dict[str, Any] = {}
    async with databases.postgres.engine.connect() as connection:
        for key, table in [("documents", "kh_document"), ("reviews", "kh_document_review")]:
            rows = (await connection.execute(text(f"SELECT * FROM {table} ORDER BY id"))).mappings()
            actual[key] = [
                {
                    k: str(v) if k in ID_FIELDS and v is not None else ejson(v)
                    for k, v in row.items()
                }
                for row in rows
            ]
    expected_storage = expected_storage_for_version(record)
    normalize_database_clock(actual, expected_storage, record["before"], (start, end))
    assert actual == expected_storage
    assert ejson(await databases.collection.find({}).to_list()) == record["after"]["content"]
