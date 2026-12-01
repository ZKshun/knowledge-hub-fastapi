from typing import Protocol

from knowledge_hub.integrations.rabbitmq.json_codec import UNDEFINED, decode_json
from knowledge_hub.integrations.rabbitmq.models import HandlerRegistrar
from knowledge_hub.workers.document_pipeline.topology import RAG_REINDEX_QUEUE


class ReindexHandler(Protocol):
    async def handle_rag_reindex(
        self, message_type: object, document_ids: object = None
    ) -> None: ...


class DocumentPipelineConsumer:
    def __init__(self, rabbit: HandlerRegistrar, orchestrator: ReindexHandler) -> None:
        self._orchestrator = orchestrator
        rabbit.register_handler(RAG_REINDEX_QUEUE, self._handle)

    async def _handle(self, body: bytes) -> None:
        value = decode_json(body)
        if value is None:
            raise TypeError("Cannot read properties of null (reading 'type')")
        message_type = value.get("type", UNDEFINED) if isinstance(value, dict) else UNDEFINED
        document_ids = value.get("documentIds", UNDEFINED) if isinstance(value, dict) else UNDEFINED
        await self._orchestrator.handle_rag_reindex(message_type, document_ids)
