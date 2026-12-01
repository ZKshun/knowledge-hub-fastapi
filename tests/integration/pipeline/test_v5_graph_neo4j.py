"""Replay original graph side effects against the separate real Neo4j instance."""

import json
import logging
import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, LiteralString, cast

import pytest
from neo4j import AsyncGraphDatabase
from neo4j.time import DateTime

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.neo4j.client import bolt_value, create_driver
from knowledge_hub.modules.pipeline.graph_build import GraphBuildService
from knowledge_hub.modules.pipeline.models import (
    ChunkInput,
    DocumentChunk,
    ExtractedEntity,
    ExtractedRelation,
    ExtractionResult,
    PipelineDocument,
)

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v5/graph"
SOURCE = json.loads((ARCHIVE / "real.json").read_text(encoding="utf-8"))
PREFIX = SOURCE["prefix"]


def node_uri() -> str:
    if os.environ.get("KH_RUN_GRAPH_NEO4J_TESTS") != "1":
        pytest.skip("Requires dedicated Neo4j and KH_RUN_GRAPH_NEO4J_TESTS=1")
    return os.environ.get("KH_TEST_NEO4J_URI", "bolt://127.0.0.1:57688")


class FixedClock:
    def now(self) -> datetime:
        return datetime.fromisoformat(SOURCE["clock"])


class Chunker:
    async def chunk(self, params: ChunkInput) -> list[DocumentChunk]:
        return [
            DocumentChunk(
                chunk_id=params.document_id + ":0",
                document_id=params.document_id,
                document_title=params.document_title,
                content="synthetic chunk",
                heading=None,
                chunk_index=0,
                total_chunks=1,
            )
        ]


class Extractor:
    mode = "normal"

    async def extract(
        self, content: str, heading: str | None, document_title: str
    ) -> ExtractionResult:
        if self.mode == "extract_failure":
            raise RuntimeError("synthetic extraction failure")
        changed = self.mode == "changed"
        return ExtractionResult(
            entities=[
                ExtractedEntity(
                    name=PREFIX + "shared",
                    type="PRODUCT" if changed else "CONCEPT",
                    description="" if changed else "first description",
                    aliases=["new alias" if changed else "first alias"],
                ),
                ExtractedEntity(name=PREFIX + "target", type="CONCEPT", description="target"),
            ],
            relations=[
                ExtractedRelation(
                    source=PREFIX + "shared",
                    target=PREFIX + "target",
                    relation="REQUIRES" if changed else "USES",
                    weight=0.75 if changed else 0,
                )
            ],
        )


