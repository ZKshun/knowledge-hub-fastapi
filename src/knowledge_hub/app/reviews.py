"""Bind reviews to the existing document resources and explicit injected stores."""

from typing import Never

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.modules.documents.models import DocumentPipelinePublisher, DocumentStore
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.reviews.models import (
    ReviewPage,
    ReviewRecord,
    ReviewStore,
    ReviewTaskQuery,
)
from knowledge_hub.modules.reviews.service import ReviewService
from knowledge_hub.modules.reviews.store import PostgresReviewStore


def _not_configured() -> Never:
    raise RuntimeError("Review store is not configured for the injected document store")


class UnconfiguredReviewStore:
    async def find_review(self, review_id: str) -> ReviewRecord | None:
        return _not_configured()

    async def find_pending(
        self, document_id: DocumentId, *, latest: bool = False
    ) -> ReviewRecord | None:
        return _not_configured()

    async def insert_pending(
        self, review_id: str, document_id: DocumentId, before_status: int
    ) -> ReviewRecord:
        return _not_configured()

    async def save_review(
        self,
        current: ReviewRecord,
        target: ReviewRecord,
        *,
        provided_fields: frozenset[str] | None = None,
    ) -> ReviewRecord:
        return _not_configured()

    async def page_tasks(self, query: ReviewTaskQuery) -> ReviewPage:
        return _not_configured()

    async def count_pending(self) -> int:
        return _not_configured()

    async def history(self, document_id: DocumentId) -> tuple[ReviewRecord, ...]:
        return _not_configured()


def build_review_service(
    *,
    documents: DocumentStore,
    store: ReviewStore | None,
    publisher: DocumentPipelinePublisher,
    ids: IdGenerator,
    clock: Clock,
) -> ReviewService:
    if store is None:
        store = (
            PostgresReviewStore(documents.postgres)
            if isinstance(documents, PostgresMongoDocumentStore)
            else UnconfiguredReviewStore()
        )
    return ReviewService(
        store=store, documents=documents, publisher=publisher, ids=ids, clock=clock
    )
