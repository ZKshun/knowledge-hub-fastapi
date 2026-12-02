import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from types import MappingProxyType
from typing import Protocol

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.json_values import JsonValue as JsonValue
from knowledge_hub.core.text import JS_WHITESPACE as _JS_WHITESPACE
from knowledge_hub.modules.documents.errors import InvalidDocumentChange


class DocumentStatus(IntEnum):
    DRAFT = 0
    PUBLISHED = 1
    ARCHIVED = 2
    PENDING_REVIEW = 3


@dataclass(frozen=True, slots=True, kw_only=True)
class Document:
    id: DocumentId
    title: str
    created_at: datetime
    updated_at: datetime
    content_id: str | None = None
    summary: str | None = None
    category_id: str | None = None
    team_id: str | None = None
    author_id: str | None = None
    cover_image: str | None = None
    tags: str | None = None
    status: int = DocumentStatus.DRAFT
    remark: str | None = None
    view_count: int = 0
    like_count: int = 0
    comment_count: int = 0
    favourite_count: int = 0
    word_count: int = 0
    publish_time: datetime | None = None
    is_public: bool = False
    create_by: str | None = None
    update_by: str | None = None
    deleted: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentDetail:
    document: Document
    content: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PublishedDocumentDetail:
    document: Document
    content: JsonValue


class DocumentPipelinePublisher(Protocol):
    async def after_publish(self, document: Document, content: object = None) -> None: ...

    async def after_unpublish(self, document_id: DocumentId) -> None: ...


class DocumentMetadataStore(Protocol):
    """Separate original metadata saves from subsequent publication content reads."""

    async def get_metadata(self, document_id: DocumentId) -> Document | None: ...

    async def save_metadata(self, current: Document, target: Document) -> Document: ...

    async def load_publication_content(self, content_id: str) -> JsonValue: ...


class ReviewSubmitter(Protocol):
    async def submit_for_review(self, document_id: DocumentId) -> Document: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentPage:
    items: tuple[Document, ...]
    total: int
    page: int
    page_size: int


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteDocumentResult:
    document_id: DocumentId
    deleted: bool


type DocumentFieldValue = str | int | bool | None

_UPDATE_FIELDS = frozenset(
    {
        "title",
        "content",
        "summary",
        "category_id",
        "team_id",
        "author_id",
        "cover_image",
        "tags",
        "status",
        "remark",
        "is_public",
        "update_by",
    }
)


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateDocumentCommand:
    title: str
    content: str
    summary: str | None = None
    category_id: str | None = None
    team_id: str | None = None
    author_id: str | None = None
    cover_image: str | None = None
    tags: str | None = None
    status: int | str | None = None
    remark: str | None = None
    is_public: bool | None = None
    create_by: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateDocumentCommand:
    changes: Mapping[str, DocumentFieldValue]

    def __post_init__(self) -> None:
        unknown = self.changes.keys() - _UPDATE_FIELDS
        if unknown:
            raise InvalidDocumentChange(
                f"Unsupported document fields: {', '.join(sorted(unknown))}"
            )
        if any(not isinstance(value, (str, int, type(None))) for value in self.changes.values()):
            raise InvalidDocumentChange("Document changes must contain scalar values")
        object.__setattr__(self, "changes", MappingProxyType(dict(self.changes)))


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentMutation:
    target: DocumentDetail
    provided_fields: frozenset[str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "provided_fields", frozenset(self.provided_fields))


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentQuery:
    title: str | None = None
    category_id: str | None = None
    team_id: str | None = None
    author_id: str | None = None
    status: int | None = None
    page: int = 1
    page_size: int = 20

    def __post_init__(self) -> None:
        if type(self.page) is not int or self.page < 1:
            raise ValueError("page must be an integer >= 1")
        if type(self.page_size) is not int or not 1 <= self.page_size <= 100:
            raise ValueError("page_size must be an integer between 1 and 100")
        if self.status is not None and type(self.status) is not int:
            raise ValueError("status must be an integer")


_WHITESPACE_RUN = re.compile(f"[{_JS_WHITESPACE}]+")
_CJK = re.compile("[\u4e00-\u9fff]")


def count_words(content: str) -> int:
    trimmed = content.strip(_JS_WHITESPACE)
    remaining = _CJK.sub(" ", trimmed).strip(_JS_WHITESPACE)
    tokens = [token for token in _WHITESPACE_RUN.split(remaining) if token]
    return len(_CJK.findall(trimmed)) + len(tokens)


def build_content_summary(content: str, max_length: int = 200) -> str:
    if type(max_length) is not int or max_length < 0:
        raise ValueError("max_length must be a nonnegative integer")
    trimmed = _WHITESPACE_RUN.sub(" ", content.strip(_JS_WHITESPACE))
    encoded = trimmed.encode("utf-16-le", errors="surrogatepass")
    if len(encoded) <= max_length * 2:
        return trimmed
    # JS slice may leave an unpaired surrogate; BSON/HTTP adapters own its encoding.
    return encoded[: max_length * 2].decode("utf-16-le", errors="surrogatepass") + "..."


class DocumentStore(DocumentMetadataStore, Protocol):
    """Storage boundary; mutate must read and transform under the same document lock."""

    async def get(self, document_id: DocumentId) -> DocumentDetail | None: ...

    async def page(self, query: DocumentQuery) -> DocumentPage: ...

    async def create(self, draft: DocumentDetail) -> DocumentDetail: ...

    async def mutate(
        self,
        document_id: DocumentId,
        transform: Callable[[DocumentDetail], DocumentMutation],
        *,
        metadata_check: Callable[[Document], None] | None = None,
        provided_fields: frozenset[str] | None = None,
    ) -> DocumentDetail: ...

    async def soft_delete(
        self,
        document_id: DocumentId,
        *,
        before_delete: Callable[[Document], Awaitable[None]] | None = None,
    ) -> None: ...

    async def publish(
        self, document_id: DocumentId, transform: Callable[[Document], Document]
    ) -> PublishedDocumentDetail: ...
