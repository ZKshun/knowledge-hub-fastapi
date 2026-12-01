"""Fixed v5 GraphBuildService: clear, then sequential auto-commit graph writes."""

import logging
import math
from collections.abc import Sequence
from datetime import UTC, datetime

from knowledge_hub.core.clock import Clock, SystemClock
from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.text import javascript_trim
from knowledge_hub.integrations.neo4j.client import GraphDriver, GraphSession, create_driver
from knowledge_hub.modules.pipeline.models import (
    Chunker,
    ChunkInput,
    DocumentChunk,
    ExtractionResult,
    Extractor,
    PipelineDocument,
)

logger = logging.getLogger(__name__)


class RangeError(ValueError):
    """JavaScript Date.toISOString's invalid-date error."""


def _truthy(value: object) -> bool:
    if value is None or value is UNDEFINED or value is False:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(value) if isinstance(value, str | int | float) else True


def _iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _publish_time(value: object) -> str | None:
    if isinstance(value, datetime):
        return _iso(value)
    if not _truthy(value):
        return None
    try:
        if isinstance(value, str):
            return _iso(datetime.fromisoformat(value))
        if isinstance(value, int | float):
            return _iso(datetime.fromtimestamp(float(value) / 1000, UTC))
    except (ValueError, OverflowError, OSError):
        pass
    raise RangeError("Invalid time value")


def _message(error: Exception) -> str:
    # Python str(error) adds code/GQL wrappers; the source logs .message.
    message = getattr(error, "message", None)
    return message if isinstance(message, str) else str(error)


class GraphBuildService:
    def __init__(
        self,
        *,
        enabled: bool,
        uri: str,
        user: str,
        password: str,
        chunker: Chunker,
        extractor: Extractor,
        clock: Clock | None = None,
    ) -> None:
        self._enabled = enabled
        self._uri = uri
        self._user = user
        self._password = password
        self._chunker = chunker
        self._extractor = extractor
        self._clock = clock if clock is not None else SystemClock()
        self._driver: GraphDriver | None = None

    async def initialize(self) -> None:
        if not self._enabled:
            logger.warning("Neo4j 已禁用（NEO4J_ENABLED=false）")
            return
        self._driver = create_driver(self._uri, self._user, self._password)
        try:
            await self._driver.verify_connectivity()
            logger.info("Neo4j 已连接：%s", self._uri)
        except Exception as error:
            logger.warning("Neo4j 不可用，KG 写入将跳过：%s", _message(error))
            await self._driver.close()
            self._driver = None

    async def close(self) -> None:
        if self._driver is not None:
            await self._driver.close()

    async def build_for_document(self, doc: PipelineDocument) -> int:
        if self._driver is None:
            logger.warning("跳过 KG 构建（Neo4j 不可用）：documentId=%s", js_string(doc.id))
            return 0
        content = doc.content
        if content is not None and type(content) is not str:
            raise TypeError("doc.content?.trim is not a function")
        if content is None or not javascript_trim(content):
            logger.info("文档内容为空，跳过 KG：documentId=%s", js_string(doc.id))
            return 0
        await self.delete_for_document(doc.id)
        session = self._driver.session()
        now = _iso(self._clock.now())
        try:
            await session.run(
                Q3,
                {
                    "id": doc.id,
                    "title": doc.title,
                    "summary": doc.summary if doc.summary is not None else "",
                    "categoryId": doc.category_id,
                    "authorId": doc.author_id,
                    "status": doc.status,
                    "now": now,
                },
            )
            chunks = await self._chunker.chunk(
                ChunkInput(
                    content=content,
                    document_id=doc.id,
                    document_title=doc.title,
                    category_id=doc.category_id,
                    author_id=doc.author_id,
                    team_id=doc.team_id,
                    doc_status=doc.status,
                    publish_time=_publish_time(doc.publish_time),
                )
            )
            count = 0
            for chunk in chunks:
                count += await self._write_chunk(session, doc, chunk, now)
            logger.info(
                "KG 图谱构建完成：documentId=%s, chunks=%s, entities=%s",
                js_string(doc.id),
                len(chunks),
                count,
            )
            return count
        finally:
            await session.close()

    async def _write_chunk(
        self, session: GraphSession, doc: PipelineDocument, chunk: DocumentChunk, now: str
    ) -> int:
        await session.run(
            Q4,
            {
                "chunkId": chunk.chunk_id,
                "documentId": doc.id,
                "content": chunk.content,
                "heading": chunk.heading,
                "chunkIndex": chunk.chunk_index,
                "totalChunks": chunk.total_chunks,
                "now": now,
            },
        )
        try:
            extracted = await self._extractor.extract(chunk.content, chunk.heading, doc.title)
        except Exception as error:
            logger.error(
                "KG 抽取失败，跳过该块：documentId=%s, chunk=%s, %s",
                js_string(doc.id),
                chunk.chunk_index,
                _message(error),
            )
            extracted = ExtractionResult(entities=[], relations=[])
        return await self._write_extraction(session, extracted, chunk.chunk_id)

    async def build_batch(self, docs: Sequence[PipelineDocument]) -> None:
        for doc in docs:
            try:
                await self.build_for_document(doc)
            except Exception as error:
                logger.error("KG 构建失败：documentId=%s, %s", js_string(doc.id), _message(error))

    async def delete_for_document(self, document_id: object) -> None:
        if self._driver is None:
            return
        session = self._driver.session()
        try:
            await session.run(Q1, {"id": document_id})
            await session.run(Q2)
            logger.info("KG 图谱已删除：documentId=%s", js_string(document_id))
        finally:
            await session.close()

    async def _write_extraction(
        self, session: GraphSession, result: ExtractionResult, chunk_id: str
    ) -> int:
        now = _iso(self._clock.now())
        count = 0
        for entity in result.entities:
            await session.run(
                Q5,
                {
                    "name": entity.name,
                    "type": entity.type,
                    "description": entity.description if entity.description is not None else "",
                    "aliases": entity.aliases if entity.aliases is not None else [],
                    "now": now,
                },
            )
            count += 1
            if _truthy(chunk_id):
                await session.run(Q6, {"chunkId": chunk_id, "name": entity.name})
        for relation in result.relations:
            await session.run(
                Q7,
                {
                    "source": relation.source,
                    "target": relation.target,
                    "relType": relation.relation,
                    "weight": relation.weight if relation.weight is not None else 0.5,
                },
            )
        return count


