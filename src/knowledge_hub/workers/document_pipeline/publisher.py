import asyncio
import logging
from uuid import uuid4

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.rabbitmq.models import MessagePublisher
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.workers.document_pipeline.publisher_snapshot import message_json, search_snapshot
from knowledge_hub.workers.document_pipeline.topology import (
    KG_GRAPH_EXCHANGE,
    KG_RK_BUILD_BY_IDS,
    KG_RK_DELETE,
    RAG_REINDEX_EXCHANGE,
    RAG_RK_BY_IDS,
    RAG_RK_DELETE,
    SEARCH_INDEX_EXCHANGE,
    SEARCH_RK_DELETE,
    SEARCH_RK_INDEX,
)

_LOGGER = logging.getLogger(__name__)


class DocumentPipelinePublisher:
    def __init__(self, rabbit: MessagePublisher) -> None:
        self._rabbit = rabbit

    async def after_publish(self, document: Document, content: object = None) -> None:
        # Source Promise.all starts RAG first and propagates the first error;
        # an already-started sibling remains alive after that error.
        await asyncio.gather(
            self._rag_reindex(getattr(document, "id", UNDEFINED)),
            self._search_index(document, content),
            self._kg_build(getattr(document, "id", UNDEFINED)),
        )

    async def after_unpublish(self, document_id: DocumentId) -> None:
        await asyncio.gather(
            self._publish(
                RAG_REINDEX_EXCHANGE,
                RAG_RK_DELETE,
                {"taskId": str(uuid4()), "type": "DELETE_BY_DOC_IDS", "documentIds": [document_id]},
            ),
            self._publish(
                SEARCH_INDEX_EXCHANGE,
                SEARCH_RK_DELETE,
                {"taskId": str(uuid4()), "type": "DELETE", "documentId": document_id},
            ),
            self._publish(
                KG_GRAPH_EXCHANGE,
                KG_RK_DELETE,
                {"taskId": str(uuid4()), "type": "DELETE_BY_DOC_IDS", "documentIds": [document_id]},
            ),
        )

    async def _rag_reindex(self, document_id: object) -> None:
        task_id = str(uuid4())
        succeeded = await self._publish(
            RAG_REINDEX_EXCHANGE,
            RAG_RK_BY_IDS,
            {"taskId": task_id, "type": "BY_DOC_IDS", "documentIds": [document_id]},
        )
        _LOGGER.info(
            "RAG 重建索引%s：documentId=%s, taskId=%s",
            "已投递" if succeeded else "投递失败",
            document_id,
            task_id,
        )

    async def _search_index(self, document: Document, content: object) -> None:
        task_id = str(uuid4())
        document_id = getattr(document, "id", UNDEFINED)
        succeeded = await self._publish(
            SEARCH_INDEX_EXCHANGE,
            SEARCH_RK_INDEX,
            {
                "taskId": task_id,
                "type": "INDEX",
                "documentId": document_id,
                "document": search_snapshot(document, content),
            },
        )
        _LOGGER.info(
            "ES 搜索索引%s：documentId=%s, taskId=%s",
            "已投递" if succeeded else "投递失败",
            document_id,
            task_id,
        )

    async def _kg_build(self, document_id: object) -> None:
        task_id = str(uuid4())
        succeeded = await self._publish(
            KG_GRAPH_EXCHANGE,
            KG_RK_BUILD_BY_IDS,
            {"taskId": task_id, "type": "BUILD_BY_DOC_IDS", "documentIds": [document_id]},
        )
        _LOGGER.info(
            "KG 建图%s：documentId=%s, taskId=%s",
            "已投递" if succeeded else "投递失败",
            js_string(document_id),
            task_id,
        )

    async def _publish(self, exchange: str, routing_key: str, payload: dict[str, object]) -> bool:
        try:
            encoded_value = message_json(payload)
        except Exception as error:
            # Original Rabbit.publish catches the channel's JSON conversion error.
            _LOGGER.warning("Message encoding failed: %s", type(error).__name__)
            return False
        return await self._rabbit.publish(exchange, routing_key, encoded_value)
