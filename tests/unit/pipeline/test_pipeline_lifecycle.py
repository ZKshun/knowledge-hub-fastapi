import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.llm.embeddings import EmbeddingError
from tests.contract.api_support import MemoryStore


class EmbeddingProbe:
    def __init__(self, events):
        self.events = events
        events.append("embedding-created")

    async def close(self):
        self.events.append("embedding-close")


def index_port(events, name, failure):
    class Index:
        def __init__(self, **kwargs):
            events.append(f"{name}-created")

        async def initialize(self):
            events.append(f"{name}-initialize")
            if failure == name:
                raise RuntimeError(f"synthetic {name} constructor")

        async def close(self):
            events.append(f"{name}-close")

    return Index


def runtime_ports(monkeypatch, failure=None):
    from knowledge_hub.app import pipeline

    events = []

    class Rabbit:
        def __init__(self, *args):
            events.append("rabbit-created")

        def register_handler(self, queue, handler):
            events.append("consumer-registered")

        async def initialize(self):
            events.append("rabbit-initialize")
            if failure == "rabbit":
                raise RuntimeError("synthetic rabbit initialization")

        async def close(self):
            events.append("rabbit-close")

    monkeypatch.setattr(pipeline, "RabbitMqClient", Rabbit)
    monkeypatch.setattr(pipeline, "ElasticsearchVectorIndex", index_port(events, "vector", failure))
    monkeypatch.setattr(pipeline, "ElasticsearchSearchIndex", index_port(events, "search", failure))
    monkeypatch.setattr(pipeline, "EmbeddingService", lambda config: EmbeddingProbe(events))
    return events


async def test_embedding_key_still_required_with_mq_and_es_disabled() -> None:
    app = create_app(
        Settings(
            rustfs_enabled=False,
            rabbitmq_enabled=False,
            elasticsearch_enabled=False,
            embedding_api_key="",
            dashscope_api_key="",
            openai_api_key="",
        ),
        document_store=MemoryStore(),
    )
    with pytest.raises(EmbeddingError, match="未配置 EMBEDDING_API_KEY"):
        async with app.router.lifespan_context(app):
            pytest.fail("Original Embedding constructor must reject startup")


async def test_original_chunk_constructor_failure_is_not_hidden_by_disabled_mq() -> None:
    app = create_app(
        Settings(
            rustfs_enabled=False,
            rabbitmq_enabled=False,
            elasticsearch_enabled=False,
            embedding_api_key="synthetic-only",
            rag_chunk_size=4,
            rag_chunk_overlap=4,
        ),
        document_store=MemoryStore(),
    )
    with pytest.raises(ValueError, match="Cannot have chunkOverlap >= chunkSize"):
        async with app.router.lifespan_context(app):
            pytest.fail("Original splitter must reject startup")


@pytest.mark.parametrize("failure", ["rabbit", "vector", "search"])
async def test_startup_failures_close_resources_and_leave_no_ready_services(monkeypatch, failure):
    events = runtime_ports(monkeypatch, failure)
    app = create_app(Settings(rustfs_enabled=False), document_store=MemoryStore())
    with pytest.raises(RuntimeError, match="synthetic"):
        async with app.router.lifespan_context(app):
            pytest.fail("Startup must fail")
    assert events[-4:] == ["vector-close", "search-close", "rabbit-close", "embedding-close"]
    assert not hasattr(app.state, "document_services")
    assert not hasattr(app.state, "ingestion_services")
    assert not hasattr(app.state, "pipeline")


async def test_injected_publisher_does_not_disable_same_process_consumer(monkeypatch):
    events = runtime_ports(monkeypatch)

    class Publisher:
        async def after_publish(self, document, content=None):
            pass

        async def after_unpublish(self, document_id):
            pass

    publisher = Publisher()
    app = create_app(
        Settings(rustfs_enabled=False), document_store=MemoryStore(), document_publisher=publisher
    )
    async with app.router.lifespan_context(app):
        assert app.state.document_services.publisher is publisher
        assert events.index("consumer-registered") < events.index("rabbit-initialize")
        assert events.index("rabbit-initialize") < events.index("vector-initialize")
    assert events[-4:] == ["vector-close", "search-close", "rabbit-close", "embedding-close"]
