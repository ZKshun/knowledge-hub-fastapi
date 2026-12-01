"""Replay the fixed original Graph service's calls, queries, failures, and logs."""

import asyncio
import hashlib
import importlib
import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.pipeline.models import (
    ChunkInput,
    DocumentChunk,
    ExtractedEntity,
    ExtractedRelation,
    ExtractionResult,
    PipelineDocument,
)

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v5/graph"
SOURCE = json.loads((ARCHIVE / "calls.json").read_text(encoding="utf-8"))
QUERIES = {
    event["name"]: event["query"]
    for item in SOURCE["observations"]
    for event in item["trace"]
    if "query" in event
}


class Error(Exception):
    pass


def decode(value: Any) -> Any:
    if isinstance(value, dict) and value.get("$js") == "date":
        if value["value"] == "invalid":
            return value
        return datetime.fromisoformat(value["value"])
    if isinstance(value, dict):
        return {key: decode(item) for key, item in value.items()}
    return value


class SourceClock:
    def __init__(self) -> None:
        self.calls = 0

    def now(self) -> datetime:
        value = datetime.fromisoformat(SOURCE["clock"]) + timedelta(seconds=self.calls)
        self.calls += 1
        return value


def document(raw: dict[str, Any]) -> PipelineDocument:
    names = {
        "categoryId": "category_id",
        "authorId": "author_id",
        "teamId": "team_id",
        "publishTime": "publish_time",
    }
    return PipelineDocument(**{names.get(key, key): decode(value) for key, value in raw.items()})


def test_graph_original_archives_and_recipes_are_bound() -> None:
    assert set(QUERIES) == {f"Q{i}" for i in range(1, 8)}
    build_bytes = (ARCHIVE.parent / "lifecycle/source-build.json").read_bytes()
    build = json.loads(build_bytes)
    files = {
        item["path"]: item["sha256"] for item in build["source_files"] + build["compiled_files"]
    }
    for name in ("calls", "driver-bolt", "real", "config", "uri", "uri-query", "drop-batch"):
        manifest = json.loads((ARCHIVE / f"{name}-manifest.json").read_text(encoding="utf-8"))
        assert manifest["sourceCommit"] == "bb867d5e75d1c62d0d25243dd2f636492663b0fa"
        assert manifest["buildManifestSha256"] == hashlib.sha256(build_bytes).hexdigest()
        assert {item["file"]: item["sha256"] for item in manifest["files"]} == files
        assert (
            hashlib.sha256((ARCHIVE / f"{name}.json").read_bytes()).hexdigest()
            == manifest["evidenceSha256"]
        )
        for item in manifest["scripts"]:
            script = ARCHIVE.parents[4] / "scripts/legacy_v5" / item["file"]
            assert hashlib.sha256(script.read_bytes()).hexdigest() == item["sha256"]


class SourceLogger:
    def __init__(self, trace) -> None:
        self.trace = trace

    def info(self, message: str, *args: object) -> None:
        self.trace.append(
            {"name": "log", "level": "log", "message": message % args if args else message}
        )

    def warning(self, message: str, *args: object) -> None:
        self.trace.append(
            {"name": "log", "level": "warn", "message": message % args if args else message}
        )

    def error(self, message: str, *args: object) -> None:
        self.trace.append(
            {"name": "log", "level": "error", "message": message % args if args else message}
        )


def driver_tools(recipe: dict[str, Any], trace: list[dict[str, Any]]):
    counts: dict[str, int] = {}

    def event(name: str, **fields: Any) -> None:
        trace.append({"name": name, **fields})
        counts[name] = counts.get(name, 0) + 1
        if name in recipe.get("failures", []) or f"{name}:{counts[name]}" in recipe.get(
            "failures", []
        ):
            raise Error(f"synthetic {name} failure")

    class Session:
        def __init__(self, number: int) -> None:
            self.number = number

        async def run(self, query: str, parameters: dict[str, object] | None = None) -> None:
            label = next((label for label, text in QUERIES.items() if text == query), "UNKNOWN")
            event(
                label,
                session=self.number,
                query=query,
                parameters={"$js": "undefined"} if parameters is None else parameters,
            )

        async def close(self) -> None:
            event(f"close:{self.number}")

    class Driver:
        number = 0

        async def verify_connectivity(self) -> None:
            event("verify")

        async def close(self) -> None:
            event("driver.close")

        def session(self) -> Session:
            self.number += 1
            event(f"session:{self.number}")
            return Session(self.number)

    def create_driver(uri: str, user: str, password: str) -> Driver:
        event(
            "driver", uri=uri, auth={"scheme": "basic", "principal": user, "credentials": password}
        )
        return Driver()

    return create_driver, SourceLogger(trace), event


