import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.app.pipeline import PipelineRuntime
from knowledge_hub.core.clock import SystemClock
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore


def test_original_lifecycle_and_pipeline_records_bind_fixed_source_and_recipes():
    folder = Path("tests/fixtures/contracts/v4")
    lifecycle = json.loads((folder / "lifecycle/observed.json").read_text("utf-8"))
    manifest = folder / "lifecycle/source-build.json"
    pipeline = json.loads((folder / "pipeline/end-to-end.json").read_text("utf-8"))
    assert (
        lifecycle["source_commit"]
        == pipeline["sourceCommit"]
        == ("3199525bd11e7ea78de1c20217bb0b2ebab44420")
    )
    assert (
        lifecycle["source_build_manifest_sha256"]
        == hashlib.sha256(manifest.read_bytes()).hexdigest()
    )
    assert json.loads(manifest.read_text("utf-8")) == pipeline["sourceBuildManifest"]
    for recipe, expected in (
        ("lifecycle_capture.cjs", lifecycle["recipe_sha256"]),
        ("pipeline_capture.py", pipeline["recipeSha256"]),
    ):
        assert (
            hashlib.sha256((Path("scripts/legacy_v4") / recipe).read_bytes()).hexdigest()
            == expected
        )
    assert len(lifecycle["scenarios"]) == 4
    assert len(pipeline["steps"]) == 14


def index_type(events, started, closing, name, failure):
    other = "search" if name == "vector" else "vector"

    class Index:
        def __init__(self, **kwargs):
            self.available = True

        async def initialize(self):
            events.append(f"{name}.initialize.start")
            started[name].set()
            await asyncio.wait_for(started[other].wait(), 1)
            if failure == name:
                self.available = False
            events.append(f"{name}.initialize.end")

        async def close(self):
            events.append(f"{name}.close.start")
            closing[name].set()
            await asyncio.wait_for(closing[other].wait(), 1)
            events.append(f"{name}.close.end")

    return Index


def install_ports(monkeypatch, failure=None):
    from knowledge_hub.app import pipeline

    events = []
    started = {name: asyncio.Event() for name in ("vector", "search")}
    closing = {name: asyncio.Event() for name in ("vector", "search")}

    class Embedder:
        def __init__(self, config):
            pass

        async def close(self):
            events.append("embedding.close")

    class Rabbit:
        def __init__(self, *args):
            pass

        def register_handler(self, queue, handler):
            events.append(f"register:{queue}")

        async def initialize(self):
            events.append("rabbit.initialize")

        async def close(self):
            events.append("rabbit.close")

    monkeypatch.setattr(pipeline, "EmbeddingService", Embedder)
    monkeypatch.setattr(pipeline, "RabbitMqClient", Rabbit)
    monkeypatch.setattr(
        pipeline,
        "ElasticsearchVectorIndex",
        index_type(events, started, closing, "vector", failure),
    )
    monkeypatch.setattr(
        pipeline,
        "ElasticsearchSearchIndex",
        index_type(events, started, closing, "search", failure),
        raising=False,
    )
    return events


async def test_runtime_owns_independent_search_client(monkeypatch):
    install_ports(monkeypatch)
    runtime = PipelineRuntime(Settings(rustfs_enabled=False), SystemClock())
    assert hasattr(runtime, "search"), "Fixed v4 constructs an independent SearchIndexService"
    assert runtime.search is not runtime.vector
    await runtime.close()


@pytest.mark.parametrize("failure", [None, "vector", "search"])
async def test_original_two_index_hooks_run_concurrently_and_close_before_rabbit(
    monkeypatch, failure
):
    events = install_ports(monkeypatch, failure)
    app = create_app(Settings(rustfs_enabled=False), document_store=MemoryStore())
    async with app.router.lifespan_context(app):
        runtime = app.state.pipeline
        assert runtime.vector.available is (failure != "vector")
        assert runtime.search.available is (failure != "search")
        for name in ("vector", "search"):
            assert events.index(f"{name}.initialize.start") < events.index("vector.initialize.end")
            assert events.index(f"{name}.initialize.start") < events.index("search.initialize.end")
        # The two v4 index hooks remain concurrent; current v5 also registers KG.
        assert events[:3] == [
            "register:kh.rag.reindex.queue",
            "register:kh.search.index.queue",
            "register:kh.kg.graph.queue",
        ]
        assert events.index("rabbit.initialize") < events.index("vector.initialize.start")
    for name in ("vector", "search"):
        assert events.index(f"{name}.close.end") < events.index("rabbit.close")
    assert events[-1] == "embedding.close"
