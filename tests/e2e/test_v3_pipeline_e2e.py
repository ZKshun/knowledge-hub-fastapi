import asyncio
import hashlib
import json
import os
from pathlib import Path
from uuid import UUID

import aio_pika
import httpx
import pytest
from sqlalchemy import select

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.storage_models import DocumentRow
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.support.v3_pipeline import (
    embedding_http,
    isolated_vhost,
    search_chunks,
    wait_for_chunks,
    wait_for_event,
)

SOURCE = json.loads(
    Path("tests/fixtures/contracts/v3/pipeline/end-to-end.json").read_text(encoding="utf-8")
)
V4_DELETE = next(
    step
    for step in json.loads(
        Path("tests/fixtures/contracts/v4/pipeline/end-to-end.json").read_text(encoding="utf-8")
    )["steps"]
    if step["name"] == "delete"
)


def compare_chunks(actual, expected, document_id):
    expected = sorted(expected, key=lambda item: item["_source"]["chunk_index"])
    assert len(actual) == len(expected)
    for current, original in zip(actual, expected, strict=True):
        value = dict(current["_source"])
        source = dict(original["_source"])
        assert value["document_id"] == document_id
        assert (
            current["_id"]
            == value["chunk_id"]
            == hashlib.sha256(f"{document_id}:{value['chunk_index']}".encode()).hexdigest()
        )
        for key in ("document_id", "chunk_id", "indexed_at", "publish_time"):
            value.pop(key)
            source.pop(key)
        assert value == source


async def observe_completion(step, client, identity, caplog):
    if step["name"] in {"publish-first", "republish"}:
        await wait_for_chunks(
            client,
            identity,
            "First synthetic section" if step["name"] == "publish-first" else "Second heading",
        )
    elif step["name"] == "publish-empty":
        await wait_for_event(caplog, identity, "Empty document content")
    elif step["name"] == "publish-provider-failure":
        await wait_for_event(caplog, identity, "RAG indexing failed")
    elif step["name"] == "delete":
        # V4 adds deletion delivery; keep the original V3 fixture immutable.
        async with asyncio.timeout(30):
            while True:
                if not await search_chunks(client, identity):
                    break
                await asyncio.sleep(0.03)


async def compare_databases(storage, identity, step):
    async with storage.postgres.sessions() as session:
        row = await session.scalar(select(DocumentRow).where(DocumentRow.id == int(identity)))
    assert row is not None
    for key in ("title", "status", "deleted", "word_count"):
        assert getattr(row, key) == step["postgres"][key]
    content = await storage.collection.find_one({"documentId": identity})
    assert content is not None
    for key in ("content", "version", "deleted", "contentLength", "contentSummary"):
        assert content.get(key) == step["mongo"].get(key)


async def replay_steps(client, probe, storage, caplog):
    identities = {}
    previous = {}
    for step in SOURCE["steps"]:
        request = step["request"]
        path = request["path"]
        for source_id, identity in identities.items():
            path = path.replace(source_id, identity)
        body = request["body"]
        response = (
            await client.request(request["method"], path, json=body)
            if body is not None
            else await client.request(request["method"], path)
        )
        assert response.status_code == step["status"]
        result = response.json()
        identity = result["id"]
        identities[step["response"]["id"]] = identity
        message = await probe.get(fail=False, timeout=5)
        assert (message is None) == (step["message"] is None)
        if message is not None:
            payload = json.loads(message.body)
            assert set(payload) == {"taskId", "type", "documentIds"}
            assert str(UUID(payload["taskId"])) == payload["taskId"]
            assert payload["type"] == "BY_DOC_IDS" and payload["documentIds"] == [identity]
            assert message.content_type == "application/json" and message.delivery_mode == 2
            await message.ack()
        await observe_completion(step, client, identity, caplog)
        chunks = await search_chunks(client, identity)
        compare_chunks(
            chunks,
            V4_DELETE["indexes"]["chunks"] if step["name"] == "delete" else step["hits"],
            identity,
        )
        if step["name"] in {
            "patch-content",
            "patch-empty",
            "publish-empty",
            "patch-provider-failure",
            "patch-after-failure",
        }:
            assert chunks == previous[identity]
        if step["name"] in {"publish-first", "republish"}:
            assert all(
                chunk["_source"]["publish_time"] == result["publishTime"] for chunk in chunks
            )
        previous[identity] = chunks
        await compare_databases(storage, identity, step)
    return list(identities.values())


async def test_original_real_publish_pipeline_and_unchanged_legacy_entry_points(storage, caplog):
    if os.environ.get("KH_RUN_PIPELINE_TESTS") != "1":
        pytest.skip("Requires isolated MQ/ES/DB and KH_RUN_PIPELINE_TESTS=1")
    async with embedding_http() as (provider, calls), isolated_vhost() as amqp:
        settings = Settings(
            rustfs_enabled=False,
            rabbitmq_enabled=True,
            rabbitmq_url=amqp,
            elasticsearch_enabled=True,
            elasticsearch_node="http://127.0.0.1:59201",
            embedding_api_key="synthetic-v3-local-only",
            embedding_base_url=provider,
            embedding_model="synthetic-v3",
            embedding_dimension=4,
        )
        app = create_app(
            settings,
            document_store=PostgresMongoDocumentStore(storage.postgres, storage.collection),
        )
        async with app.router.lifespan_context(app):
            connection = await aio_pika.connect(amqp)
            try:
                channel = await connection.channel()
                probe = await channel.declare_queue(exclusive=True, auto_delete=True)
                await probe.bind("rag.reindex.exchange", "rag.reindex.by_ids")
                async with httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                    base_url="http://test",
                ) as client:
                    # ES calls need a real transport rather than ASGITransport.
                    async with httpx.AsyncClient() as external:

                        class Client:
                            async def request(self, *args, **kwargs):
                                return await client.request(*args, **kwargs)

                            async def post(self, *args, **kwargs):
                                return await external.post(*args, **kwargs)

                        ids = await replay_steps(Client(), probe, storage, caplog)
                        for identity in ids:
                            await external.delete(
                                "http://127.0.0.1:59201/kh_document/_doc/" + identity,
                                params={"refresh": "true"},
                            )
                            response = await external.post(
                                "http://127.0.0.1:59201/kh_chunk/_delete_by_query?refresh=true",
                                json={"query": {"term": {"document_id": identity}}},
                            )
                            response.raise_for_status()
                assert len(calls) == 4
            finally:
                await connection.close()
