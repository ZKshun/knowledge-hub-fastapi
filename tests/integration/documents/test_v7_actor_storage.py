"""Fixed original actor cases on isolated Python PG/Mongo, with controlled ports."""

import json
import os
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from bson import ObjectId, json_util
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.documents import service, storage_models
from knowledge_hub.modules.documents.errors import DocumentNotFound, DocumentWorkflowRejected
from knowledge_hub.modules.documents.models import (
    CreateDocumentCommand,
    Document,
    DocumentDetail,
    PublishedDocumentDetail,
    UpdateDocumentCommand,
)
from knowledge_hub.modules.documents.router import DocumentServices
from knowledge_hub.modules.documents.storage_models import DocumentRow, OperationRow
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.ingestion.errors import UploadError
from knowledge_hub.modules.ingestion.models import UploadedDocument
from knowledge_hub.modules.ingestion.schemas import UploadParseRequest
from knowledge_hub.modules.ingestion.service import upload_and_create_document
from knowledge_hub.modules.reviews.errors import ReviewNotAllowed
from knowledge_hub.modules.reviews.models import ReviewRecord
from knowledge_hub.modules.reviews.service import ReviewService
from knowledge_hub.modules.reviews.storage_models import ReviewRow
from knowledge_hub.modules.reviews.store import PostgresReviewStore
from tests.support.storage import Databases

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v7/actor/observed.json").read_bytes())
ID_FIELDS = {
    "id",
    "document_id",
    "reviewer_id",
    "author_id",
    "create_by",
    "update_by",
    "category_id",
    "team_id",
}
TIMES = {"created_at", "updated_at", "publish_time", "reviewed_at", "createdAt", "updatedAt"}
pytestmark = pytest.mark.skipif(
    os.getenv("KH_RUN_STORAGE_DB_TESTS") != "1", reason="isolated DB opt-in"
)


def untag(value):
    if value == {"$js": "undefined"}:
        return UNDEFINED
    return value


def snake(name):
    return "".join("_" + c.lower() if c.isupper() else c for c in name)


def timestamp(value):
    return datetime.fromisoformat(value["$date"].replace("Z", "+00:00"))


def sql_value(name, value):
    if value is None:
        return None
    if name in ID_FIELDS:
        return int(value)
    if name in TIMES:
        return timestamp(value).replace(tzinfo=None)
    return value


