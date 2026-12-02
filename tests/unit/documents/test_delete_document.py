import asyncio
from datetime import UTC, datetime

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.errors import DocumentNotFound
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.modules.documents.service import delete_document


def metadata():
    return Document(
        id=DocumentId("101"),
        title="Published",
        status=1,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


class DeletingStore:
    deleted = False

    async def soft_delete(self, document_id: DocumentId, *, before_delete=None) -> None:
        if self.deleted or document_id != "101":
            raise DocumentNotFound(document_id)
        if before_delete:
            await before_delete(metadata())
        self.deleted = True


class RecordingPublisher:
    def __init__(self, *, fail: bool = False) -> None:
        self.ids = []
        self.fail = fail

    async def after_unpublish(self, document_id):
        self.ids.append(document_id)
        if self.fail:
            raise RuntimeError("synthetic-publisher-failure")


async def test_delete_returns_legacy_result_and_repeat_raises_not_found() -> None:
    store = DeletingStore()
    publisher = RecordingPublisher()
    result = await delete_document(DocumentId("101"), store=store, publisher=publisher)
    assert result.document_id == "101" and result.deleted is True
    with pytest.raises(DocumentNotFound, match="Document 101 not found"):
        await delete_document(DocumentId("101"), store=store, publisher=publisher)
    assert publisher.ids == ["101"]


async def test_missing_delete_is_not_success() -> None:
    publisher = RecordingPublisher()
    with pytest.raises(DocumentNotFound, match="Document 404 not found"):
        await delete_document(DocumentId("404"), store=DeletingStore(), publisher=publisher)
    assert publisher.ids == []


async def test_mq_failure_keeps_successful_delete() -> None:
    store = DeletingStore()
    publisher = RecordingPublisher(fail=True)
    result = await delete_document(DocumentId("101"), store=store, publisher=publisher)
    assert result.deleted and store.deleted and publisher.ids == ["101"]


async def test_hook_precedes_writes_and_uses_raw_request_id() -> None:
    events = []

    class Store:
        async def soft_delete(self, document_id, *, before_delete=None):
            await before_delete(metadata())
            events.append(("stored", document_id))

    class Publisher:
        async def after_unpublish(self, document_id):
            events.append(("published", document_id))

    result = await delete_document(DocumentId("000101"), store=Store(), publisher=Publisher())
    assert events == [("published", "000101"), ("stored", "000101")]
    assert result.document_id == "000101"


async def test_cancelled_storage_never_delivers_delete() -> None:
    class Store:
        async def soft_delete(self, document_id, *, before_delete=None):
            raise asyncio.CancelledError

    publisher = RecordingPublisher()
    with pytest.raises(asyncio.CancelledError):
        await delete_document(DocumentId("101"), store=Store(), publisher=publisher)
    assert publisher.ids == []


async def test_cancelled_early_delivery_propagates_before_storage_write() -> None:
    class Publisher:
        async def after_unpublish(self, document_id):
            raise asyncio.CancelledError

    store = DeletingStore()
    with pytest.raises(asyncio.CancelledError):
        await delete_document(DocumentId("101"), store=store, publisher=Publisher())
    assert not store.deleted
