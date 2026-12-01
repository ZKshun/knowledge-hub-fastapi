from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.models import JsonValue


@dataclass(frozen=True, slots=True, kw_only=True)
class PipelineDocument:
    id: DocumentId
    title: str
    content: JsonValue
    status: int
    summary: str | None = None
    category_id: str | None = None
    author_id: str | None = None
    team_id: str | None = None
    tags: str | None = None
    is_public: bool | None = None
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None
    publish_time: datetime | str | None = None
    created_at: datetime | str | None = None
    updated_at: datetime | str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ChunkInput:
    content: str
    document_id: DocumentId
    document_title: str
    category_id: str | None = None
    author_id: str | None = None
    team_id: str | None = None
    doc_status: int | None = None
    publish_time: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentChunk:
    chunk_id: str
    document_id: DocumentId
    document_title: str
    content: str
    chunk_index: int
    total_chunks: int
    heading: str | None = None
    category_id: str | None = None
    author_id: str | None = None
    team_id: str | None = None
    doc_status: int | None = None
    publish_time: str | None = None
    embedding: list[float] | None = None


class DocumentReader(Protocol):
    async def get_document(self, document_id: DocumentId) -> PipelineDocument | None: ...

    async def list_published_documents(self) -> list[PipelineDocument]: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedEntity:
    name: str
    type: str
    description: str = ""
    aliases: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractedRelation:
    source: str
    target: str
    relation: str
    weight: float = 0.5


@dataclass(frozen=True, slots=True, kw_only=True)
class ExtractionResult:
    entities: list[ExtractedEntity]
    relations: list[ExtractedRelation]


class Extractor(Protocol):
    async def extract(
        self, content: str, heading: str | None, document_title: str
    ) -> ExtractionResult: ...


class GraphBuilder(Protocol):
    async def build_batch(self, docs: Sequence[PipelineDocument]) -> None: ...

    async def delete_for_document(self, document_id: object) -> None: ...


class Chunker(Protocol):
    async def chunk(self, params: ChunkInput) -> list[DocumentChunk]: ...


class Embedder(Protocol):
    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]: ...


class VectorIndex(Protocol):
    async def delete_by_doc_id(self, document_id: DocumentId) -> None: ...

    async def index_chunks(self, chunks: Sequence[DocumentChunk]) -> None: ...


class SearchIndex(Protocol):
    async def index_document(self, document: object) -> None: ...

    async def delete_document(self, document_id: object) -> None: ...