def tag(value):
    if isinstance(value, datetime):
        return {
            "$date": value.replace(tzinfo=UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        }
    if isinstance(value, dict):
        return {key: tag(item) for key, item in value.items()}
    return value


async def seed(databases, case):
    await databases.migrate()
    async with databases.postgres.engine.begin() as connection:
        for table, rows in [
            ("kh_document", case["before"]["postgres"]),
            ("kh_document_review", case["before"]["reviews"]),
        ]:
            for row in rows:
                await connection.execute(
                    text(
                        f"INSERT INTO {table} ({','.join(row)}) VALUES ({','.join(':' + key for key in row)})"
                    ),
                    {key: sql_value(key, value) for key, value in row.items()},
                )
    content = json_util.loads(case["before"]["mongoEjson"])
    if content:
        await databases.collection.insert_many(content)


class Inputs:
    def __init__(self, case):
        self.case = case

    def next_id(self):
        return DocumentId(
            next(entry[2]["id"] for entry in self.case["trace"] if entry[0] == "pg.create")
        )

    def now(self):
        return datetime.now(UTC)


class Publisher:
    def __init__(self, recipe):
        self.recipe, self.calls = recipe, []

    async def after_publish(self, document, content=None):
        self.calls.append(("publisher.index", document, content))
        if self.recipe.get("failure") == "publisher":
            raise RuntimeError("synthetic actor publisher failure")

    async def after_unpublish(self, identity):
        self.calls.append(("publisher.delete", identity))


async def snapshot(databases):
    result = {}
    async with databases.postgres.sessions() as session:
        for key, model in [("postgres", DocumentRow), ("reviews", ReviewRow)]:
            rows = list(await session.scalars(select(model).order_by(model.id)))
            result[key] = [
                {
                    column.name: tag(
                        str(getattr(row, column.name))
                        if column.name in ID_FIELDS and getattr(row, column.name) is not None
                        else getattr(row, column.name)
                    )
                    for column in model.__table__.columns
                }
                for row in rows
            ]
        operations = list(await session.scalars(select(OperationRow)))
    result["content"] = await databases.collection.find({}).sort("_id", 1).to_list()
    return result, operations


def normalize_rows(actual, expected, before, window):
    assert len(actual) == len(expected)
    for left, right in zip(actual, expected, strict=True):
        old = next((row for row in before if row["id"] == right["id"]), {})
        for key in TIMES & right.keys():
            if right[key] is not None and right[key] != old.get(key):
                stamp = timestamp(left[key])
                assert window[0] <= stamp <= window[1], (key, stamp, window)
                left[key] = right[key]
        assert left == right


def install_faults(recipe, databases, documents, reviews, monkeypatch):
    if recipe.get("failure") == "mongo-get":

        async def fail_load(content_id):
            raise RuntimeError("synthetic actor mongo-get failure")

        monkeypatch.setattr(documents, "load_publication_content", fail_load)
    if recipe.get("failure") == "pg-document-save":

        async def fail_save(current, target):
            raise RuntimeError("synthetic actor pg-document-save failure")

        monkeypatch.setattr(documents, "save_metadata", fail_save)
    if recipe.get("concurrentReviewer"):
        actual_save = reviews.save_review

        async def concurrent_save(current, target, **kwargs):
            async with databases.postgres.engine.begin() as connection:
                await connection.execute(
                    text(
                        "UPDATE kh_document_review SET reviewer_id=9007199254741371, reviewer_name='Concurrent reviewer'"
                    )
                )
            return await actual_save(current, target, **kwargs)

        monkeypatch.setattr(reviews, "save_review", concurrent_save)


async def upload(recipe, documents, publisher, inputs, review, actor):
    class Parser:
        async def parse(self, file):
            if recipe.get("failure") == "parser":
                raise RuntimeError("synthetic actor parser failure")
            return "Parsed actor body"

    class Storage:
        def is_enabled(self):
            return True

        async def upload_bytes(self, *args, **kwargs):
            if recipe.get("failure") == "storage":
                raise RuntimeError("synthetic actor storage failure")
            return "http://synthetic.invalid/actor.txt"

    return await upload_and_create_document(
        UploadedDocument("actor.txt", b"Synthetic file input", "text/plain"),
        UploadParseRequest(**recipe.get("dto", {})),
        parser=Parser(),
        storage=Storage(),
        documents=DocumentServices(
            store=documents,
            publisher=publisher,
            clock=inputs,
            ids=inputs,
            review=review,
            require_approval=recipe["approval"],
        ),
        actor=actor,
    )


async def invoke(case, databases, monkeypatch):
    recipe, inputs = case["recipe"], Inputs(case)
    documents = PostgresMongoDocumentStore(databases.postgres, databases.collection)
    reviews, publisher = PostgresReviewStore(databases.postgres), Publisher(recipe)
    install_faults(recipe, databases, documents, reviews, monkeypatch)
    review = ReviewService(
        store=reviews, documents=documents, publisher=publisher, ids=inputs, clock=inputs
    )
    dto = {
        snake(key): untag(value)
        for key, value in recipe.get("dto", {}).items()
        if untag(value) is not UNDEFINED
    }
    raw_actor = recipe.get("actor")
    actor = (
        SimpleNamespace(user_id=raw_actor.get("userId"))
        if isinstance(raw_actor, dict) and "$js" not in raw_actor
        else None
    )
    common = dict(
        store=documents,
        publisher=publisher,
        clock=inputs,
        require_approval=recipe["approval"],
        actor=actor,
    )
    operation = recipe["operation"]
    identity = DocumentId(recipe.get("documentId", "9007199254741037"))
    if operation == "create":
        result = await service.create_document(
            CreateDocumentCommand(
                title="Created actor document", content="Created actor body", **dto
            ),
            ids=inputs,
            **common,
        )
    elif operation == "update":
        result = await service.update_document(
            identity, UpdateDocumentCommand(changes=dto), **common
        )
    elif operation == "upload":
        result = await upload(recipe, documents, publisher, inputs, review, actor)
    elif operation == "approve":
        args = [untag(value) for value in recipe["args"]]
        result = await review.approve(
            "9007199254742037", *args, **({"review_comment": " Comment "} if args else {})
        )
    else:
        result = await review.reject(
            "9007199254742037",
            recipe.get("comment", " Comment "),
            *[untag(value) for value in recipe["args"]],
        )
    return result, publisher


def assert_result(expected, result, error, window):
    if expected["kind"] == "success":
        assert error is None, error
        assert result is not None
        assert_success_result(expected["value"], result, window)
    else:
        assert error is not None
        if expected["status"] == 400:
            assert isinstance(error, DocumentWorkflowRejected | ReviewNotAllowed | UploadError)
            assert str(error) == expected["message"]
        elif expected["status"] == 404:
            assert isinstance(error, DocumentNotFound)
            assert str(error) == expected["message"]
        elif expected["name"] == "QueryFailedError":
            assert isinstance(error, DBAPIError)
            assert error.orig.sqlstate == "22P02"
        else:
            assert str(error) == expected["message"]


def assert_success_result(expected, result, window):
    if isinstance(result, DocumentDetail | PublishedDocumentDetail):
        document, content = result.document, {"content": result.content}
    elif isinstance(result, Document):
        document, content = result, {}
    else:
        assert result.model_dump(mode="json", by_alias=True) == expected
        return
    actual = {
        name.split("_")[0] + "".join(part.title() for part in name.split("_")[1:]): tag(value)
        for name, value in asdict(document).items()
    } | content
    for name in ("createdAt", "updatedAt", "publishTime"):
        if actual[name] is not None and actual[name] != expected[name]:
            assert window[0] <= timestamp(actual[name]) <= window[1]
            actual[name] = expected[name]
    assert actual == expected


def assert_content(case, actual, operations, start, end):
    wanted = json_util.loads(case["after"]["mongoEjson"])
    if case["recipe"]["name"] == "update-content-before-invalid-audit-pg-error":
        # Accepted v1 journal/CAS compensation, explicitly retained in v7 map.
        wanted = json_util.loads(case["before"]["mongoEjson"])
    if not wanted and actual and case["recipe"]["operation"] in {"create", "upload"}:
        assert len(actual) == 1 and len(operations) == 1
        assert operations[0].state == "compensated"
        assert actual[0]["deleted"] is True and actual[0]["content"] == ""
        assert actual[0]["documentId"] == str(operations[0].document_id)
        assert actual[0]["operationId"] == operations[0].operation_id
    else:
        assert len(actual) == len(wanted)
        for left, right in zip(actual, wanted, strict=True):
            operation_id = left.pop("operationId", None)
            if operation_id is not None:
                assert any(
                    operation_id in {row.operation_id, "rollback:" + row.operation_id}
                    for row in operations
                )
                UUID(operation_id.removeprefix("rollback:"))
            old = next(
                (
                    row
                    for row in json_util.loads(case["before"]["mongoEjson"])
                    if row["_id"] == right["_id"]
                ),
                {},
            )
            for key in ("createdAt", "updatedAt"):
                if right.get(key) != old.get(key):
                    assert start <= left[key].replace(tzinfo=UTC) <= end
                    left[key] = right[key]
                else:
                    # EJSON parser uses naive UTC; the real test client has tz_aware.
                    left[key] = left[key].replace(tzinfo=None)
            assert left == right


def assert_publisher(case, publisher):
    expected_calls = [entry for entry in case["trace"] if entry[0].startswith("publisher.")]
    assert len(publisher.calls) == len(expected_calls)
    for actual_call, expected_call in zip(publisher.calls, expected_calls, strict=True):
        assert actual_call[0] == expected_call[0]
        assert actual_call[1].id == expected_call[1]["id"]
        assert actual_call[2] == expected_call[2]
        for name in ("author_id", "create_by", "update_by"):
            expected_name = name.split("_")[0] + "".join(
                part.title() for part in name.split("_")[1:]
            )
            value = getattr(actual_call[1], name)
            assert (str(value) if value is not None else None) == expected_call[1][expected_name]


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda case: case["recipe"]["name"])
async def test_original_actor_real_pg_mongo(case, databases: Databases, monkeypatch):
    await seed(databases, case)
    generated = next(
        (entry[2]["contentId"] for entry in case["trace"] if entry[0] == "pg.create"), None
    )
    if generated is not None:
        monkeypatch.setattr(
            storage_models, "ObjectId", lambda *args: ObjectId(args[0] if args else generated)
        )
    start = datetime.now(UTC).replace(microsecond=0)
    result = error = publisher = None
    try:
        result, publisher = await invoke(case, databases, monkeypatch)
    except Exception as exception:
        error = exception
    end = datetime.now(UTC)
    assert_result(case["result"], result, error, (start, end))
    state, operations = await snapshot(databases)
    for key in ("postgres", "reviews"):
        normalize_rows(state[key], case["after"][key], case["before"][key], (start, end))
    assert_content(case, state["content"], operations, start, end)
    assert all(row.state in {"completed", "compensated"} for row in operations)
    if case["recipe"]["operation"] in {"approve", "reject"}:
        assert operations == []
    if publisher is not None:
        assert_publisher(case, publisher)


