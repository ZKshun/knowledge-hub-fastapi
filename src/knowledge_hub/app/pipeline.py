"""Construct and own the source v5 in-process indexing components."""

import asyncio
from contextlib import AsyncExitStack

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.config import Settings
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.llm.embeddings import EmbeddingService
from knowledge_hub.integrations.rabbitmq.client import RabbitMqClient
from knowledge_hub.modules.pipeline.chunking import ChunkingService
from knowledge_hub.modules.pipeline.extraction import ExtractionService
from knowledge_hub.modules.pipeline.graph_build import GraphBuildService
from knowledge_hub.modules.pipeline.models import DocumentReader, PipelineDocument
from knowledge_hub.modules.pipeline.orchestrator import PipelineOrchestrator
from knowledge_hub.modules.pipeline.search_index import ElasticsearchSearchIndex
from knowledge_hub.modules.pipeline.vector_index import ElasticsearchVectorIndex
from knowledge_hub.workers.document_pipeline.consumer import DocumentPipelineConsumer
from knowledge_hub.workers.document_pipeline.publisher import DocumentPipelinePublisher
from knowledge_hub.workers.document_pipeline.topology import DOCUMENT_PIPELINE_TOPOLOGY


class UnconfiguredDocumentReader:
    async def get_document(self, document_id: DocumentId) -> PipelineDocument | None:
        raise RuntimeError("An injected document store needs a pipeline document_reader")

    async def list_published_documents(self) -> list[PipelineDocument]:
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
        self.search = ElasticsearchSearchIndex(
            enabled=config.elasticsearch_enabled, node=config.elasticsearch_node, clock=clock
        )
        self.extractor = ExtractionService(config)
        self.graph = GraphBuildService(
            enabled=config.neo4j_enabled,
            uri=config.neo4j_uri,
            user=config.neo4j_user,
            password=config.neo4j_password.get_secret_value(),
            chunker=self.chunker,
            extractor=self.extractor,
            clock=clock,
        )
        self._index_initialization: tuple[asyncio.Task[None], ...] = ()
        self.publisher = DocumentPipelinePublisher(self.rabbit)

    def bind_reader(self, reader: DocumentReader) -> None:
        self.orchestrator = PipelineOrchestrator(
            reader, self.chunker, self.embedder, self.vector, self.search, self.graph
        )
        self.consumer = DocumentPipelineConsumer(self.rabbit, self.orchestrator)

    async def initialize_indexes(self) -> None:
        # Original Nest runs these providers' hooks concurrently within PipelineModule.
        self._index_initialization = (
            asyncio.create_task(self.vector.initialize()),
            asyncio.create_task(self.search.initialize()),
            asyncio.create_task(self.graph.initialize()),
        )
        await asyncio.gather(*self._index_initialization)

    async def close(self) -> None:
        for task in self._index_initialization:
            if not task.done():
                task.cancel()
        await asyncio.gather(*self._index_initialization, return_exceptions=True)
        async with AsyncExitStack() as cleanup:
            cleanup.push_async_callback(self.embedder.close)
            cleanup.push_async_callback(self.extractor.close)
            cleanup.push_async_callback(self.rabbit.close)
            cleanup.push_async_callback(self._close_indexes)

    async def _close_indexes(self) -> None:
        results = await asyncio.gather(
            self.vector.close(), self.search.close(), self.graph.close(), return_exceptions=True
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result
