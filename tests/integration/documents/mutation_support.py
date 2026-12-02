from datetime import UTC, datetime

import pytest

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.models import UpdateDocumentCommand
from knowledge_hub.modules.documents.service import update_document
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.integration.documents.conftest import Databases
from tests.integration.documents.create_support import draft


class UnpublishedPublisher:
    async def after_publish(self, document, content):
        pytest.fail("These original CRUD recovery cases stay drafts")

    async def after_unpublish(self, identity):
        pytest.fail("These original CRUD recovery cases stay drafts")


class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 1, 2, 0, 0, 0, 123456, tzinfo=UTC)


async def seeded(storage: Databases) -> PostgresMongoDocumentStore:
    store = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    await store.create(draft())
    return store


async def change(store: PostgresMongoDocumentStore, changes=None):
    return await update_document(
        DocumentId("101"),
        UpdateDocumentCommand(changes={"content": "new body"} if changes is None else changes),
        store=store,
        clock=FixedClock(),
        publisher=UnpublishedPublisher(),
        require_approval=True,
    )
