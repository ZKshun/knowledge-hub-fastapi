"""Capture original v7 review transitions and all three real index pipelines."""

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
from neo4j import AsyncGraphDatabase
from psycopg.rows import dict_row
from pymongo import MongoClient

from scripts.legacy_v5.pipeline_capture import ES, Capture, own_messages
from scripts.legacy_v5.pipeline_graph import graph_snapshot
from scripts.legacy_v7.pipeline_identity import Authentication, authenticate
from scripts.legacy_v7.pipeline_launch import DATABASES, SOURCE_COMMIT, VHOSTS, verify_source

FIRST = "# First v7 section\n\nSynthetic review lifecycle knowledge."
SECOND = "# Second v7 heading\n\nA replacement synthetic paragraph."
FAILURE = "# Failure fixture\n\n__KH_SYNTHETIC_EMBEDDING_ERROR__ __KH_SYNTHETIC_KG_ERROR__"
RECIPES = (
    "scripts/legacy_v7/pipeline_capture.py",
    "scripts/legacy_v7/pipeline_launch.py",
    "scripts/legacy_v7/pipeline_identity.py",
    "scripts/legacy_v5/launch.py",
    "scripts/legacy_v5/pipeline_capture.py",
    "scripts/legacy_v5/pipeline_graph.py",
    "scripts/legacy_v5/chat_server.py",
    "scripts/legacy_v3/embedding_server.py",
)


class ReviewCapture(Capture):
    def __init__(self, *args: Any, approval_mode: str) -> None:
        super().__init__(*args)
        port, self.database, _, _ = DATABASES[approval_mode]
        self.original = f"http://127.0.0.1:{port}"
        self.authentication = Authentication({}, [], None, "v7_pipeline_" + uuid4().hex[:16])

    def identity_state(self) -> dict[str, Any]:
        try:
            return {
                name: self.pg.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
                for name, table in (
                    ("users", "kh_user"),
                    ("roles", "kh_role"),
                    ("links", "kh_user_role"),
                )
            }
        except psycopg.Error as error:
            return {"error": {"type": type(error).__name__, "message": str(error)}}

    def stored(self, identity: str) -> dict[str, Any]:
        return {
            "postgres": self.pg.execute(
                "SELECT * FROM kh_document WHERE id=%s", (identity,)
            ).fetchone(),
            "mongo": self.mongo[self.database].document_content.find_one({"documentId": identity}),
            "reviews": self.pg.execute(
                "SELECT * FROM kh_document_review WHERE document_id=%s ORDER BY id", (identity,)
            ).fetchall(),
        }

    async def request(
        self,
        name: str,
        method: str,
        path: str,
        body: Any = None,
        *,
        mode: str = "none",
        identity: str | None = None,
        expected_status: int | None = None,
        actor: str | None = None,
    ) -> Any:
        role = actor or ("reviewer" if path.startswith("/documents/reviews/tasks") else "user")
        headers = {"authorization": "Bearer " + self.authentication.tokens[role]}
        started = datetime.now(UTC).isoformat()
        offset = self.original_log.stat().st_size
        response = await self.client.request(
            method,
            self.original + path,
            headers=headers,
            **({"json": body} if body is not None else {}),
        )
        if expected_status is None:
            response.raise_for_status()
        else:
            assert response.status_code == expected_status, (name, response.text)
        result = response.json() if response.content else None
        if identity is None:
            assert isinstance(result, dict)
            identity = result["id"]
        if identity not in self.identities:
            self.identities.append(identity)
        messages = await own_messages(self.probe, identity)
        assert len(messages) == (0 if mode == "none" else 3), (name, messages)
        state = await self.wait_for_result(identity, messages, mode)
        completion = await self.wait_for_graph(identity, mode, offset)
        self.steps.append(
            {
                "name": name,
                "kind": "http",
                "mode": mode,
                "documentId": identity,
                "request": {
                    "method": method,
                    "path": path,
                    "body": body,
                    "actor": role,
                    "headers": headers,
                },
                "started": started,
                "finished": datetime.now(UTC).isoformat(),
                "status": response.status_code,
                "contentType": response.headers.get("content-type"),
                "response": result,
                "responseBase64": base64.b64encode(response.content).decode(),
                "responseSha256": hashlib.sha256(response.content).hexdigest(),
                "messages": messages,
                "indexes": state,
                "graph": await graph_snapshot(self.graph, identity),
                "graphCompletionLog": completion,
                **self.stored(identity),
            }
        )
        print(
            json.dumps({"step": name, "status": response.status_code, "messages": len(messages)}),
            flush=True,
        )
        return result

    def pending_id(self) -> str:
        return str(
            next(row["id"] for row in self.steps[-1]["reviews"] if row["review_result"] is None)
        )


