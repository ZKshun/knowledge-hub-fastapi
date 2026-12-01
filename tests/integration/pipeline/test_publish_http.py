from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import event

from knowledge_hub.app.error_handlers import register_error_handlers
from knowledge_hub.app.responses import LegacyJSONResponse
from knowledge_hub.app.safe_errors import SafeExceptionMiddleware
from knowledge_hub.app.transport import LegacyTransportMiddleware
from knowledge_hub.core.clock import SystemClock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.modules.documents.router import router
from knowledge_hub.modules.documents.storage_models import OperationRecord
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.support.storage import Databases
from tests.support.v3_publish_replay import LABELS, check_result, observation, seed, snapshot


class RecordingPublisher:
    def __init__(self, *, fail: bool = False) -> None:
        self.ids: list[DocumentId] = []
        self.deleted_ids: list[DocumentId] = []
        self.details: list[tuple[Document, object]] = []
        self.fail = fail

    async def after_publish(self, document: Document, content: object = None) -> None:
        self.ids.append(document.id)
        self.details.append((document, content))
        if self.fail:
            raise RuntimeError("synthetic-publisher-failure")

    async def after_unpublish(self, document_id: DocumentId) -> None:
        self.deleted_ids.append(document_id)
        if self.fail:
            raise RuntimeError("synthetic-publisher-failure")


def publish_app(storage: Databases, publisher: RecordingPublisher) -> FastAPI:
    app = FastAPI(default_response_class=LegacyJSONResponse, redirect_slashes=False)
    register_error_handlers(app)
    app.include_router(router)
    app.add_middleware(LegacyTransportMiddleware)
    app.add_middleware(SafeExceptionMiddleware)
    app.state.document_services = SimpleNamespace(
        store=PostgresMongoDocumentStore(storage.postgres, storage.collection),
        clock=SystemClock(),
        ids=None,
        publisher=publisher,
    )
    return app


@pytest.mark.parametrize("label", LABELS)
async def test_publish_matches_original_http_and_two_database_outcome(
    storage: Databases, label: str
) -> None:
    record, expected = observation(label)
    await seed(storage, record)
    publisher = RecordingPublisher()
    app = publish_app(storage, publisher)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://python.test"
    ) as client:
        started = datetime.now(UTC)
        response = await client.request(
            record["request"]["method"],
            record["request"]["path"],
            content=record["recipe"].get("body_utf8", "").encode(),
            headers=record["recipe"].get("headers", {}),
        )
        ended = datetime.now(UTC)
    assert response.status_code == record["response"]["status"]
    check_result(record, expected, response.json(), await snapshot(storage, record), started, ended)
    assert publisher.ids == ([record["document_id"]] if response.status_code == 200 else [])


async def test_publisher_failure_does_not_undo_committed_publication(storage: Databases) -> None:
    record, expected = observation("draft-1")
    await seed(storage, record)
    publisher = RecordingPublisher(fail=True)
    app = publish_app(storage, publisher)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://python.test"
    ) as client:
        started = datetime.now(UTC)
        response = await client.put(record["request"]["path"])
        ended = datetime.now(UTC)
    assert response.status_code == 200
    check_result(record, expected, response.json(), await snapshot(storage, record), started, ended)
    assert publisher.ids == [record["document_id"]]


