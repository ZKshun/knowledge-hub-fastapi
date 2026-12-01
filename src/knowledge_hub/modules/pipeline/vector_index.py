"""Port of fixed v3 VectorIndexService; no index recovery or bulk item retry."""

import logging
from collections.abc import Sequence
from datetime import UTC

from elasticsearch import AsyncElasticsearch

from knowledge_hub.core.clock import Clock, SystemClock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.elasticsearch.client import create_client
from knowledge_hub.modules.pipeline.models import DocumentChunk

logger = logging.getLogger(__name__)
CHUNK_INDEX = "kh_chunk"


def _json_truthy(value: object) -> bool:
    return True if isinstance(value, (dict, list)) else bool(value)


class ElasticsearchVectorIndex:
    def __init__(
        self,
        *,
        enabled: bool,
        node: str,
        embedding_dimension: float,
        clock: Clock | None = None,
    ) -> None:
        self._enabled = enabled
        self._node = node
        self._dimension = embedding_dimension
        self._clock = clock if clock is not None else SystemClock()
        self._client: AsyncElasticsearch | None = None

    async def initialize(self) -> None:
        if not self._enabled:
            return
        self._client = create_client(self._node)
        try:
            await self._client.cluster.health()
            await self._ensure_index()
        except Exception as error:
            logger.warning("Elasticsearch 不可用，RAG 向量写入将跳过：%s", error)
            client, self._client = self._client, None
            # Python's async HTTP session needs releasing when the failed client is
            # discarded. This adds no recovery, request or business retry.
            try:
                await client.close()
            except Exception:
                logger.exception("关闭不可用的 Elasticsearch 客户端失败")

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()

    async def delete_by_doc_id(self, document_id: DocumentId) -> None:
        if self._client is None:
            return
        try:
            await self._client.delete_by_query(
                index=CHUNK_INDEX, query={"term": {"document_id": document_id}}, refresh=True
            )
        except Exception as error:
            if "index_not_found" not in str(error):
                logger.error("ES 删除文档块失败：documentId=%s, error=%s", document_id, error)

    async def index_chunks(self, chunks: Sequence[DocumentChunk]) -> None:
        if not chunks or self._client is None:
            return
        await self._ensure_index()
        operations: list[dict[str, object]] = []
        for chunk in chunks:
            operations.extend(
                [
                    {"index": {"_index": CHUNK_INDEX, "_id": chunk.chunk_id}},
                    self._document(chunk),
                ]
            )
        response = await self._client.bulk(refresh=True, operations=operations)
        if _json_truthy(response.body.get("errors")):
            failed = [
                item
                for item in response.body["items"]
                if item.get("index") is not None and _json_truthy(item["index"].get("error"))
            ]
            raise RuntimeError(f"ES 批量索引部分失败：{len(failed)} 条")

    async def _ensure_index(self) -> None:
        if self._client is None:
            return
        exists = await self._client.indices.exists(index=CHUNK_INDEX)
        if exists.body:
            return
        try:
            await self._client.indices.create(
                index=CHUNK_INDEX,
                settings={"number_of_shards": 1, "number_of_replicas": 0, "refresh_interval": "5s"},
                mappings={
                    "properties": {
                        "chunk_id": {"type": "keyword"},
                        "document_id": {"type": "keyword"},
                        "document_title": {
                            "type": "text",
                            "fields": {"keyword": {"type": "keyword"}},
                        },
                        "content": {"type": "text"},
                        "heading": {"type": "keyword"},
                        "chunk_index": {"type": "integer"},
                        "total_chunks": {"type": "integer"},
                        "category_id": {"type": "keyword"},
                        "author_id": {"type": "keyword"},
                        "team_id": {"type": "keyword"},
                        "doc_status": {"type": "integer"},
                        "publish_time": {"type": "date"},
                        "indexed_at": {"type": "date"},
                        "embedding": {
                            "type": "dense_vector",
                            "dims": self._dimension,
                            "index": True,
                            "similarity": "cosine",
                        },
                    }
                },
            )
        except Exception as error:
            if "resource_already_exists" not in str(error):
                raise

    def _document(self, chunk: DocumentChunk) -> dict[str, object]:
        document: dict[str, object] = {
            "chunk_id": chunk.chunk_id,
            "document_id": chunk.document_id,
            "document_title": chunk.document_title,
            "content": chunk.content,
            "heading": chunk.heading,
            "chunk_index": chunk.chunk_index,
            "total_chunks": chunk.total_chunks,
            "category_id": chunk.category_id,
            "author_id": chunk.author_id,
            "team_id": chunk.team_id,
            "doc_status": chunk.doc_status,
            "publish_time": chunk.publish_time,
            "indexed_at": self._clock.now()
            .astimezone(UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
        }
        if chunk.embedding:
            document["embedding"] = chunk.embedding
        return document