async def default_steps(capture: ReviewCapture) -> None:
    created = await capture.request(
        "create-draft",
        "POST",
        "/documents",
        {
            "title": "Synthetic v7 approval",
            "content": FIRST,
            "categoryId": "11",
            "teamId": "13",
            "tags": "v7",
        },
    )
    identity = created["id"]
    path = "/documents/" + identity
    await capture.request("submit-draft", "POST", path + "/reviews/submit")
    task = capture.pending_id()
    await capture.request("current-pending", "GET", path + "/reviews/current", identity=identity)
    await capture.request(
        "user-cannot-approve",
        "POST",
        f"/documents/reviews/tasks/{task}/approve",
        {},
        identity=identity,
        expected_status=403,
        actor="user",
    )
    await capture.request(
        "pending-content-rejected",
        "PATCH",
        path,
        {"content": SECOND},
        identity=identity,
        expected_status=400,
    )
    await capture.request(
        "reject-empty-comment",
        "POST",
        f"/documents/reviews/tasks/{task}/reject",
        {"reviewComment": " \t "},
        identity=identity,
        expected_status=400,
    )
    await capture.request(
        "reject",
        "POST",
        f"/documents/reviews/tasks/{task}/reject",
        {"reviewComment": "  improve  "},
        identity=identity,
    )
    await capture.request("publish-submits", "PUT", path + "/publish")
    task = capture.pending_id()
    await capture.request(
        "approve-first",
        "POST",
        f"/documents/reviews/tasks/{task}/approve",
        {"reviewComment": " accepted "},
        identity=identity,
        mode="index",
    )
    await capture.request("published-edit-stale-index", "PATCH", path, {"content": SECOND})
    await capture.request("republish-submits", "PUT", path + "/publish", mode="delete")
    task = capture.pending_id()
    await capture.request(
        "approve-replacement",
        "POST",
        f"/documents/reviews/tasks/{task}/approve",
        {},
        identity=identity,
        mode="index",
    )
    await capture.request("archive", "PUT", path + "/archive", mode="delete")
    await capture.request(
        "archived-publish-bypasses-review", "PUT", path + "/publish", mode="index"
    )
    await capture.request("save-draft", "PUT", path + "/save-draft", mode="delete")
    await capture.request("submit-before-delete", "POST", path + "/reviews/submit")
    task = capture.pending_id()
    await capture.request("delete-pending", "DELETE", path)
    await capture.request(
        "approve-orphan-partial-save",
        "POST",
        f"/documents/reviews/tasks/{task}/approve",
        {},
        identity=identity,
        expected_status=404,
    )
    await capture.request(
        "history-after-delete", "GET", path + "/reviews/history", identity=identity
    )
    await capture.request(
        "count-after-orphan", "GET", "/documents/reviews/tasks/pending-count", identity=identity
    )


