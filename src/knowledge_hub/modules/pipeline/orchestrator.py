"""Source v3 load-all-then-index ordering and its per-document failure boundary."""

import logging
import math
from dataclasses import replace
from datetime import UTC, datetime
from typing import cast

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.pipeline.models import (
    Chunker,
    ChunkInput,
    DocumentReader,
    Embedder,
    PipelineDocument,
    VectorIndex,
)

logger = logging.getLogger(__name__)


def _truthy(value: object) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    if isinstance(value, str | int | float):
        return bool(value)
    return True


def _ids_length(value: object) -> object:
    if isinstance(value, str | list):
        return len(value)
    if isinstance(value, dict):
        return value.get("length")
    return None


def _iso_date(value: datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class PipelineOrchestrator:
    def __init__(
        self,
        reader: DocumentReader,
        chunker: Chunker,
        embedder: Embedder,
        vector_index: VectorIndex,
    ) -> None:
        self._reader = reader
        self._chunker = chunker
        self._embedder = embedder
        self._vector_index = vector_index

    async def handle_rag_reindex(self, message_type: object, document_ids: object = None) -> None:
        if message_type != "BY_DOC_IDS" or not _truthy(_ids_length(document_ids)):
            logger.warning("Unsupported or empty RAG message")
            return
        if not isinstance(document_ids, str | list):
            raise TypeError("ids is not iterable")
        documents = []
        # A load error escapes the whole delivery; no earlier document was indexed yet.
        for document_id in document_ids:
            document = await self._reader.get_document(cast(DocumentId, document_id))
            if document is not None:
                documents.append(document)
        for document in documents:
            try:
                await self._reindex_one(document)
            except Exception as error:
                logger.error("RAG indexing failed document_id=%s: %s", document.id, error)

    async def _reindex_one(self, document: PipelineDocument) -> None:
        if document.content is None:
            return
        # BSON Code subclasses str in Python but is an object without trim in JS.
        if type(document.content) is not str:
            raise TypeError("doc.content?.trim is not a function")
        if not javascript_trim(document.content):
            logger.warning("Empty document content, skipping RAG document_id=%s", document.id)
            return
        await self._vector_index.delete_by_doc_id(document.id)
        chunks = await self._chunker.chunk(
            ChunkInput(
                content=document.content,
                document_id=document.id,
                document_title=document.title,
                category_id=document.category_id,
                author_id=document.author_id,
                team_id=document.team_id,
                doc_status=document.status,
                publish_time=_iso_date(document.publish_time),
            )
        )
        if not chunks:
            return
        embeddings = await self._embedder.embed_batch([chunk.content for chunk in chunks])
        indexed = [
            replace(chunk, embedding=embeddings[index] if index < len(embeddings) else None)
            for index, chunk in enumerate(chunks)
        ]
        await self._vector_index.index_chunks(indexed)
