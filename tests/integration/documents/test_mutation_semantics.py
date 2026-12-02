import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.errors import DocumentContentNotFound, DocumentNotFound
from knowledge_hub.modules.documents.models import DocumentMutation, DocumentQuery
from knowledge_hub.modules.documents.service import delete_document
from knowledge_hub.modules.documents.storage_models import DocumentRow
from tests.integration.documents.conftest import Databases
from tests.integration.documents.mutation_support import change, seeded


class RecordingPublisher:
    def __init__(self) -> None:
        self.ids = []

    async def after_unpublish(self, document_id):
        self.ids.append(document_id)


@pytest.mark.parametrize(
    ("changes", "content", "summary", "version", "word_count"),
    [
        ({}, "知识库 hello world", "知识库 hello world", 1, 5),
        ({"title": "Renamed"}, "知识库 hello world", "知识库 hello world", 1, 5),
        ({"summary": "manual"}, "知识库 hello world", "manual", 1, 5),
        ({"summary": None}, "知识库 hello world", None, 1, 5),
        ({"content": "知识库 hello world"}, "知识库 hello world", "知识库 hello world", 2, 5),
        ({"content": ""}, "", "", 2, 0),
        ({"content": "a 🧠", "summary": "preview"}, "a 🧠", "preview", 2, 2),
        ({"content": "a 🧠", "summary": None}, "a 🧠", "a 🧠", 2, 2),
    ],
)
async def test_patch_preserves_legacy_body_summary_version_and_metadata(
    storage: Databases, changes, content, summary, version, word_count
) -> None:
    store = await seeded(storage)
    result = await change(store, changes)
    raw = await storage.collection.find_one({"documentId": "101"})
    assert raw is not None
    assert (raw["content"], raw["contentSummary"], raw["version"]) == (content, summary, version)
    assert raw["contentLength"] == (4 if content == "a 🧠" else (0 if content == "" else 15))
    assert result.content == content and result.document.word_count == word_count
    assert result.document.summary == changes.get("summary")
    persisted = await store.get(DocumentId("101"))
    assert persisted is not None and persisted.content == content
    assert persisted.document.word_count == word_count
    if not changes or "content" in changes and content == "知识库 hello world":
        assert persisted.document.updated_at.year == 2026
        assert persisted.document.updated_at.day == 1


async def test_soft_delete_retains_original_body_and_version_and_excludes_reads(
    storage: Databases,
) -> None:
    store = await seeded(storage)
    publisher = RecordingPublisher()
    result = await delete_document(DocumentId("101"), store=store, publisher=publisher)
    assert result.document_id == "101" and result.deleted
    raw = await storage.collection.find_one({"documentId": "101"})
    assert raw is not None and raw["deleted"] and raw["content"] == "知识库 hello world"
    assert raw["version"] == 1 and "creationFence" not in raw
    assert await store.get(DocumentId("101")) is None
    assert (await store.page(DocumentQuery())).total == 0
    async with storage.postgres.sessions() as session:
        row = await session.get(DocumentRow, 101)
        assert row is not None and row.deleted
    with pytest.raises(DocumentNotFound):
        await delete_document(DocumentId("101"), store=store, publisher=publisher)
    assert publisher.ids == []
    with pytest.raises(DocumentNotFound):
        await change(store)


async def test_published_delete_delivery_precedes_writes_and_recovery_never_redelivers(
    storage: Databases,
) -> None:
    store = await seeded(storage)
    calls = []

    async with storage.postgres.sessions.begin() as session:
        row = await session.get(DocumentRow, 101)
        row.status = 1

    class Publisher:
        async def after_unpublish(self, document_id):
            calls.append(document_id)
            async with storage.postgres.sessions() as session:
                assert await store.metadata.get(session, document_id) is not None
            assert not (await storage.collection.find_one({"documentId": "101"}))["deleted"]

    # Fixed v6 sends the normal Published cleanup before either store write.
    publisher = Publisher()
    await asyncio.wait_for(
        delete_document(DocumentId("00101"), store=store, publisher=publisher), 5
    )
    assert calls == ["00101"]
    await store.recover_pending()
    assert calls == ["00101"]


async def test_commit_success_response_loss_and_recovery_do_not_redeliver_delete(
    storage: Databases, monkeypatch: pytest.MonkeyPatch
) -> None:
    from knowledge_hub.modules.documents import writes

    store = await seeded(storage)
    publisher = RecordingPublisher()
    async with storage.postgres.sessions.begin() as session:
        row = await session.get(DocumentRow, 101)
        row.status = 1

    async def uncertain_commit(session):
        await session.commit()
        raise RuntimeError("synthetic-response-loss-after-commit")

    monkeypatch.setattr(writes, "commit_business", uncertain_commit)
    with pytest.raises(RuntimeError, match="synthetic-response-loss"):
        await delete_document(DocumentId("101"), store=store, publisher=publisher)
    assert await store.get(DocumentId("101")) is None
    assert publisher.ids == ["101"]
    await store.recover_pending()
    assert publisher.ids == ["101"]


async def test_missing_body_allows_metadata_summary_and_delete_but_not_content(
    storage: Databases,
) -> None:
    store = await seeded(storage)
    await storage.collection.delete_many({})
    with pytest.raises(DocumentContentNotFound, match="Document content .* not found"):
        await change(store)
    assert (await change(store, {"summary": "Only SQL"})).content == ""
    assert (await change(store, {"title": "Only title"})).document.title == "Only title"
    assert await storage.collection.count_documents({}) == 0
    await store.soft_delete(DocumentId("101"))
    assert await store.get(DocumentId("101")) is None


async def test_update_external_bigint_uses_postgres_parser_and_alias_route(
    storage: Databases,
) -> None:
    store = await seeded(storage)
    await store.mutate(
        DocumentId("0x65"),
        lambda current: DocumentMutation(target=current, provided_fields=frozenset()),
    )
    await change(store, {"category_id": "0x10", "team_id": "0o10", "update_by": "0b10"})
    async with storage.postgres.sessions() as session:
        row = await session.scalar(select(DocumentRow).where(DocumentRow.id == 101))
        assert row is not None
        assert (row.category_id, row.team_id, row.update_by) == (16, 8, 2)
    with pytest.raises(DBAPIError):
        await change(store, {"author_id": "１２"})
    assert not await store.journal.has_pending(DocumentId("101"))