def extraction_tools(recipe: dict[str, Any], event):
    class Chunker:
        async def chunk(self, params: ChunkInput) -> list[DocumentChunk]:
            values = asdict(params)
            camel = {
                "document_id": "documentId",
                "document_title": "documentTitle",
                "category_id": "categoryId",
                "author_id": "authorId",
                "team_id": "teamId",
                "doc_status": "docStatus",
                "publish_time": "publishTime",
            }
            event("chunk", params={camel.get(key, key): value for key, value in values.items()})
            return [
                DocumentChunk(
                    chunk_id=recipe.get("chunkId", f"{recipe['doc']['id']}:{i}"),
                    document_id=recipe["doc"]["id"],
                    document_title=recipe["doc"]["title"],
                    content=f"chunk {i}",
                    heading="第二节" if i else None,
                    chunk_index=i,
                    total_chunks=recipe.get("chunkCount", 1),
                )
                for i in range(recipe.get("chunkCount", 1))
            ]

    class Extractor:
        calls = 0

        async def extract(
            self, content: str, heading: str | None, document_title: str
        ) -> ExtractionResult:
            self.calls += 1
            event(f"extract:{self.calls}", content=content, heading=heading, title=document_title)
            raw = recipe.get(
                "extraction",
                {
                    "entities": [
                        {
                            "name": "shared",
                            "type": "CONCEPT",
                            "description": "description",
                            "aliases": ["alias"],
                        },
                        {"name": "target", "type": "PRODUCT"},
                    ],
                    "relations": [
                        {"source": "shared", "target": "target", "relation": "USES", "weight": 0}
                    ],
                },
            )
            return ExtractionResult(
                entities=[ExtractedEntity(**entity) for entity in raw["entities"]],
                relations=[ExtractedRelation(**relation) for relation in raw["relations"]],
            )

    return Chunker(), Extractor()


@pytest.mark.parametrize(
    "original", SOURCE["observations"], ids=lambda item: item["recipe"]["name"]
)
async def test_original_graph_call_and_failure_sequence(
    original: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    module = importlib.import_module("knowledge_hub.modules.pipeline.graph_build")
    recipe = original["recipe"]
    trace: list[dict[str, Any]] = []
    create_driver, logger, event = driver_tools(recipe, trace)
    chunker, extractor = extraction_tools(recipe, event)
    monkeypatch.setattr(module, "create_driver", create_driver)
    monkeypatch.setattr(module, "logger", logger)
    config = recipe.get("config", {})
    service = module.GraphBuildService(
        enabled=config.get("NEO4J_ENABLED", "true") != "false",
        uri=config.get("NEO4J_URI", "bolt://localhost:7687"),
        user="neo4j",
        password="password",
        chunker=chunker,
        extractor=extractor,
        clock=SourceClock(),
    )
    doc = document(recipe["doc"])
    outcomes = []
    operation = recipe["operation"]
    actions = [
        ("initialize", service.initialize),
        (
            operation,
            {
                "build": lambda: service.build_for_document(doc),
                "batch": lambda: service.build_batch([doc, replace(doc, id="v5-graph-B")]),
                "delete": lambda: service.delete_for_document(recipe.get("deleteId", doc.id)),
            }[operation],
        ),
        ("close", service.close),
    ]
    for name, action in actions:
        try:
            value = await action()
            outcomes.append(
                {
                    "name": name,
                    "value": {"$js": "undefined"} if value is None or value is UNDEFINED else value,
                }
            )
        except Exception as error:
            outcomes.append(
                {"name": name, "error": {"name": type(error).__name__, "message": str(error)}}
            )
    assert outcomes == original["outcomes"]
    assert trace == [item for item in original["trace"] if item["name"] != "config"]


async def test_cancelled_batch_closes_build_session_and_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("knowledge_hub.modules.pipeline.graph_build")
    recipe = SOURCE["observations"][0]["recipe"]
    trace: list[dict[str, Any]] = []
    factory, logger, event = driver_tools(recipe, trace)
    chunker, _ = extraction_tools(recipe, event)
    entered = asyncio.Event()

    class WaitingExtractor:
        async def extract(self, *args: object) -> ExtractionResult:
            entered.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

    monkeypatch.setattr(module, "create_driver", factory)
    monkeypatch.setattr(module, "logger", logger)
    service = module.GraphBuildService(
        enabled=True,
        uri="bolt://localhost:7687",
        user="neo4j",
        password="password",
        chunker=chunker,
        extractor=WaitingExtractor(),
        clock=SourceClock(),
    )
    await service.initialize()
    task = asyncio.create_task(service.build_batch([document(recipe["doc"])]))
    await asyncio.wait_for(entered.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert trace[-1] == {"name": "close:2"}
    assert not any("KG 图谱构建完成" in item.get("message", "") for item in trace)
    await service.close()