@pytest.mark.parametrize("label", ["draft-1", "postgres-save-error-1"])
async def test_publication_commits_before_mongo_without_post_commit_sql_reload(
    storage: Databases, label: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    record, _ = observation(label)
    await seed(storage, record)
    publisher = RecordingPublisher()
    app = publish_app(storage, publisher)
    trace = []
    store = app.state.document_services.store
    collection = store.contents.collection
    find = type(collection).find_one

    async def find_one(target, *args, **kwargs):
        # Publish derives a Date-preserving codec view of this same collection.
        if target.full_name == collection.full_name:
            trace.append("mongo")
        return await find(target, *args, **kwargs)

    async def after_publish(document, content=None):
        trace.append("publisher")

    def sql_execute(connection, cursor, statement, parameters, context, executemany):
        trace.append(statement.split(None, 1)[0].lower())

    def commit(connection):
        trace.append("commit")

    monkeypatch.setattr(type(collection), "find_one", find_one)
    monkeypatch.setattr(publisher, "after_publish", after_publish)
    engine = storage.postgres.engine.sync_engine
    event.listen(engine, "before_cursor_execute", sql_execute)
    event.listen(engine, "commit", commit)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://python.test"
        ) as client:
            response = await client.put(record["request"]["path"])
    finally:
        event.remove(engine, "before_cursor_execute", sql_execute)
        event.remove(engine, "commit", commit)
    assert response.status_code == record["response"]["status"]
    assert trace == (
        ["select", "select", "update", "commit", "mongo", "publisher"]
        if label == "draft-1"
        else ["select", "select", "update"]
    )


async def test_publication_does_not_consult_v1_recovery_journal(storage: Databases) -> None:
    record, expected = observation("draft-1")
    await seed(storage, record)
    publisher = RecordingPublisher()
    app = publish_app(storage, publisher)
    store = app.state.document_services.store
    now = datetime.now(UTC)
    operation = OperationRecord(
        operation_id=str(uuid4()),
        document_id=DocumentId(record["document_id"]),
        operation_type="update",
        state="compensation_pending",
        expected_version=7,
        snapshot={},
        last_error="synthetic-existing-v1-operation",
        created_at=now,
        updated_at=now,
    )
    async with storage.postgres.sessions.begin() as session:
        from dataclasses import asdict

        from knowledge_hub.modules.documents.storage_models import OperationRow

        values = asdict(operation)
        values["document_id"] = int(operation.document_id)
        session.add(OperationRow(**values))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://python.test"
    ) as client:
        started = datetime.now(UTC)
        response = await client.put(record["request"]["path"])
        ended = datetime.now(UTC)
    assert response.status_code == 200
    check_result(record, expected, response.json(), await snapshot(storage, record), started, ended)
    assert await store.journal.get(operation.operation_id) == operation
    assert publisher.ids == [record["document_id"]]


async def test_create_patch_get_stay_silent_and_delete_delivers_cleanup(storage: Databases) -> None:
    publisher = RecordingPublisher()
    app = publish_app(storage, publisher)
    app.state.document_services.ids = SimpleNamespace(
        next_id=lambda: DocumentId("9007199254740993")
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://python.test"
    ) as client:
        created = await client.post(
            "/documents",
            json={"title": "Synthetic published create", "content": "Synthetic text", "status": 1},
        )
        assert created.status_code == 201
        assert created.json()["status"] == 1
        assert publisher.ids == []
        path = "/documents/" + created.json()["id"]
        patched = await client.patch(path, json={"status": 1, "title": "Synthetic PATCH"})
        assert patched.status_code == 200
        detail = await client.get(path)
        assert detail.status_code == 200
        assert detail.json()["content"] == "Synthetic text"
        assert publisher.ids == []
        assert publisher.deleted_ids == []
        deleted = await client.delete(path)
        assert deleted.status_code == 200
        assert publisher.ids == []
        assert publisher.deleted_ids == [created.json()["id"]]


async def test_publish_delivers_saved_metadata_and_raw_bson_before_http_json(
    storage: Databases,
) -> None:
    from bson import Code, ObjectId

    record, _ = observation("draft-1")
    await seed(storage, record)
    raw_content = Code("", {"n": 1})
    await storage.collection.update_one(
        {"_id": ObjectId(record["mongo_id"])}, {"$set": {"content": raw_content}}
    )
    publisher = RecordingPublisher()
    app = publish_app(storage, publisher)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://python.test"
    ) as client:
        response = await client.put(record["request"]["path"])
    assert response.status_code == 200
    assert len(publisher.details) == 1
    document, content = publisher.details[0]
    assert document.id == response.json()["id"]
    assert document.status == response.json()["status"] == 1
    assert document.title == response.json()["title"]
    assert isinstance(content, Code) and content == raw_content
    assert response.json()["content"] == {"code": "", "scope": {"n": 1}}
