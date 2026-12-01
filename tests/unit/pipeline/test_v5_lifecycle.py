import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.app.pipeline import PipelineRuntime, UnconfiguredDocumentReader
from knowledge_hub.core.clock import SystemClock
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore

INDEX_NAMES = ("vector", "search", "graph")


def index_type(name, events, started, closing, failure, close_failure):
    class Index:
        def __init__(self, **kwargs):
            self.available = True
            events.append(f"{name}.created")

        async def initialize(self):
            events.append(f"{name}.initialize.start")
            started[name].set()
            await asyncio.wait_for(asyncio.gather(*(event.wait() for event in started.values())), 1)
            if failure == name:
                raise RuntimeError(f"synthetic {name} startup")
            events.append(f"{name}.initialize.end")

        async def close(self):
            events.append(f"{name}.close.start")
            closing[name].set()
            await asyncio.wait_for(asyncio.gather(*(event.wait() for event in closing.values())), 1)
            events.append(f"{name}.close.end")
            if close_failure == name:
                raise RuntimeError(f"synthetic {name} close")

    return Index


def model_type(name, events):
    class Model:
        def __init__(self, config):
            events.append(f"{name}.created")

        async def close(self):
            events.append(f"{name}.close")

    return Model


def install_ports(monkeypatch, failure=None, close_failure=None):
    from knowledge_hub.app import pipeline

    events = []
    started = {name: asyncio.Event() for name in INDEX_NAMES}
    closing = {name: asyncio.Event() for name in INDEX_NAMES}

    class Rabbit:
        def __init__(self, *args):
            pass

        def register_handler(self, queue, handler):
            events.append(f"register:{queue}")

        async def initialize(self):
            events.append("rabbit.initialize")

        async def close(self):
            events.append("rabbit.close")

    monkeypatch.setattr(pipeline, "EmbeddingService", model_type("embedding", events))
    monkeypatch.setattr(pipeline, "ExtractionService", model_type("extraction", events))
    monkeypatch.setattr(pipeline, "RabbitMqClient", Rabbit)
    for name, attribute in zip(
        INDEX_NAMES,
        ("ElasticsearchVectorIndex", "ElasticsearchSearchIndex", "GraphBuildService"),
        strict=True,
    ):
        monkeypatch.setattr(
            pipeline,
            attribute,
            index_type(name, events, started, closing, failure, close_failure),
        )
    return events


async def test_runtime_owns_graph_and_extraction_from_the_mapped_provider_chain(monkeypatch):
    events = install_ports(monkeypatch)
    runtime = PipelineRuntime(Settings(rustfs_enabled=False), SystemClock())
    assert hasattr(runtime, "graph"), "Fixed v5 constructs GraphBuildService independently"
    assert hasattr(runtime, "extractor"), "Fixed v5 constructs ExtractionService before graph"
    assert events.index("extraction.created") < events.index("graph.created")
    await runtime.close()


@pytest.mark.parametrize("failure", [None, "vector", "search", "graph"])
async def test_three_hooks_are_concurrent_and_all_close_before_rabbit(monkeypatch, failure):
    events = install_ports(monkeypatch, failure)
    app = create_app(Settings(rustfs_enabled=False), document_store=MemoryStore())

    async def run():
        async with app.router.lifespan_context(app):
            assert hasattr(app.state.pipeline, "graph")
            for name in INDEX_NAMES:
                for other in INDEX_NAMES:
                    assert events.index(f"{name}.initialize.start") < events.index(
                        f"{other}.initialize.end"
                    )

    if failure:
        with pytest.raises(RuntimeError, match=f"synthetic {failure} startup"):
            await run()
    else:
        await run()
    assert [event for event in events if event.startswith("register:")] == [
        "register:kh.rag.reindex.queue",
        "register:kh.search.index.queue",
        "register:kh.kg.graph.queue",
    ]
    for name in INDEX_NAMES:
        assert events.index(f"{name}.close.end") < events.index("rabbit.close")
    assert events[-3:] == ["rabbit.close", "extraction.close", "embedding.close"]
    assert not hasattr(app.state, "document_services")
    assert not hasattr(app.state, "pipeline")


async def test_graph_close_error_does_not_abandon_other_owned_resources(monkeypatch):
    events = install_ports(monkeypatch, close_failure="graph")
    runtime = PipelineRuntime(Settings(rustfs_enabled=False), SystemClock())
    with pytest.raises(RuntimeError, match="synthetic graph close"):
        await runtime.close()
    assert all(f"{name}.close.end" in events for name in INDEX_NAMES)
    assert events[-3:] == ["rabbit.close", "extraction.close", "embedding.close"]


async def test_cancelled_initialization_finishes_before_resources_close(monkeypatch):
    events = install_ports(monkeypatch)
    runtime = PipelineRuntime(Settings(rustfs_enabled=False), SystemClock())
    entered = asyncio.Event()

    async def blocked_graph_initialization():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            events.append("graph.initialization.cancelled")

    monkeypatch.setattr(runtime.graph, "initialize", blocked_graph_initialization)
    initializing = asyncio.create_task(runtime.initialize_indexes())
    await asyncio.wait_for(entered.wait(), 1)
    initializing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await initializing
    await runtime.close()
    assert events.index("graph.initialization.cancelled") < events.index("graph.close.start")
    assert all(task.done() for task in runtime._index_initialization)
    assert events[-3:] == ["rabbit.close", "extraction.close", "embedding.close"]


async def test_injected_store_requires_an_explicit_full_published_reader():
    with pytest.raises(RuntimeError, match="document_reader"):
        await UnconfiguredDocumentReader().list_published_documents()


def test_original_nest_record_is_bound_to_fixed_source_and_recipe():
    folder = Path("tests/fixtures/contracts/v5/lifecycle")
    observed = json.loads((folder / "observed.json").read_text("utf-8"))
    assert observed["source_commit"] == "bb867d5e75d1c62d0d25243dd2f636492663b0fa"
    assert (
        observed["source_build_manifest_sha256"]
        == hashlib.sha256((folder / "source-build.json").read_bytes()).hexdigest()
    )
    assert (
        observed["recipe_sha256"]
        == hashlib.sha256(Path("scripts/legacy_v5/lifecycle_capture.cjs").read_bytes()).hexdigest()
    )
    assert len(observed["scenarios"]) == 5
    for case in observed["scenarios"]:
        events = case["events"]
        assert events[:3] == [
            "register:kh.rag.reindex.queue",
            "register:kh.search.index.queue",
            "register:kh.kg.graph.queue",
        ]
        for name in INDEX_NAMES:
            for other in INDEX_NAMES:
                assert events.index(f"{name}.onModuleInit.start") < events.index(
                    f"{other}.onModuleInit.end"
                )
            assert events.index(f"{name}.onModuleDestroy.end") < events.index(
                "rabbit.onModuleDestroy.start"
            )
