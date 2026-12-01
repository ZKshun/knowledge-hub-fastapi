import logging
from uuid import uuid4

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.rabbitmq.models import MessagePublisher
from knowledge_hub.workers.document_pipeline.topology import RAG_REINDEX_EXCHANGE, RAG_RK_BY_IDS

_LOGGER = logging.getLogger(__name__)


class DocumentPipelinePublisher:
    def __init__(self, rabbit: MessagePublisher) -> None:
        self._rabbit = rabbit

    async def after_publish(self, document_id: DocumentId) -> None:
        task_id = str(uuid4())
        succeeded = await self._rabbit.publish(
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
