import asyncio
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
from uuid import UUID

import aio_pika
import httpx
import pytest
from neo4j import AsyncGraphDatabase
from neo4j.time import DateTime
from sqlalchemy import select

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.storage_models import DocumentRow
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from scripts.legacy_v5.pipeline_graph import graph_snapshot
from tests.support.v3_pipeline import embedding_http, isolated_vhost
from tests.support.v5_pipeline import chat_http

SOURCE = json.loads(Path("tests/fixtures/contracts/v5/pipeline/end-to-end.json").read_text("utf-8"))
ORIGINAL_CHAT_REQUESTS = [
    json.loads(line)["body"]
    for line in Path("tests/fixtures/contracts/v5/pipeline/chat-requests.jsonl")
    .read_text("utf-8")
    .splitlines()
]
ES = "http://127.0.0.1:59201"
DATES = {"publishTime", "createdAt", "updatedAt"}


def normalize_graph(state, identity):
    chunk_ids = {}
    for row in state["chunks"]:
        chunk = row["chunk"]
        index = int(chunk["chunkIndex"])
        digest = hashlib.sha256(f"{identity}:{index}".encode()).hexdigest()
        assert chunk["chunkId"] == digest
        chunk_ids[digest] = f"<chunk-{index}>"

    def normalized(value, key=None):
        if key in {"createdAt", "updatedAt"}:
            if isinstance(value, dict):
                assert set(value) == {"$neo4jDateTime"}
                DateTime.from_iso_format(value["$neo4jDateTime"])
                return "<neo4j-datetime>"
            assert isinstance(value, str) and value.endswith("Z")
            datetime.fromisoformat(value)
            return "<application-iso>"
        if key in {"id", "documentId"}:
            assert value == identity
            return "<document-id>"
        if key == "chunkId":
            return chunk_ids[value]
        if isinstance(value, dict):
            return {name: normalized(item, name) for name, item in value.items()}
        if isinstance(value, list):
            return [normalized(item) for item in value]
        return type(value).__name__, value

    return normalized(state)


async def await_graph(driver, identity, step):
    expected = normalize_graph(step["graph"], step["documentId"])
    async with asyncio.timeout(30):
        while True:
            actual = await graph_snapshot(driver, identity)
            try:
                assert normalize_graph(actual, identity) == expected
                async with driver.session() as session:
                    result = await session.run(
                        "MATCH (c:DocumentChunk {documentId:$id}) RETURN count(c) AS count",
                        id=identity,
                    )
                    row = await result.single(strict=True)
                    assert row["count"] == len(step["graph"]["chunks"])
                return actual
            except (AssertionError, KeyError):
                await asyncio.sleep(0.025)


def assert_snapshot(actual, original, identity):
    assert set(actual) == set(original)
    assert actual["id"] == identity
    for key, value in original.items():
        if key == "id":
            continue
        if key in DATES and value is not None:
            assert isinstance(actual[key], str) and actual[key].endswith("Z")
            datetime.fromisoformat(actual[key])
        else:
            assert actual[key] == value


async def index_state(client, identity):
    response = await client.post(
        ES + "/kh_chunk/_search", json={"query": {"term": {"document_id": identity}}, "size": 100}
    )
    response.raise_for_status()
    document = await client.get(ES + "/kh_document/_doc/" + identity)
    assert document.status_code in {200, 404}
    return {
        "chunks": sorted(
            response.json()["hits"]["hits"], key=lambda item: item["_source"]["chunk_index"]
        ),
        "document": document.json().get("_source"),
        "version": document.json().get("_version", 0),
    }


def assert_chunks(actual, original, identity):
    assert len(actual) == len(original)
    for current, source in zip(actual, original, strict=True):
        value, expected = dict(current["_source"]), dict(source["_source"])
        assert value["document_id"] == identity
        assert (
            current["_id"]
            == value["chunk_id"]
            == hashlib.sha256(f"{identity}:{value['chunk_index']}".encode()).hexdigest()
        )
        for key in ("document_id", "chunk_id", "indexed_at", "publish_time"):
            assert key in value and key in expected
            value.pop(key)
            expected.pop(key)
        assert value == expected