@pytest.mark.parametrize("decision", ["approve", "reject"])
async def test_undefined_save_mask_also_applies_to_deleted_row_insert(
    databases: Databases, decision: str
):
    # Source supplement: TypeORM save re-inserts a missing row (existing v6
    # save-boundaries R), and its insert map also omits undefined columns.
    # This combines those proven SDK rules without claiming a new original run.
    case = next(
        row for row in ORIGINAL["observations"] if row["recipe"]["name"] == decision + "-undefined"
    )
    await seed(databases, case)
    store = PostgresReviewStore(databases.postgres)
    current = await store.find_review("9007199254742037")
    assert isinstance(current, ReviewRecord)
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(text("DELETE FROM kh_document_review WHERE id=9007199254742037"))
    target = replace(current, review_result=1 if decision == "approve" else 2)
    await store.save_review(
        current,
        target,
        provided_fields=frozenset(asdict(target)) - {"reviewer_id", "reviewer_name"},
    )
    saved = await store.find_review(current.id)
    assert saved == replace(target, reviewer_id=None, reviewer_name=None)


def number_observation(number):
    evidence = json.loads(
        Path("tests/fixtures/contracts/v7/actor/number/observed.json").read_bytes()
    )
    return next(
        row for row in evidence["observations"] if row["recipe"]["actor"]["userId"] == number
    )