def comparable(value: Any) -> Any:
    if isinstance(value, DateTime):
        return {"$neo4j": "DateTime"}
    if isinstance(value, dict):
        if value.get("$neo4j") == "DateTime":
            assert value["value"]
            return {"$neo4j": "DateTime"}
        return {key: comparable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [comparable(item) for item in value]
    return value


async def check_action(original, action) -> None:
    try:
        actual = await action()
    except Exception as error:
        assert type(error).__name__ == original["error"]["name"]
        assert str(error) == original["error"]["message"]
    else:
        assert ({"$js": "undefined"} if actual is None else actual) == original["result"]


async def test_real_graph_matches_original_ten_operations_and_commit() -> None:
    uri = node_uri()
    admin = AsyncGraphDatabase.driver(uri, auth=("neo4j", "local-graph-contract-only"))
    extractor = Extractor()
    service = GraphBuildService(
        enabled=True,
        uri=uri,
        user="neo4j",
        password="local-graph-contract-only",
        chunker=Chunker(),
        extractor=extractor,
        clock=FixedClock(),
    )
    doc = PipelineDocument(
        id=DocumentId(PREFIX + "A"), title="Synthetic graph A", content="body", status=1
    )

    async def query(text: str, **parameters: object) -> list[dict[str, Any]]:
        async with admin.session() as session:
            result = await session.run(cast(LiteralString, text), parameters)
            return [record.data() async for record in result]

    async def cleanup() -> None:
        await query(
            "MATCH (n) WHERE coalesce(n.id,n.chunkId,n.name,'') STARTS WITH $prefix DETACH DELETE n",
            prefix=PREFIX,
        )

    async def snapshot(name: str) -> dict[str, Any]:
        nodes = await query(
            "MATCH (n) WHERE coalesce(n.id,n.chunkId,n.name,'') STARTS WITH $prefix RETURN labels(n) AS labels, properties(n) AS properties ORDER BY labels(n), coalesce(n.id,n.chunkId,n.name)",
            prefix=PREFIX,
        )
        edges = await query(
            "MATCH (a)-[r]->(b) WHERE coalesce(a.id,a.chunkId,a.name,'') STARTS WITH $prefix RETURN coalesce(a.id,a.chunkId,a.name) AS source, type(r) AS type, coalesce(b.id,b.chunkId,b.name) AS target, properties(r) AS properties ORDER BY source,type,target",
            prefix=PREFIX,
        )
        return {"name": name, "nodes": nodes, "edges": edges}

    actions = [
        lambda: service.build_for_document(doc),
        lambda: service.build_for_document(replace(doc, content=" \n")),
        lambda: service.build_for_document(
            replace(doc, id=DocumentId(PREFIX + "B"), title="Synthetic graph B")
        ),
        lambda: service.build_for_document(doc),
        lambda: service.delete_for_document(doc.id),
        lambda: service.delete_for_document(PREFIX + "missing"),
        lambda: service.build_for_document(replace(doc, publish_time="invalid")),
        lambda: service.build_for_document(doc),
        lambda: service.delete_for_document(PREFIX + "B"),
        lambda: service.delete_for_document(doc.id),
    ]
    try:
        await cleanup()
        await service.initialize()
        await query("CREATE (:KnowledgeEntity {name: $name})", name=PREFIX + "orphan")
        for index, (original, action) in enumerate(zip(SOURCE["operations"], actions, strict=True)):
            if index == 3:
                extractor.mode = "changed"
            if index == 5:
                await query("CREATE (:KnowledgeEntity {name: $name})", name=PREFIX + "orphan2")
            if index == 7:
                extractor.mode = "extract_failure"
            await check_action(original, action)
            assert comparable(await snapshot(original["name"])) == comparable(
                SOURCE["snapshots"][index]
            )

        for item in SOURCE["numberTypes"]:
            output = await query(
                "RETURN valueType($value) AS type, $value AS value", value=bolt_value(item["input"])
            )
            assert output == [item["output"]]
        driver = create_driver(uri, "neo4j", "local-graph-contract-only")
        session = driver.session()
        try:
            await session.run("CREATE (:GraphCommitProbe {id: $id})", {"id": PREFIX + "commit"})
            rows = await query(
                "MATCH (n:GraphCommitProbe {id: $id}) RETURN count(n) AS count",
                id=PREFIX + "commit",
            )
            assert rows == [{"count": SOURCE["commitBeforeClose"]}] == [{"count": 1}]
        finally:
            await session.close()
            await driver.close()
    finally:
        await service.close()
        await cleanup()
        await admin.close()


async def test_real_authentication_failure_matches_original_disable_and_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    uri = node_uri()
    original = json.loads((ARCHIVE / "config.json").read_text(encoding="utf-8"))["authentication"]
    caplog.set_level(logging.INFO, logger="knowledge_hub.modules.pipeline.graph_build")
    service = GraphBuildService(
        enabled=True,
        uri=uri,
        user="neo4j",
        password="wrong-synthetic-password",
        chunker=Chunker(),
        extractor=Extractor(),
    )
    try:
        await service.initialize()
        result = await service.build_for_document(
            PipelineDocument(
                id=DocumentId("v5-config-probe"), title="Synthetic", content="synthetic", status=1
            )
        )
        assert result == original["result"] == 0
        assert service._driver is None
        records = [
            record.getMessage()
            for record in caplog.records
            if record.name == "knowledge_hub.modules.pipeline.graph_build"
        ]
        assert records == [message for _, message in original["logs"]]
    finally:
        await service.close()
