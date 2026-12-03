import base64
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import aio_pika
import httpx
import pytest
from neo4j import AsyncGraphDatabase

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from scripts.legacy_v7.pipeline_launch import SECRET
from tests.e2e.test_v5_pipeline_e2e import ES, await_graph, await_state, check_messages
from tests.support.v3_pipeline import embedding_http, isolated_vhost
from tests.support.v5_pipeline import chat_http
from tests.support.v7_pipeline import Correspondence, authenticate, identity_snapshot
from tests.support.v9_legacy_permissions import (
    assert_original_seed,
    new_tables_snapshot,
    pipeline_expected,
)

FIXTURES = Path("tests/fixtures/contracts/v7/pipeline")


def stored_index_state(state):
    return {
        **state,
        "chunks": [
            {key: value for key, value in hit.items() if key != "_score"} for hit in state["chunks"]
        ],
    }


def check_retained_state(step, identity, state, graph, previous, previous_graph):
    if identity not in previous:
        return
    state, before = stored_index_state(state), stored_index_state(previous[identity])
    if not step["messages"]:
        assert state == before, step["name"]
    if not step["messages"] or step.get("mode") == "empty":
        assert graph == previous_graph[identity], step["name"]
    if step.get("mode") == "empty":
        assert state["chunks"] == before["chunks"]


async def replay_steps(source, client, external, probe, exchange, storage, graph, observer=None):
    correspondence = Correspondence()
    tokens, identity_after = await authenticate(source, client, storage, correspondence)
    previous, previous_graph, snapshots, first_index = {}, {}, {}, {}
    for step in source["steps"]:
        started = datetime.now(UTC)
        response = None
        if step["kind"] == "http":
            request = step["request"]
            result = await client.request(
                request["method"],
                correspondence.replace_ids(request["path"]),
                headers={"authorization": "Bearer " + tokens[request["actor"]]},
                **({"json": request["body"]} if request["body"] is not None else {}),
            )
            assert result.status_code == step["status"], (step["name"], result.text)
            assert result.headers.get("content-type") == step["contentType"]
            response = result.json() if result.content else None
            if step["documentId"] not in correspondence.ids:
                correspondence.bind(step["documentId"], response["id"])
            identity = correspondence.ids[step["documentId"]]
        else:
            identity = correspondence.ids[step["documentId"]]
            await exchange.publish(
                aio_pika.Message(
                    first_index[identity], content_type="application/json", delivery_mode=2
                ),
                routing_key="search.index.document",
            )
        finished = datetime.now(UTC)
        await correspondence.storage(storage, identity, step, started, finished)
        if step["kind"] == "http":
            correspondence.response(response, step["response"])
        document_response = (
            response if isinstance(response, dict) and "publishTime" in response else None
        )
        snapshot, message = await check_messages(
            probe, correspondence.message_step(step), identity, document_response
        )
        if step["kind"] == "replay-index":
            assert message == first_index[identity]
        if snapshot is not None:
            snapshots[identity] = snapshot
            first_index.setdefault(identity, message)
        state = await await_state(
            external,
            identity,
            correspondence.index_step(step),
            snapshots.get(identity),
            previous.get(identity),
        )
        current_graph = await await_graph(graph, identity, correspondence.graph_step(step))
        check_retained_state(step, identity, state, current_graph, previous, previous_graph)
        if step.get("mode") == "index":
            assert snapshot is not None
            assert all(
                item["_source"]["publish_time"] == snapshot["publishTime"]
                for item in state["chunks"]
            )
        previous[identity], previous_graph[identity] = state, current_graph
        if observer is not None:
            await observer(step, identity, state, current_graph)
    assert await identity_snapshot(storage) == identity_after
    return list(previous)


@pytest.mark.parametrize("mode", ["default", "no-review"])
async def test_original_v7_two_review_modes_and_three_pipelines(storage, mode):
    if (
        os.environ.get("KH_RUN_PIPELINE_TESTS") != "1"
        or os.environ.get("KH_RUN_GRAPH_NEO4J_TESTS") != "1"
    ):
        pytest.skip("Requires isolated MQ/ES/DB/Neo4j and both pipeline/graph switches")
    source = pipeline_expected(json.loads((FIXTURES / f"{mode}.json").read_text("utf-8")))
    new_tables = await assert_original_seed(storage)
    async with (
        embedding_http() as (provider, calls),
        chat_http() as (chat_provider, chat_calls),
        isolated_vhost() as amqp,
        AsyncGraphDatabase.driver(
            "bolt://127.0.0.1:57688", auth=("neo4j", "local-graph-contract-only")
        ) as graph,
    ):
        settings = Settings(
            jwt_secret=SECRET,
            rustfs_enabled=False,
            document_require_approval="false" if mode == "no-review" else "true",
            rabbitmq_enabled=True,
            rabbitmq_url=amqp,
            elasticsearch_enabled=True,
            elasticsearch_node=ES,
            embedding_api_key="synthetic-v7-local-only",
            embedding_base_url=provider,
            embedding_model="synthetic-v7",
            embedding_dimension=4,
            openai_api_key="synthetic-v7-chat-local-only",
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
            for name, key in (
                ("rag.reindex.exchange", "rag.reindex.*"),
                ("search.index.exchange", "search.index.*"),
                ("kg.graph.exchange", "kg.graph.#"),
            ):
                await probe.bind(name, key)
            exchange = await channel.get_exchange("search.index.exchange")
            async with (
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                    base_url="http://test",
                ) as client,
                httpx.AsyncClient(trust_env=False) as external,
            ):
                identities = await replay_steps(
                    source, client, external, probe, exchange, storage, graph
                )
                assert await new_tables_snapshot(storage) == new_tables
                for identity in identities:
                    await external.delete(
                        ES + "/kh_document/_doc/" + identity, params={"refresh": "true"}
                    )
                    result = await external.post(
                        ES + "/kh_chunk/_delete_by_query",
                        params={"refresh": "true"},
                        json={"query": {"term": {"document_id": identity}}},
                    )
                    result.raise_for_status()
            expected_chat = [
                json.loads(line)["body"]
                for line in (FIXTURES / f"{mode}-chat-requests.jsonl")
                .read_text("utf-8")
                .splitlines()
            ]
            assert chat_calls == expected_chat
            assert len(calls) == (3 if mode == "default" else 6)


def test_original_v7_pipeline_provenance_and_raw_messages():
    manifest = json.loads((FIXTURES / "manifest.json").read_text("utf-8"))
    for path, digest in manifest["files"].items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    for mode, count, messages in (("default", 20, 18), ("no-review", 16, 35)):
        source = json.loads((FIXTURES / f"{mode}.json").read_text("utf-8"))
        assert (
            source["sourceCommit"]
            == manifest["sourceCommit"]
            == "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
        )
        assert len(source["steps"]) == count
        assert sum(len(step["messages"]) for step in source["steps"]) == messages
        for path, digest in source["recipeHashes"].items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
        for auth in source["authentication"]:
            raw = base64.b64decode(auth["responseBase64"])
            assert hashlib.sha256(raw).hexdigest() == auth["responseSha256"]
            assert json.loads(raw) == auth["response"]
        for step in source["steps"]:
            if step["kind"] == "http":
                raw = base64.b64decode(step["responseBase64"])
                assert hashlib.sha256(raw).hexdigest() == step["responseSha256"]
                assert (json.loads(raw) if raw else None) == step["response"]
            for message in step["messages"]:
                raw = base64.b64decode(message["bodyBase64"])
                assert hashlib.sha256(raw).hexdigest() == message["bodySha256"]
                assert json.loads(raw) == message["body"]
