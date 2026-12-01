import logging
from typing import Protocol, cast

from knowledge_hub.core.js_values import js_property, js_string
from knowledge_hub.core.json_values import UNDEFINED, JsonValue, decode_json, encode_json
from knowledge_hub.integrations.rabbitmq.models import HandlerRegistrar
from knowledge_hub.workers.document_pipeline.topology import (
    KG_GRAPH_QUEUE,
    RAG_REINDEX_QUEUE,
    SEARCH_INDEX_QUEUE,
)

_LOGGER = logging.getLogger(__name__)


class ReindexHandler(Protocol):
    async def handle_rag_reindex(
        self, message_type: object, document_ids: object = None
    ) -> None: ...

    async def handle_search_index(
        self,
        message_type: object,
        document_id: object = UNDEFINED,
        document: object = UNDEFINED,
    ) -> None: ...

    async def handle_kg_build(
        self, message_type: object, document_ids: object = UNDEFINED
    ) -> None: ...


class DocumentPipelineConsumer:
    def __init__(self, rabbit: HandlerRegistrar, orchestrator: ReindexHandler) -> None:
        self._orchestrator = orchestrator
        rabbit.register_handler(RAG_REINDEX_QUEUE, self._handle)
        rabbit.register_handler(SEARCH_INDEX_QUEUE, self._handle_search)
        rabbit.register_handler(KG_GRAPH_QUEUE, self._handle_kg)

    async def _handle(self, body: bytes) -> None:
        value = decode_json(body)
        message_type = js_property(value, "type")
        # Source log interpolation runs before the handler, including conversion errors.
        type_text = js_string(message_type)
        task_text = js_string(js_property(value, "taskId"))
        document_ids = js_property(value, "documentIds")
        ids_text = encode_json(
            cast(
                JsonValue, [] if document_ids is None or document_ids is UNDEFINED else document_ids
            )
        ).decode("utf-8")
        _LOGGER.info("[RAG] type=%s, taskId=%s, documentIds=%s", type_text, task_text, ids_text)
        await self._orchestrator.handle_rag_reindex(message_type, document_ids)

    async def _handle_search(self, body: bytes) -> None:
        value = decode_json(body)
        message_type = js_property(value, "type")
        type_text = js_string(message_type)
        task_text = js_string(js_property(value, "taskId"))
        document_id = js_property(value, "documentId")
        identity_text = js_string(document_id)
        _LOGGER.info(
            "[Search] type=%s, taskId=%s, documentId=%s", type_text, task_text, identity_text
        )
        await self._orchestrator.handle_search_index(
            message_type, document_id, js_property(value, "document")
        )

    async def _handle_kg(self, body: bytes) -> None:
        value = decode_json(body)
        message_type = js_property(value, "type")
        type_text = js_string(message_type)
        task_text = js_string(js_property(value, "taskId"))
        document_ids = js_property(value, "documentIds")
        ids_text = encode_json(
            cast(
                JsonValue, [] if document_ids is None or document_ids is UNDEFINED else document_ids
            )
        ).decode("utf-8")
        _LOGGER.info("[KG] type=%s, taskId=%s, documentIds=%s", type_text, task_text, ids_text)
        await self._orchestrator.handle_kg_build(message_type, document_ids)