async def await_state(client, identity, step, snapshot, previous):
    expected = step["indexes"]
    async with asyncio.timeout(30):
        while True:
            actual = await index_state(client, identity)
            try:
                assert_chunks(actual["chunks"], expected["chunks"], identity)
                if expected["document"] is None:
                    assert actual["document"] is None
                else:
                    data = dict(actual["document"] or {})
                    indexed_at = data.pop("indexedAt")
                    assert indexed_at.endswith("Z")
                    datetime.fromisoformat(indexed_at)
                    assert data == snapshot
                if step["name"] == "duplicate-index-after-delete":
                    assert actual["version"] > previous["version"]
                return actual
            except (AssertionError, KeyError):
                await asyncio.sleep(0.025)


async def check_databases(storage, identity, step):
    async with storage.postgres.sessions() as session:
        row = await session.scalar(select(DocumentRow).where(DocumentRow.id == int(identity)))
    assert row is not None
    for key in (
        "title",
        "status",
        "deleted",
        "word_count",
        "category_id",
        "author_id",
        "team_id",
        "tags",
        "is_public",
    ):
        assert getattr(row, key) == step["postgres"][key]
    content = await storage.collection.find_one({"documentId": identity})
    assert content is not None and str(content["_id"]) == row.content_id
    for key in ("content", "version", "deleted", "contentLength", "contentSummary"):
        assert content.get(key) == step["mongo"].get(key)


async def check_messages(probe, step, identity, response):
    messages = []
    for _expected in step["messages"]:
        message = await probe.get(fail=False)
        assert message is not None
        messages.append(message)
    assert await probe.get(fail=False) is None
    actual_by_route = {(message.exchange, message.routing_key): message for message in messages}
    assert len(actual_by_route) == len(messages)
    assert set(actual_by_route) == {
        (item["exchange"], item["routingKey"]) for item in step["messages"]
    }
    snapshot, index_message = None, None
    for expected in step["messages"]:
        source = expected["body"]
        message = actual_by_route[expected["exchange"], expected["routingKey"]]
        body = json.loads(message.body)
        assert list(body) == list(source)
        assert body["type"] == source["type"]
        assert str(UUID(body["taskId"])) == body["taskId"]
        assert message.exchange == expected["exchange"]
        assert message.routing_key == expected["routingKey"]
        assert message.content_type == expected["contentType"]
        assert int(message.delivery_mode) == expected["deliveryMode"]
        assert message.headers == expected["headers"]
        assert body.get("documentIds", [identity]) == [identity]
        assert body.get("documentId", identity) == identity
        if body["type"] == "INDEX":
            snapshot, index_message = body["document"], message.body
            assert_snapshot(snapshot, source["document"], identity)
            if response is not None:
                assert {key: snapshot[key] for key in DATES} == {
                    key: response[key] for key in DATES
                }
        await message.ack()
    if len(messages) == 3:
        assert len({json.loads(item.body)["taskId"] for item in messages}) == 3
    return snapshot, index_message


async def replay_http(client, step, identities):
    request = step["request"]
    path = request["path"]
    for original, identity in identities.items():
        path = path.replace(original, identity)
    result = await client.request(
        request["method"],
        path,
        **({"json": request["body"]} if request["body"] is not None else {}),
    )
    assert result.status_code == step["status"]
    response = result.json()
    identity = response["id"]
    identities[step["documentId"]] = identity
    assert set(response) == set(step["response"])
    for key in ("title", "content", "status", "deleted"):
        if key in response:
            assert response[key] == step["response"][key]
    return identity, response