async def no_review_steps(capture: ReviewCapture, exchange: Any) -> None:
    created = await capture.request(
        "create-published",
        "POST",
        "/documents",
        {"title": "Synthetic v7 no approval", "content": FIRST, "status": 1},
        mode="index",
    )
    path = "/documents/" + created["id"]
    original_index = next(
        item
        for item in capture.steps[-1]["messages"]
        if item["exchange"] == "search.index.exchange"
    )
    await capture.request("published-body-index", "PATCH", path, {"content": SECOND}, mode="index")
    await capture.request("published-title-only", "PATCH", path, {"title": "Changed title"})
    await capture.request("published-to-draft", "PATCH", path, {"status": 0}, mode="delete")
    await capture.request("republish", "PUT", path + "/publish", mode="index")
    await capture.request("patch-empty", "PATCH", path, {"content": ""}, mode="empty")
    await capture.request("publish-empty", "PUT", path + "/publish", mode="empty")
    await capture.request(
        "patch-provider-failure", "PATCH", path, {"content": FAILURE}, mode="failure"
    )
    await capture.request("publish-provider-failure", "PUT", path + "/publish", mode="failure")
    await capture.request("delete-published", "DELETE", path, mode="delete")
    await capture.replay(exchange, original_index, "late-index-after-delete")
    await capture.replay(exchange, original_index, "duplicate-index-after-delete")
    created = await capture.request(
        "create-second-draft",
        "POST",
        "/documents",
        {"title": "Explicit review despite false", "content": SECOND},
    )
    path = "/documents/" + created["id"]
    await capture.request("explicit-submit-when-false", "POST", path + "/reviews/submit")
    task = capture.pending_id()
    await capture.request(
        "explicit-approve-when-false",
        "POST",
        f"/documents/reviews/tasks/{task}/approve",
        identity=created["id"],
        mode="index",
    )
    await capture.request("delete-second", "DELETE", path, mode="delete")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=DATABASES, required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--original-log", required=True, type=Path)
    parser.add_argument("--previous-output", type=Path)
    parser.add_argument("--source-export", type=Path, default=Path(".local/legacy-v7"))
    parser.add_argument(
        "--manifest", type=Path, default=Path(".local/v7-source-build-manifest.json")
    )
    args = parser.parse_args()
    verify_source(args.source_export, args.manifest)
    if args.output.exists():
        raise ValueError("Choose a new append-only output")
    _, database, _, _ = DATABASES[args.mode]
    vhost = VHOSTS[args.mode]
    connection = await aio_pika.connect(
        f"amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/{vhost}"
    )
    pg = psycopg.connect(
        host="127.0.0.1",
        port=55432,
        user="kh_test",
        password="local-contract-only",
        dbname=database,
        row_factory=dict_row,
        autocommit=True,
    )
    mongo: MongoClient[Any] = MongoClient(f"mongodb://127.0.0.1:57017/{database}")
    graph = AsyncGraphDatabase.driver(
        "bolt://127.0.0.1:57687", auth=("neo4j", "local-graph-contract-only")
    )
    try:
        # A repeat appends fresh IDs to an already completed own capture; never
        # delete prior rows or admit unrelated data into the count observation.
        documents = pg.execute("SELECT id,deleted FROM kh_document ORDER BY id").fetchall()
        reviews = pg.execute(
            "SELECT id,review_result FROM kh_document_review ORDER BY id"
        ).fetchall()
        previous_hash = None
        if args.previous_output is None:
            assert not documents and not reviews
            assert mongo[database].document_content.count_documents({}) == 0
        else:
            raw_previous = await asyncio.to_thread(args.previous_output.read_bytes)
            previous = json.loads(raw_previous)
            assert previous["sourceCommit"] == SOURCE_COMMIT
            assert previous["approvalMode"] == args.mode
            previous_ids = {step["documentId"] for step in previous["steps"]}
            previous_reviews = {row["id"] for step in previous["steps"] for row in step["reviews"]}
            assert {str(row["id"]) for row in documents} == previous_ids
            assert all(row["deleted"] for row in documents)
            assert {row["id"] for row in reviews} == previous_reviews
            assert all(row["review_result"] is not None for row in reviews)
            assert {
                row["documentId"] for row in mongo[database].document_content.find({})
            } == previous_ids
            previous_hash = hashlib.sha256(raw_previous).hexdigest()
        channel = await connection.channel()
        probe = await channel.declare_queue(
            "kh-v7-source-e2e-" + uuid4().hex, exclusive=True, auto_delete=True
        )
        for exchange, key in (
            ("rag.reindex.exchange", "rag.reindex.*"),
            ("search.index.exchange", "search.index.*"),
            ("kg.graph.exchange", "kg.graph.#"),
        ):
            await probe.bind(exchange, key)
        search = await channel.get_exchange("search.index.exchange")
        async with httpx.AsyncClient(timeout=40, trust_env=False) as client:
            capture = ReviewCapture(
                client, probe, pg, mongo, graph, args.original_log, approval_mode=args.mode
            )
            identity_before = capture.identity_state()
            try:
                await authenticate(client, capture.original, capture.authentication)
                if args.mode == "default":
                    await default_steps(capture)
                else:
                    await no_review_steps(capture, search)
            finally:
                record = {
                    "sourceCommit": SOURCE_COMMIT,
                    "sourceBuildManifest": json.loads(args.manifest.read_text("utf-8")),
                    "recipeHashes": {
                        name: hashlib.sha256(
                            await asyncio.to_thread(Path(name).read_bytes)
                        ).hexdigest()
                        for name in RECIPES
                    },
                    "kind": "real-original-http-pg-mongo-rabbitmq-controlled-models-es-neo4j",
                    "approvalMode": args.mode,
                    "authentication": capture.authentication.records,
                    "creatorId": capture.authentication.creator_id,
                    "identityBefore": identity_before,
                    "identityAfter": capture.identity_state(),
                    "previousCompletedCaptureSha256": previous_hash,
                    "steps": capture.steps,
                }
                args.output.parent.mkdir(parents=True, exist_ok=True)
                with args.output.open("x", encoding="utf-8") as output:
                    output.write(json_util.dumps(record, ensure_ascii=True, indent=2) + "\n")
            for identity in capture.identities:
                await client.delete(
                    ES + "/kh_document/_doc/" + identity, params={"refresh": "true"}
                )
                result = await client.post(
                    ES + "/kh_chunk/_delete_by_query",
                    params={"refresh": "true"},
                    json={"query": {"term": {"document_id": identity}}},
                )
                result.raise_for_status()
        verify_source(args.source_export, args.manifest)
        print(
            json.dumps(
                {
                    "steps": len(capture.steps),
                    "messages": sum(len(step["messages"]) for step in capture.steps),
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
