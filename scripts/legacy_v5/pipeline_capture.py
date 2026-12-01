"""Capture fixed v5 HTTP, three streams, dual storage, both ES indexes and Neo4j."""

import argparse
import asyncio
import base64
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import aio_pika
import httpx
import psycopg
from bson import json_util
from neo4j import AsyncDriver, AsyncGraphDatabase
from psycopg.rows import dict_row
from pymongo import MongoClient

from scripts.legacy_v5.launch import DATABASE, SOURCE_COMMIT, verify_source
from scripts.legacy_v5.pipeline_graph import graph_snapshot

ORIGINAL = "http://127.0.0.1:3106"
ES = "http://127.0.0.1:59200"
AMQP = "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v5"
FIRST = "# First v5 section\n\n" + "知识库 alpha beta gamma. " * 80
SECOND = "# Second v5 heading\n\nA replacement synthetic paragraph."
FAILURE = "# Failure fixture\n\n__KH_SYNTHETIC_EMBEDDING_ERROR__ __KH_SYNTHETIC_KG_ERROR__"


async def indexes(client: httpx.AsyncClient, identity: str) -> dict[str, Any]:
    chunks = await client.post(
        ES + "/kh_chunk/_search",
        json={"query": {"term": {"document_id": identity}}, "size": 100},
    )
    chunks.raise_for_status()
    document = await client.get(ES + "/kh_document/_doc/" + identity)
    if document.status_code != 404:
        document.raise_for_status()
    return {
        "chunks": sorted(
            chunks.json()["hits"]["hits"], key=lambda item: item["_source"]["chunk_index"]
        ),
        "document": document.json().get("_source"),
    }


async def await_index_state(
    client: httpx.AsyncClient, identity: str, expected_content: str | None, mode: str
) -> dict[str, Any]:
    async with asyncio.timeout(30):
        while True:
            state = await indexes(client, identity)
            document = state["document"]
            if mode == "delete" and not state["chunks"] and document is None:
                return state
            if document is not None and document.get("content") == expected_content:
                if mode in {"empty", "replay"}:
                    return state
                if mode == "failure" and not state["chunks"]:
                    return state
                if mode == "index" and state["chunks"]:
                    heading = str(expected_content).split("\n")[0].lstrip("# ")
                    if all(heading in item["_source"]["content"] for item in state["chunks"]):
                        return state
            await asyncio.sleep(0.03)


async def own_messages(probe: Any, identity: str) -> list[dict[str, Any]]:
    result = []
    while (message := await probe.get(fail=False)) is not None:
        body = json.loads(message.body)
        belongs = body.get("documentId") == identity or identity in body.get("documentIds", [])
        if belongs:
            result.append(
                {
                    "exchange": message.exchange,
                    "routingKey": message.routing_key,
                    "bodyBase64": base64.b64encode(message.body).decode(),
                    "bodySha256": hashlib.sha256(message.body).hexdigest(),
                    "body": body,
                    "contentType": message.content_type,
                    "deliveryMode": int(message.delivery_mode),
                    "headers": message.headers,
                }
            )
        await message.ack()
    return result