async def replay_steps(client, external, probe, exchange, storage, graph):
    identities, previous, snapshots, first_index = {}, {}, {}, {}
    previous_graph = {}
    for step in SOURCE["steps"]:
        response = None
        if step["kind"] == "http":
            identity, response = await replay_http(client, step, identities)
        else:
            identity = identities[step["documentId"]]
            await exchange.publish(
                aio_pika.Message(
                    first_index[identity], content_type="application/json", delivery_mode=2
                ),
                routing_key="search.index.document",
            )
        snapshot, message = await check_messages(probe, step, identity, response)
        if step["kind"] == "replay-index":
            assert message == first_index[identity]
        if snapshot is not None:
            snapshots[identity] = snapshot
            first_index.setdefault(identity, message)
        state = await await_state(
            external, identity, step, snapshots.get(identity), previous.get(identity)
        )
        current_graph = await await_graph(graph, identity, step)
        if (not step["messages"] or step["name"] == "publish-empty") and identity in previous_graph:
            assert current_graph == previous_graph[identity]
        previous_graph[identity] = current_graph
        if not step["messages"] and identity in previous:
            assert state == previous[identity]
        if step["name"] == "publish-empty":
            assert state["chunks"] == previous[identity]["chunks"]
        if step["name"] in {"publish-first", "republish"}:
            assert all(
                item["_source"]["publish_time"] == response["publishTime"]
                for item in state["chunks"]
            )
        previous[identity] = state
        await check_databases(storage, identity, step)
    return list(identities.values())


async def test_original_v5_three_pipelines_graph_and_extraction_failure(storage):
    if (
        os.environ.get("KH_RUN_PIPELINE_TESTS") != "1"
        or os.environ.get("KH_RUN_GRAPH_NEO4J_TESTS") != "1"
    ):
        pytest.skip("Requires isolated MQ/ES/DB/Neo4j and both pipeline/graph switches")
    async with (
        embedding_http() as (provider, calls),
        chat_http() as (chat_provider, chat_calls),
        isolated_vhost() as amqp,
        AsyncGraphDatabase.driver(
            "bolt://127.0.0.1:57688", auth=("neo4j", "local-graph-contract-only")
        ) as graph,
    ):
        settings = Settings(
            rustfs_enabled=False,
            rabbitmq_enabled=True,
            rabbitmq_url=amqp,
            elasticsearch_enabled=True,
            elasticsearch_node=ES,
            embedding_api_key="synthetic-v5-local-only",
            embedding_base_url=provider,
            embedding_model="synthetic-v5",
            embedding_dimension=4,
            openai_api_key="synthetic-v5-chat-local-only",
            openai_base_url=chat_provider,
            model_name="qwen-plus",
            neo4j_enabled=True,
            neo4j_uri="bolt://127.0.0.1:57688",
            neo4j_user="neo4j",
            neo4j_password="local-graph-contract-only",
        )
        app = create_app(
            settings,
            document_store=PostgresMongoDocumentStore(storage.postgres, storage.collection),
        )
        async with app.router.lifespan_context(app), await aio_pika.connect(amqp) as connection:
            channel = await connection.channel()
            probe = await channel.declare_queue(exclusive=True, auto_delete=True)
            await probe.bind("rag.reindex.exchange", "rag.reindex.*")
            await probe.bind("search.index.exchange", "search.index.*")
            await probe.bind("kg.graph.exchange", "kg.graph.#")
            exchange = await channel.get_exchange("search.index.exchange")
            async with (
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                    base_url="http://test",
                ) as client,
                httpx.AsyncClient(trust_env=False) as external,
            ):
                identities = await replay_steps(client, external, probe, exchange, storage, graph)
                for identity in identities:
                    await external.delete(
                        ES + "/kh_document/_doc/" + identity, params={"refresh": "true"}
                    )
                    response = await external.post(
                        ES + "/kh_chunk/_delete_by_query",
                        params={"refresh": "true"},
                        json={"query": {"term": {"document_id": identity}}},
                    )
                    response.raise_for_status()
            assert len(calls) == 3
            assert len(chat_calls) == 5
            assert chat_calls == ORIGINAL_CHAT_REQUESTS


def test_original_v5_pipeline_capture_and_helpers_are_unchanged():
    manifest = json.loads(
        Path("tests/fixtures/contracts/v5/pipeline/manifest.json").read_text("utf-8")
    )
    assert manifest["sourceCommit"] == SOURCE["sourceCommit"]
    assert SOURCE["sourceCommit"] == "bb867d5e75d1c62d0d25243dd2f636492663b0fa"
    for name, digest in manifest["files"].items():
        assert hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest
    assert len(SOURCE["steps"]) == 14
    assert sum(len(step["messages"]) for step in SOURCE["steps"]) == 20
