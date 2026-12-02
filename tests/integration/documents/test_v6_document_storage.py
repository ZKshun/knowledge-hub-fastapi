"""Real v6 workflow replay; explicit v1 compensation expectations remain separate."""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from bson import json_util
from pymongo.errors import OperationFailure
from sqlalchemy import select

from knowledge_hub.core.json_values import encode_json
from knowledge_hub.modules.documents import service, writes
from knowledge_hub.modules.documents.errors import (
    DocumentContentNotFound,
    DocumentNotFound,
    DocumentPublishNotAllowed,
    DocumentWorkflowRejected,
)
from knowledge_hub.modules.documents.models import UpdateDocumentCommand
from knowledge_hub.modules.documents.storage_models import DocumentRow, OperationRow
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher
from tests.integration.documents.test_v6_document_metadata import IDENTITY
from tests.integration.documents.test_v6_document_metadata import (
    metadata_database as metadata_database,
)

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v6/documents/storage.json").read_bytes())
pytestmark = pytest.mark.skipif(
    os.getenv("KH_RUN_STORAGE_DB_TESTS") != "1", reason="isolated DB opt-in"
)


def sql_value(value):
    if isinstance(value, dict) and "$date" in value:
        return datetime.fromisoformat(value["$date"]).replace(tzinfo=None)
    return value


class Collection:
    def __init__(self, collection, state):
        self.collection, self.state = collection, state
        self.codec_options = collection.codec_options

    def with_options(self, **kwargs):
        return Collection(self.collection.with_options(**kwargs), self.state)

    async def find_one(self, *args, **kwargs):
        self.state["calls"].append("mongo.get")
        if self.state["fail_all_reads"]:
            raise OperationFailure("synthetic mongo-get failure")
        return await self.collection.find_one(*args, **kwargs)

    async def update_one(self, *args, **kwargs):
        self.state["calls"].append("mongo.update")
        if self.state["recipe"].get("failure") == "mongo-update":
            raise OperationFailure("synthetic mongo-update failure")
        return await self.collection.update_one(*args, **kwargs)

    async def find_one_and_update(self, *args, **kwargs):
        return await self.collection.find_one_and_update(*args, **kwargs)


async def seed(database, collection, before):
    async with database.sessions.begin() as session:
        row = await session.get(DocumentRow, int(IDENTITY))
        for key, value in before["postgres"].items():
            setattr(row, key, int(value) if key == "id" else sql_value(value))
    await collection.delete_many({})
    await collection.insert_one(json_util.loads(before["mongoEjson"]))


def publisher_for(state):
    class Rabbit:
        async def publish(self, exchange, route, payload):
            state["wire"].append((exchange, route, encode_json(payload)))
            return True

    return DocumentPipelinePublisher(Rabbit())


async def action(recipe, store, publisher):
    common = {"store": store, "publisher": publisher}
    if recipe["operation"] == "update":
        return await service.update_document(
            IDENTITY,
            UpdateDocumentCommand(changes=recipe["dto"]),
            **common,
            clock=SimpleNamespace(now=lambda: datetime.now(UTC)),
            require_approval=recipe.get("approval", True),
        )
    if recipe["operation"] == "remove":
        return await service.delete_document(IDENTITY, **common)
    if recipe["operation"] == "publish":
        return await service.publish_document(
            IDENTITY,
            **common,
            clock=SimpleNamespace(now=lambda: datetime.now(UTC)),
            review=object(),
            require_approval=recipe.get("approval", True),
        )
    function = (
        service.archive_document
        if recipe["operation"] == "archive"
        else service.save_document_as_draft
    )
    return await function(IDENTITY, **common)


def expected_postgres(case):
    expected = dict(case["after"]["postgres"])
    if case["recipe"].get("failure") == "mongo-update":
        # Accepted v1 delete rollback differs from the source PG-first partial delete.
        expected = dict(case["before"]["postgres"])
    return expected


