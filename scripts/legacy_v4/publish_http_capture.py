"""Original v4 HTTP/PG/Mongo plus copied messages from an exclusive probe queue."""

import argparse
import asyncio
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import aio_pika
import httpx
import psycopg
from bson import ObjectId, json_util
from bson.codec_options import DatetimeConversion
from pymongo import MongoClient

from scripts.legacy_v4.launch import DATABASE, SOURCE_COMMIT, verify_source
from tests.support.v4_publish_evidence import DIRECT, direct_input

RECIPE = Path(__file__)
ROOT = RECIPE.resolve().parents[2]
HTTP = "http://127.0.0.1:3105"
AMQP = "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v4"


class Capture:
    def __init__(
        self,
        client: httpx.AsyncClient,
        probe: aio_pika.abc.AbstractQueue,
        pg: Any,
        collection: Any,
        observations: list[dict[str, Any]],
    ) -> None:
        self.client = client
        self.probe = probe
        self.pg = pg
        self.collection = collection
        self.observations = observations

    async def messages(self, document_id: str) -> list[dict[str, object]]:
        result: list[dict[str, object]] = []
        # Copies are separate from the application's consumer queues.
        # Two confirms normally precede HTTP return; source first-reject
        # can return while its RAG sibling is still completing.
        deadline = asyncio.get_running_loop().time() + 0.3
        while asyncio.get_running_loop().time() < deadline:
            message = await self.probe.get(fail=False, timeout=3)
            if message is None:
                await asyncio.sleep(0.02)
                continue
            body = json.loads(message.body)
            ids = body.get("documentIds", [body.get("documentId")])
            if any(str(value).lstrip("0") == document_id.lstrip("0") for value in ids):
                result.append(
                    {
                        "exchange": message.exchange,
                        "routingKey": message.routing_key,
                        "bodyHex": message.body.hex(),
                        "contentType": message.content_type,
                        "deliveryMode": message.delivery_mode,
                    }
                )
            await message.ack()
        return result

    def snapshot(self, document_id: str, content_id: str) -> dict[str, object]:
        row = self.pg.execute(
            "SELECT to_jsonb(d)::text FROM kh_document d WHERE id=%s", (int(document_id),)
        ).fetchone()
        return {
            "postgres": json.loads(row[0]) if row else None,
            "mongoEjson": json_util.dumps(
                self.collection.find_one({"_id": ObjectId(content_id)}),
                json_options=json_util.CANONICAL_JSON_OPTIONS,
            ),
        }

    async def observe(
        self,
        name: str,
        method: str,
        path: str,
        document: dict[str, Any],
        body: object = None,
        recipe: object = None,
    ) -> None:
        before = self.snapshot(document["id"], document["contentId"])
        started = datetime.now(UTC).isoformat()
        response = (
            await self.client.request(method, path, json=body)
            if body is not None
            else await self.client.request(method, path)
        )
        finished = datetime.now(UTC).isoformat()
        self.observations.append(
            {
                "name": name,
                "recipe": recipe,
                "documentId": document["id"],
                "contentId": document["contentId"],
                "request": {"method": method, "path": path, "body": body},
                "started": started,
                "finished": finished,
                "response": {
                    "status": response.status_code,
                    "bodyHex": response.content.hex(),
                },
                "before": before,
                "after": self.snapshot(document["id"], document["contentId"]),
                "messages": await self.messages(document["id"]),
            }
        )

    async def create(self, name: str) -> dict[str, Any]:
        response = await self.client.post(
            "/documents",
            json={
                "title": "Synthetic v4 " + name,
                "content": "# Synthetic body",
                "summary": "synthetic summary",
            },
        )
        response.raise_for_status()
        return response.json()  # type: ignore[no-any-return]

    async def capture_values(self) -> None:
        for case in DIRECT["observations"]:
            if case["input"]["kind"] in {"metadata", "undefined"}:
                continue
            document = await self.create(case["name"])
            _, content = direct_input(case)
            self.collection.update_one(
                {"_id": ObjectId(document["contentId"])}, {"$set": {"content": content}}
            )
            await self.observe(
                case["name"],
                "PUT",
                f"/documents/{document['id']}/publish",
                document,
                recipe=case["input"],
            )

    async def capture_deletes(self) -> None:
        for mode in ("normal", "raw-id", "mongo-missing", "mongo-error", "repeat"):
            document = await self.create("delete-" + mode)
            if mode == "mongo-missing":
                self.collection.delete_one({"_id": ObjectId(document["contentId"])})
            if mode == "mongo-error":
                self.pg.execute(
                    "UPDATE kh_document SET content_id=%s WHERE id=%s",
                    ("invalid-" + document["id"], int(document["id"])),
                )
            identifier = "000" + document["id"] if mode == "raw-id" else document["id"]
            await self.observe("delete-" + mode, "DELETE", "/documents/" + identifier, document)
            if mode == "repeat":
                await self.observe(
                    "delete-repeat-404", "DELETE", "/documents/" + identifier, document
                )

    async def capture_failures(self) -> None:
        for mode in ("status9", "mongo-error", "mongo-missing"):
            document = await self.create("publish-" + mode)
            if mode == "status9":
                self.pg.execute(
                    "UPDATE kh_document SET status=9 WHERE id=%s", (int(document["id"]),)
                )
            elif mode == "mongo-error":
                self.pg.execute(
                    "UPDATE kh_document SET content_id=%s WHERE id=%s",
                    ("invalid-" + document["id"], int(document["id"])),
                )
            else:
                self.collection.delete_one({"_id": ObjectId(document["contentId"])})
            await self.observe(
                "publish-" + mode, "PUT", f"/documents/{document['id']}/publish", document
            )

    async def capture_no_hooks(self) -> None:
        document = await self.create("no-hooks")
        for mode, body in (
            ("title", {"title": "Changed"}),
            ("published", {"status": 1}),
            ("archived", {"status": 2}),
            ("content", {"content": "Changed body"}),
        ):
            await self.observe(
                "patch-no-hook-" + mode, "PATCH", f"/documents/{document['id']}", document, body
            )
        await self.observe("get-no-hook", "GET", f"/documents/{document['id']}", document)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Use a new evidence destination")
    manifest = ROOT / ".local/v4-source-build-manifest.json"
    verify_source(ROOT / ".local/legacy-v4", manifest)
    connection = await aio_pika.connect(AMQP)
    pg = psycopg.connect(
        host="127.0.0.1",
        port=55432,
        user="kh_test",
        password="local-contract-only",
        dbname=DATABASE,
        autocommit=True,
    )
    mongo: MongoClient[Any] = MongoClient(f"mongodb://127.0.0.1:57017/{DATABASE}")
    base_collection = mongo[DATABASE].document_content
    collection = base_collection.with_options(
        codec_options=base_collection.codec_options.with_options(
            datetime_conversion=DatetimeConversion.DATETIME_AUTO
        )
    )
    observations: list[dict[str, Any]] = []
    try:
        channel = await connection.channel()
        probe = await channel.declare_queue(
            "kh-v4-publish-probe-" + uuid4().hex, exclusive=True, auto_delete=True
        )
        for exchange, routing in [
            ("rag.reindex.exchange", "rag.reindex.by_ids"),
            ("rag.reindex.exchange", "rag.reindex.delete"),
            ("search.index.exchange", "search.index.document"),
            ("search.index.exchange", "search.index.delete"),
        ]:
            await probe.bind(exchange, routing)
        async with httpx.AsyncClient(base_url=HTTP, timeout=30, trust_env=False) as client:
            capture = Capture(client, probe, pg, collection, observations)
            await capture.capture_values()
            await capture.capture_deletes()
            await capture.capture_failures()
            await capture.capture_no_hooks()
    finally:
        await connection.close()
        mongo.close()
        pg.close()
    record = {
        "sourceCommit": SOURCE_COMMIT,
        "kind": "real-v4-http-pg-mongo-rabbit-copies",
        "buildManifestSha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "recipeSha256": hashlib.sha256(await asyncio.to_thread(RECIPE.read_bytes)).hexdigest(),
        "directInputSha256": hashlib.sha256(
            (ROOT / "tests/fixtures/contracts/v4/publish/direct.json").read_bytes()
        ).hexdigest(),
        "observations": observations,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=True, indent=2)
        stream.write("\n")
    print(
        json.dumps(
            {
                "observations": len(observations),
                "messages": sum(len(case["messages"]) for case in observations),
            }
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