@pytest.mark.parametrize("number", [1, 1.5])
async def test_truthy_number_actor_preserves_raw_result_and_pg_binding(
    databases: Databases, monkeypatch, number
):
    # Source has real PG but a controlled Mongo reader; Python additionally
    # checks the seeded real Mongo record remains byte/type equivalent.
    source = number_observation(number)
    row = source["before"][0]
    body = {
        "_id": ObjectId(row["content_id"]),
        "documentId": row["id"],
        "content": "Synthetic body",
        "contentLength": 14,
        "contentSummary": "Synthetic body",
        "version": 7,
        "deleted": False,
        "createdAt": timestamp(row["created_at"]),
        "updatedAt": timestamp(row["updated_at"]),
    }
    case = {
        "recipe": {**source["recipe"], "documentId": row["id"], "approval": True},
        "before": {
            "postgres": source["before"],
            "reviews": [],
            "mongoEjson": json_util.dumps([body]),
        },
    }
    await seed(databases, case)
    before_mongo = await databases.collection.find({}).to_list()
    start = datetime.now(UTC).replace(microsecond=0)
    result = error = None
    try:
        result, publisher = await invoke(case, databases, monkeypatch)
        assert publisher.calls == []
    except Exception as exception:
        error = exception
    end = datetime.now(UTC)
    assert_result(source["result"], result, error, (start, end))
    actual, operations = await snapshot(databases)
    normalize_rows(actual["postgres"], source["after"], source["before"], (start, end))
    assert actual["content"] == before_mongo
    assert len(operations) == 1
    assert operations[0].state == ("completed" if error is None else "compensated")