class Capture:
    def __init__(
        self,
        client: httpx.AsyncClient,
        probe: Any,
        pg: Any,
        mongo: Any,
        graph: AsyncDriver,
        original_log: Path,
    ) -> None:
        self.client, self.probe, self.pg, self.mongo = client, probe, pg, mongo
        self.graph = graph
        self.original_log = original_log
        self.steps: list[dict[str, Any]] = []
        self.identities: list[str] = []

    def stored(self, identity: str) -> dict[str, Any]:
        return {
            "postgres": self.pg.execute(
                "SELECT * FROM kh_document WHERE id=%s", (identity,)
            ).fetchone(),
            "mongo": self.mongo[DATABASE].document_content.find_one({"documentId": identity}),
        }

    async def request(
        self, name: str, method: str, path: str, body: Any = None, *, mode: str = "none"
    ) -> dict[str, Any]:
        started = datetime.now(UTC).isoformat()
        log_offset = self.original_log.stat().st_size
        response = await self.client.request(
            method, ORIGINAL + path, **({"json": body} if body is not None else {})
        )
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        identity = result["id"]
        if identity not in self.identities:
            self.identities.append(identity)
        messages = await own_messages(self.probe, identity)
        expected_count = 0 if mode == "none" else 3
        assert len(messages) == expected_count, (name, messages)
        state = await self.wait_for_result(identity, messages, mode)
        graph_log = await self.wait_for_graph(identity, mode, log_offset)
        graph_state = await graph_snapshot(self.graph, identity)
        self.steps.append(
            {
                "name": name,
                "kind": "http",
                "mode": mode,
                "documentId": identity,
                "request": {"method": method, "path": path, "body": body},
                "started": started,
                "finished": datetime.now(UTC).isoformat(),
                "status": response.status_code,
                "response": result,
                "responseBase64": base64.b64encode(response.content).decode(),
                "responseSha256": hashlib.sha256(response.content).hexdigest(),
                "messages": messages,
                "indexes": state,
                "graph": graph_state,
                "graphCompletionLog": graph_log,
                **self.stored(identity),
            }
        )
        print(json.dumps({"step": name, "messages": len(messages)}), flush=True)
        return result

    async def wait_for_graph(self, identity: str, mode: str, offset: int) -> str | None:
        if mode == "none":
            return None
        marker = {
            "index": "KG 图谱构建完成：documentId=",
            "failure": "KG 图谱构建完成：documentId=",
            "empty": "文档内容为空，跳过 KG：documentId=",
            "delete": "KG 图谱已删除：documentId=",
        }[mode] + identity
        async with asyncio.timeout(30):
            while True:
                raw = await asyncio.to_thread(self.original_log.read_bytes)
                for line in raw[offset:].decode("utf-8", errors="replace").splitlines():
                    if marker in line:
                        return line
                await asyncio.sleep(0.03)

    async def wait_for_result(
        self, identity: str, messages: list[dict[str, Any]], mode: str
    ) -> dict[str, Any]:
        if mode == "none":
            return await indexes(self.client, identity)
        content = None
        if mode != "delete":
            search = next(item["body"] for item in messages if item["body"]["type"] == "INDEX")
            content = search["document"]["content"]
        return await await_index_state(self.client, identity, content, mode)

    async def replay(self, exchange: Any, message: dict[str, Any], name: str) -> None:
        body = message["body"]
        identity = body["documentId"]
        await exchange.publish(
            aio_pika.Message(
                base64.b64decode(message["bodyBase64"]),
                content_type=message["contentType"],
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            ),
            routing_key=message["routingKey"],
        )
        messages = await own_messages(self.probe, identity)
        assert len(messages) == 1
        state = await await_index_state(
            self.client, identity, body["document"]["content"], "replay"
        )
        self.steps.append(
            {
                "name": name,
                "kind": "replay-index",
                "documentId": identity,
                "messages": messages,
                "indexes": state,
                "graph": await graph_snapshot(self.graph, identity),
                **self.stored(identity),
            }
        )


