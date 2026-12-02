from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from knowledge_hub.core.identifiers import DocumentId


@dataclass(frozen=True, slots=True, kw_only=True)
class ReviewRecord:
    id: str
    document_id: DocumentId
    before_status: int
    created_at: datetime
    reviewer_id: str | None = None
    reviewer_name: str | None = None
    review_result: int | None = None
    review_comment: str | None = None
    reviewed_at: datetime | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ReviewTaskQuery:
    status: str | None = None
    page: int = 1
    page_size: int = 20


@dataclass(frozen=True, slots=True, kw_only=True)
class ReviewPage:
    items: tuple[ReviewRecord, ...]
    total: int
    page: int
    page_size: int


class ReviewStore(Protocol):
    async def find_review(self, review_id: str) -> ReviewRecord | None: ...

    async def find_pending(
        self, document_id: DocumentId, *, latest: bool = False
    ) -> ReviewRecord | None: ...

    async def insert_pending(
        self, review_id: str, document_id: DocumentId, before_status: int
    ) -> ReviewRecord: ...

    async def save_review(
        self,
        current: ReviewRecord,
        target: ReviewRecord,
        *,
        provided_fields: frozenset[str] | None = None,
    ) -> ReviewRecord: ...

    async def page_tasks(self, query: ReviewTaskQuery) -> ReviewPage: ...

    async def count_pending(self) -> int: ...

    async def history(self, document_id: DocumentId) -> tuple[ReviewRecord, ...]: ...
