"""Construct and own the source v3 in-process indexing components."""

from contextlib import AsyncExitStack

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.config import Settings
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.llm.embeddings import EmbeddingService
from knowledge_hub.integrations.rabbitmq.client import RabbitMqClient
from knowledge_hub.modules.pipeline.chunking import ChunkingService
from knowledge_hub.modules.pipeline.models import DocumentReader, PipelineDocument
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator
from knowledge_hub.modules.pipeline.vector_index import ElasticsearchVectorIndex
from knowledge_hub.workers.document_pipeline.consumer import DocumentPipelineConsumer
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher
from knowledge_hub.workers.document_pipeline.topology import DOCUMENT_PIPELINE_TOPOLOGY


class UnconfiguredDocumentReader:
    async def get_document(self, document_id: DocumentId) -> PipelineDocument | None:
        raise RuntimeError("An injected document store needs a pipeline document_reader")


class PipelineRuntime:
    def __init__(self, config: Settings, clock: Clock) -> None:
        # Original providers construct even when MQ and ES are disabled.
        self.embedder = EmbeddingService(config)
        self.chunker = ChunkingService(
            chunk_size_tokens=config.rag_chunk_size, chunk_overlap_tokens=config.rag_chunk_overlap
        )
        self.rabbit = RabbitMqClient(config, DOCUMENT_PIPELINE_TOPOLOGY)
        self.vector = ElasticsearchVectorIndex(
            enabled=config.elasticsearch_enabled,
            node=config.elasticsearch_node,
            embedding_dimension=config.embedding_dimension,
            clock=clock,
        )
        self.publisher = DocumentPipelinePublisher(self.rabbit)

    def bind_reader(self, reader: DocumentReader) -> None:
        self.orchestrator = PipelineOrchestrator(reader, self.chunker, self.embedder, self.vector)
        self.consumer = DocumentPipelineConsumer(self.rabbit, self.orchestrator)

    async def close(self) -> None:
        async with AsyncExitStack() as cleanup:
            cleanup.push_async_callback(self.embedder.close)
            cleanup.push_async_callback(self.vector.close)
            cleanup.push_async_callback(self.rabbit.close)