async def capture_steps(capture: Capture, exchange: Any) -> None:
    created = await capture.request(
        "create-draft",
        "POST",
        "/documents",
        {
            "title": "Synthetic v5 lifecycle",
            "content": FIRST,
            "categoryId": "11",
            "tags": "v5",
            "authorId": "12",
            "teamId": "13",
        },
    )
    path = "/documents/" + created["id"]
    await capture.request("publish-first", "PUT", path + "/publish", mode="index")
    original_index = next(
        item for item in capture.steps[-1]["messages"] if item["body"]["type"] == "INDEX"
    )
    await capture.request("patch-archive", "PATCH", path, {"status": 2, "content": SECOND})
    await capture.request("patch-draft", "PATCH", path, {"status": 0, "title": "Changed title"})
    await capture.request("republish", "PUT", path + "/publish", mode="index")
    await capture.request("patch-empty", "PATCH", path, {"content": ""})
    await capture.request("publish-empty", "PUT", path + "/publish", mode="empty")
    await capture.request("patch-provider-failure", "PATCH", path, {"content": FAILURE})
    await capture.request("publish-provider-failure", "PUT", path + "/publish", mode="failure")
    await capture.request("delete", "DELETE", path, mode="delete")
    await capture.replay(exchange, original_index, "late-index-after-delete")
    await capture.replay(exchange, original_index, "duplicate-index-after-delete")
    created = await capture.request(
        "create-published",
        "POST",
        "/documents",
        {"title": "Created published does not index", "content": SECOND, "status": 1},
    )
    await capture.request(
        "delete-published-creation", "DELETE", "/documents/" + created["id"], mode="delete"
    )


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--original-log", required=True, type=Path)
    parser.add_argument("--source-export", type=Path, default=Path(".local/legacy-v5"))
    parser.add_argument(
        "--manifest", type=Path, default=Path(".local/v5-source-build-manifest.json")
    )
    args = parser.parse_args()
    verify_source(args.source_export, args.manifest)
    if args.output.exists():
        raise ValueError("Choose a new append-only evidence output")
    connection = await aio_pika.connect(AMQP)
    pg = psycopg.connect(
        host="127.0.0.1",
        port=55432,
        user="kh_test",
        password="local-contract-only",
        dbname=DATABASE,
        row_factory=dict_row,
        autocommit=True,
    )
    mongo: MongoClient[Any] = MongoClient(f"mongodb://127.0.0.1:57017/{DATABASE}")
    graph = AsyncGraphDatabase.driver(
        "bolt://127.0.0.1:57687", auth=("neo4j", "local-graph-contract-only")
    )
    try:
        channel = await connection.channel()
        probe = await channel.declare_queue(
            "kh-v5-source-e2e-" + uuid4().hex, exclusive=True, auto_delete=True
        )
        await probe.bind("rag.reindex.exchange", "rag.reindex.*")
        await probe.bind("search.index.exchange", "search.index.*")
        await probe.bind("kg.graph.exchange", "kg.graph.#")
        search = await channel.get_exchange("search.index.exchange")
        async with httpx.AsyncClient(timeout=40, trust_env=False) as client:
            capture = Capture(client, probe, pg, mongo, graph, args.original_log)
            await capture_steps(capture, search)
            record = {
                "sourceCommit": SOURCE_COMMIT,
                "sourceBuildManifest": json.loads(args.manifest.read_text(encoding="utf-8")),
                "recipeSha256": hashlib.sha256(
                    await asyncio.to_thread(Path(__file__).read_bytes)
                ).hexdigest(),
                "kind": "real-original-http-pg-mongo-rabbitmq-controlled-models-es-neo4j",
                "steps": capture.steps,
            }
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as output:
                output.write(json_util.dumps(record, ensure_ascii=True, indent=2) + "\n")
            # Cleanup only this capture's explicit IDs; keep source evidence and dual-store rows.
            for identity in capture.identities:
                await client.delete(
                    ES + "/kh_document/_doc/" + identity, params={"refresh": "true"}
                )
                deleted = await client.post(
                    ES + "/kh_chunk/_delete_by_query",
                    params={"refresh": "true"},
                    json={"query": {"term": {"document_id": identity}}},
                )
                deleted.raise_for_status()
        verify_source(args.source_export, args.manifest)
        print(
            json.dumps(
                {
                    "steps": len(capture.steps),
                    "messages": sum(len(item["messages"]) for item in capture.steps),
                    "output": str(args.output),
                }
            )
        )
    finally:
        pg.close()
        mongo.close()
        await graph.close()
        await connection.close()


if __name__ == "__main__":
    asyncio.run(main())
