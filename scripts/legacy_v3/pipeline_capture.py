"""Observe the fixed original HTTP -> RabbitMQ -> embeddings -> ES pipeline."""

import argparse
import asyncio
import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import aio_pika
import httpx
import psycopg
from bson import json_util
from psycopg.rows import dict_row
from pymongo import MongoClient

from scripts.legacy_v3.launch import DATABASE, SOURCE_COMMIT, verify_source

ORIGINAL = "http://127.0.0.1:3104"
ES = "http://127.0.0.1:59200"
AMQP = "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v3"
FIRST_CONTENT = "# First synthetic section\n\n" + "知识库 alpha beta gamma. " * 80
SECOND_CONTENT = "# Second heading\n\nA replacement synthetic paragraph."
FAILURE_CONTENT = "# Failure fixture\n\n__KH_SYNTHETIC_EMBEDDING_ERROR__"


async def hits(client: httpx.AsyncClient, document_id: str) -> list[dict[str, Any]]:
    response = await client.post(
        ES + "/kh_chunk/_search",
        json={
            "query": {"term": {"document_id": document_id}},
            "size": 100,
        },
    )
    response.raise_for_status()
    return sorted(response.json()["hits"]["hits"], key=lambda hit: hit["_id"])


async def wait_hits(client: httpx.AsyncClient, document_id: str, text: str) -> list[dict[str, Any]]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        found = await hits(client, document_id)
        if found and all(text in item["_source"]["content"] for item in found):
            return found
        await asyncio.sleep(0.05)
    raise TimeoutError("Original pipeline did not produce expected synthetic chunks")


async def wait_log(log: Path, marker: str) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if marker in await asyncio.to_thread(log.read_text, encoding="utf-8", errors="replace"):
            return
        await asyncio.sleep(0.05)
    raise TimeoutError(f"Missing original completion event: {marker}")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-export", type=Path, default=Path(".local/legacy-v3"))
    parser.add_argument(
        "--manifest", type=Path, default=Path(".local/v3-source-build-manifest.json")
    )
    parser.add_argument("--log", type=Path, default=Path(".local/v3-original-server.log"))
    parser.add_argument("--error-log", type=Path, default=Path(".local/v3-original-server.err.log"))
    args = parser.parse_args()
    verify_source(args.source_export, args.manifest)
    if args.output.exists():
        raise ValueError("Evidence is append-only; choose a new output")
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
    steps = []
    ids: list[str] = []
    try:
        channel = await connection.channel()
        probe = await channel.declare_queue(
            "kh-v3-source-e2e-" + uuid4().hex, exclusive=True, auto_delete=True
        )
        await probe.bind("rag.reindex.exchange", "rag.reindex.by_ids")
        async with httpx.AsyncClient(timeout=40) as client:

            async def request(
                name: str, method: str, path: str, body: object = None, *, published: bool = False
            ) -> dict[str, Any]:
                started = datetime.now(UTC).isoformat()
                response = (
                    await client.request(method, ORIGINAL + path, json=body)
                    if body is not None
                    else await client.request(method, ORIGINAL + path)
                )
                response.raise_for_status()
                result: dict[str, Any] = response.json()
                document_id = result["id"]
                if document_id not in ids:
                    ids.append(document_id)
                message = await probe.get(fail=False, timeout=5)
                if published and message is None:
                    raise AssertionError("Source publish did not reach the probe binding")
                if not published and message is not None:
                    raise AssertionError("Source non-publish unexpectedly sent a message")
                recorded_message = None
                if message is not None:
                    recorded_message = {
                        "body": message.body.decode(),
                        "contentType": message.content_type,
                        "deliveryMode": int(message.delivery_mode),
                        "headers": message.headers,
                    }
                    await message.ack()
                if name in {"publish-first", "republish"}:
                    await wait_hits(
                        client,
                        document_id,
                        "First synthetic section" if name == "publish-first" else "Second heading",
                    )
                if name == "publish-empty":
                    await wait_log(args.log, "文档内容为空，跳过 RAG：documentId=" + document_id)
                if name == "publish-provider-failure":
                    await wait_log(args.error_log, "RAG 索引失败：documentId=" + document_id)
                metadata = pg.execute(
                    "SELECT * FROM kh_document WHERE id=%s", (document_id,)
                ).fetchone()
                content = mongo[DATABASE].document_content.find_one({"documentId": document_id})
                entry = {
                    "name": name,
                    "request": {"method": method, "path": path, "body": body},
                    "started": started,
                    "finished": datetime.now(UTC).isoformat(),
                    "status": response.status_code,
                    "response": result,
                    "responseSha256": hashlib.sha256(response.content).hexdigest(),
                    "message": recorded_message,
                    "postgres": metadata,
                    "mongo": content,
                    "hits": await hits(client, document_id),
                }
                steps.append(entry)
                return result

            created = await request(
                "create-draft",
                "POST",
                "/documents",
                {
                    "title": "Synthetic pipeline lifecycle",
                    "content": FIRST_CONTENT,
                    "categoryId": "11",
                    "authorId": "12",
                    "teamId": "13",
                },
            )
            path = "/documents/" + created["id"]
            await request("publish-first", "PUT", path + "/publish", published=True)
            await request("patch-content", "PATCH", path, {"content": SECOND_CONTENT})
            await request("republish", "PUT", path + "/publish", published=True)
            await request("patch-empty", "PATCH", path, {"content": " \n\ufeff"})
            await request("publish-empty", "PUT", path + "/publish", published=True)
            await request("patch-provider-failure", "PATCH", path, {"content": FAILURE_CONTENT})
            await request("publish-provider-failure", "PUT", path + "/publish", published=True)
            await request("patch-after-failure", "PATCH", path, {"content": SECOND_CONTENT})
            await request("republish", "PUT", path + "/publish", published=True)
            await request("delete", "DELETE", path)
            await request(
                "create-published",
                "POST",
                "/documents",
                {
                    "title": "Published creation does not index",
                    "content": SECOND_CONTENT,
                    "status": 1,
                },
            )
        record = {
            "sourceCommit": SOURCE_COMMIT,
            "sourceBuildManifest": json.loads(args.manifest.read_text(encoding="utf-8")),
            "kind": "real-original-http-pg-mongo-rabbitmq-synthetic-embedding-es",
            "steps": steps,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json_util.dumps(record, ensure_ascii=True, indent=2) + "\n")
        print(
            json.dumps(
                {
                    "steps": len(steps),
                    "messages": sum(item["message"] is not None for item in steps),
                    "source": str(args.output),
                }
            )
        )
    finally:
        pg.close()
        mongo.close()
        await connection.close()


if __name__ == "__main__":
    asyncio.run(main())
