"""Python cancellation/restart guarantees; not assertions about Node client disconnection."""

import asyncio
import os

import pytest
from sqlalchemy import select

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.service import delete_document
from knowledge_hub.modules.documents.storage_models import DocumentRow, OperationRow
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.integration.documents.test_v6_document_metadata import IDENTITY
from tests.integration.documents.test_v6_document_metadata import (
    metadata_database as metadata_database,
)

pytestmark = pytest.mark.skipif(
    os.getenv("KH_RUN_STORAGE_DB_TESTS") != "1", reason="isolated DB opt-in"
)


async def published(database):
    async with database.sessions.begin() as session:
        row = await session.get(DocumentRow, int(IDENTITY))
        row.status = 1


async def test_v6_document_cancel_during_early_hook_leaves_no_prepared_or_store_write(
    metadata_database,
):
    database, collection, store = metadata_database
    await published(database)
    before = await collection.find_one({"documentId": IDENTITY})
    entered, release, calls = asyncio.Event(), asyncio.Event(), []

    class Publisher:
        async def after_unpublish(self, identity):
            calls.append(identity)
            entered.set()
            await release.wait()

    task = asyncio.create_task(delete_document(IDENTITY, store=store, publisher=Publisher()))
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert calls == [IDENTITY]
    assert await collection.find_one({"documentId": IDENTITY}) == before
    async with database.sessions() as session:
        assert not (await session.get(DocumentRow, int(IDENTITY))).deleted
        assert list(await session.scalars(select(OperationRow))) == []


async def test_v6_document_interrupted_delete_recovers_body_without_replaying_callback(
    metadata_database, monkeypatch
):
    database, collection, store = metadata_database
    await published(database)
    await collection.update_one(
        {"documentId": IDENTITY},
        {"$set": {"content": "Stored body", "contentLength": 11, "contentSummary": "Stored body"}},
    )
    apply = store.writer.mutations.mutations.apply
    calls = []

    class Publisher:
        async def after_unpublish(self, identity):
            calls.append(identity)

    async def interrupted(plan):
        await apply(plan)
        raise asyncio.CancelledError

    monkeypatch.setattr(store.writer.mutations.mutations, "apply", interrupted)
    raw_id = DocumentId("000" + IDENTITY)
    with pytest.raises(asyncio.CancelledError):
        await delete_document(raw_id, store=store, publisher=Publisher())
    assert calls == [raw_id]
    assert (await collection.find_one({"documentId": IDENTITY}))["deleted"]
    restarted = PostgresMongoDocumentStore(database, collection)
    outcome = await restarted.recover_pending()
    assert (outcome.completed, outcome.compensated, outcome.failed) == (0, 1, 0)
    body = await collection.find_one({"documentId": IDENTITY})
    assert body["content"] == "Stored body" and body["version"] == 7 and not body["deleted"]
    async with database.sessions() as session:
        row = (await session.scalars(select(OperationRow))).one()
        assert row.state == "compensated" and body["operationId"] == "rollback:" + row.operation_id
        assert not (await session.get(DocumentRow, int(IDENTITY))).deleted
    second = await restarted.recover_pending()
    assert (second.completed, second.compensated, second.failed) == (0, 0, 0)
    assert calls == [raw_id]