async def assert_postgres(database, case, started, finished):
    async with database.sessions() as session:
        row = await session.get(DocumentRow, int(IDENTITY))
        operations = list(await session.scalars(select(OperationRow)))
    expected = expected_postgres(case)
    for key, value in expected.items():
        actual = getattr(row, key)
        before = case["before"]["postgres"][key]
        if key in {"updated_at", "publish_time"} and value != before and value is not None:
            assert (
                started.replace(tzinfo=None, microsecond=started.microsecond // 1000 * 1000)
                <= actual
                <= finished.replace(tzinfo=None)
            ), (case["recipe"]["id"], key)
        else:
            assert actual == (int(value) if key == "id" else sql_value(value)), key
    if case["recipe"]["operation"] in {"publish", "archive", "saveAsDraft"}:
        assert operations == []
    for operation in operations:
        assert operation.state in {"completed", "compensated"}
    if case["recipe"].get("failure") in {"pg-save", "mongo-update"}:
        assert len(operations) == 1 and operations[0].state == "compensated"
    if case["recipe"]["id"] == "metadata-down-read-fails":
        assert len(operations) == 1 and operations[0].state == "completed"
    return row, operations


async def assert_mongo(collection, case, operations, started, finished):
    actual = await collection.find_one({"documentId": IDENTITY})
    operation_id = actual.pop("operationId", None)
    if operation_id:
        assert any(
            operation_id in {row.operation_id, "rollback:" + row.operation_id} for row in operations
        )
    expected = json_util.loads(case["after"]["mongoEjson"])
    if case["recipe"]["id"] == "content-then-null-title-pg-error":
        # The accepted v1 path keeps/restores the old body on a rejected SQL write.
        expected = json_util.loads(case["before"]["mongoEjson"])
    if actual["updatedAt"] != expected["updatedAt"]:
        if operation_id and operation_id.startswith("rollback:"):
            assert actual["updatedAt"] == json_util.loads(case["before"]["mongoEjson"])["updatedAt"]
        else:
            stamp = actual["updatedAt"].replace(tzinfo=UTC)
            assert (
                started.replace(microsecond=started.microsecond // 1000 * 1000) <= stamp <= finished
            )
        actual["updatedAt"] = expected["updatedAt"]
    assert actual == expected


def assert_wire(state, case, row):
    assert len(state["wire"]) == len(case["wire"])
    for actual, expected in zip(state["wire"], case["wire"], strict=True):
        assert actual[:2] == (expected["exchange"], expected["routingKey"])
        left, right = json.loads(actual[2]), json.loads(bytes.fromhex(expected["bodyHex"]))
        if left["type"] == "INDEX":
            for key, column in [("updatedAt", "updated_at"), ("publishTime", "publish_time")]:
                if case["before"]["postgres"][column] != case["after"]["postgres"][column]:
                    assert datetime.fromisoformat(left["document"][key]).replace(
                        tzinfo=None
                    ) == getattr(row, column).replace(
                        microsecond=getattr(row, column).microsecond // 1000 * 1000
                    )
                    left["document"][key] = right["document"][key]
        assert left == right


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda case: case["recipe"]["id"])
async def test_v6_document_real_storage_and_accepted_recovery(case, metadata_database, monkeypatch):
    database, collection, _ = metadata_database
    await seed(database, collection, case["before"])
    state = {
        "recipe": case["recipe"],
        "calls": [],
        "wire": [],
        "fail_all_reads": case["recipe"]["id"]
        in {"pending-title-before-mongo", "raw-status-before-mongo"},
    }
    store = PostgresMongoDocumentStore(database, Collection(collection, state))
    raw_read = store.load_publication_content

    async def load_publication_content(content_id):
        if state["recipe"].get("failure") == "mongo-get":
            raise OperationFailure("synthetic mongo-get failure")
        return await raw_read(content_id)

    monkeypatch.setattr(store, "load_publication_content", load_publication_content)
    if state["recipe"].get("failure") == "pg-save":

        async def fail_commit(session):
            raise RuntimeError("synthetic pg-save failure")

        monkeypatch.setattr(writes, "commit_business", fail_commit)
    uuids = iter(case["uuids"])
    monkeypatch.setattr(
        "knowledge_hub.workers.document_pipeline.publisher.uuid4", lambda: UUID(next(uuids))
    )
    started = datetime.now(UTC)
    try:
        await action(case["recipe"], store, publisher_for(state))
        status = 200
    except Exception as error:
        status = (
            400
            if isinstance(
                error,
                DocumentWorkflowRejected | DocumentContentNotFound | DocumentPublishNotAllowed,
            )
            else 404
            if isinstance(error, DocumentNotFound)
            else 500
        )
    finished = datetime.now(UTC)
    assert status == case["result"].get("status", 200)
    row, operations = await assert_postgres(database, case, started, finished)
    await assert_mongo(collection, case, operations, started, finished)
    assert_wire(state, case, row)
    if case["recipe"]["operation"] in {"archive", "saveAsDraft"} or state["fail_all_reads"]:
        assert state["calls"] == []