Q1 = """
        // 定位待删文档
        MATCH (d:KnowledgeDocument {id: $id})
        // 可选匹配下属块：无 chunk 时仍可删文档
        OPTIONAL MATCH (d)-[:HAS_CHUNK]->(c:DocumentChunk)
        // DETACH DELETE：先删节点上的所有关系，再删节点本身
        // 会清掉 HAS_CHUNK 等与 c/d 相连的边
        DETACH DELETE c, d
        """


Q2 = """
        MATCH (e:KnowledgeEntity)
        // 入边 MENTIONS 为空 ⇒ 已无任何文档块引用该实体
        WHERE NOT (e)<-[:MENTIONS]-()
        // DETACH 同时清掉 RELATED_TO 等残留关系，避免悬空边
        DETACH DELETE e
        """


Q3 = """
        // 以文档业务 id 为唯一键：存在则命中，不存在则创建
        MERGE (d:KnowledgeDocument {id: $id})
        // 每次重建都刷新可变元数据；createdAt 仅首次写入
        SET d.title = $title, d.summary = $summary, d.categoryId = $categoryId,
            d.authorId = $authorId, d.status = $status, d.updatedAt = $now,
            d.createdAt = coalesce(d.createdAt, $now)
        """


Q4 = """
          // 以全局唯一 chunkId 幂等创建/更新块节点
          MERGE (c:DocumentChunk {chunkId: $chunkId})
          SET c.documentId = $documentId, c.content = $content, c.heading = $heading,
              c.chunkIndex = $chunkIndex, c.totalChunks = $totalChunks, c.updatedAt = $now
          // 携带 c 进入下一子句，避免丢失当前块上下文
          WITH c
          // 找到所属文档（① 已保证存在）
          MATCH (d:KnowledgeDocument {id: $documentId})
          // 文档→块 一对多边；边属性记序号便于按序遍历
          MERGE (d)-[r:HAS_CHUNK]->(c)
          SET r.chunkIndex = $chunkIndex
          """


Q5 = """
        MERGE (e:KnowledgeEntity {name: $name})
        ON CREATE SET e.type = $type, e.description = $description,
                      e.aliases = $aliases, e.createdAt = $now, e.updatedAt = $now
        ON MATCH SET e.type = coalesce($type, e.type),
                     e.description = CASE WHEN $description <> '' THEN $description ELSE e.description END,
                     e.updatedAt = $now
        """


Q6 = """
          MATCH (c:DocumentChunk {chunkId: $chunkId})
          MATCH (e:KnowledgeEntity {name: $name})
          MERGE (c)-[:MENTIONS]->(e)
          """


Q7 = """
        MATCH (a:KnowledgeEntity {name: $source})
        MATCH (b:KnowledgeEntity {name: $target})
        MERGE (a)-[r:RELATED_TO]->(b)
        ON CREATE SET r.relation = $relType, r.weight = $weight, r.createdAt = datetime()
        ON MATCH SET r.weight = coalesce($weight, r.weight)
        """
