from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.errors import DocumentNotFound
from knowledge_hub.modules.documents.models import (
    Document,
    DocumentDetail,
    DocumentMutation,
    DocumentPage,
    DocumentQuery,
)

NOW = datetime(2026, 1, 1, 0, 0, 0, 123456, tzinfo=UTC)


class MemoryStore:
    def __init__(self) -> None:
        self.documents: dict[DocumentId, DocumentDetail] = {}
        self.query: DocumentQuery | None = None

    async def create(self, draft: DocumentDetail) -> DocumentDetail:
        saved = replace(
            draft, document=replace(draft.document, content_id="0123456789abcdef01234567")
        )
        self.documents[saved.document.id] = saved
        return saved

    async def get(self, document_id: DocumentId) -> DocumentDetail | None:
        return self.documents.get(document_id)

    async def get_metadata(self, document_id: DocumentId) -> Document | None:
        detail = self.documents.get(document_id)
        return detail.document if detail is not None else None

    async def save_metadata(self, current: Document, target: Document) -> Document:
        detail = self.documents[current.id]
        self.documents[current.id] = replace(detail, document=target)
        return target

    async def load_publication_content(self, content_id: str) -> str:
        return next(
            (
                item.content
                for item in self.documents.values()
                if item.document.content_id == content_id
            ),
            "",
        )

    async def page(self, query: DocumentQuery) -> DocumentPage:
        self.query = query
        return DocumentPage(
            items=tuple(d.document for d in self.documents.values()),
            total=len(self.documents),
            page=query.page,
            page_size=query.page_size,
        )

    async def mutate(
        self,
        document_id: DocumentId,
        transform: Callable[[DocumentDetail], DocumentMutation],
        *,
        metadata_check: Callable[[Document], None] | None = None,
        provided_fields: frozenset[str] | None = None,
    ) -> DocumentDetail:
        if document_id not in self.documents:
            raise DocumentNotFound(document_id)
        if metadata_check is not None:
            metadata_check(self.documents[document_id].document)
        saved = transform(self.documents[document_id]).target
        self.documents[document_id] = saved
        return saved

    async def soft_delete(
        self,
        document_id: DocumentId,
        *,
        before_delete: Callable[[Document], Awaitable[None]] | None = None,
    ) -> None:
        if document_id not in self.documents:
            raise DocumentNotFound(document_id)
        if before_delete is not None:
            await before_delete(self.documents[document_id].document)
        del self.documents[document_id]
