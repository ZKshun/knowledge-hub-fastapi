"""Capture fixed v9 identity, permission/team management and three real document pipelines."""

import argparse
import asyncio
import base64
import hashlib
import inspect
import json
import smtplib
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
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
from redis.asyncio import Redis

from scripts.legacy_v5 import pipeline_capture as legacy_pipeline
from scripts.legacy_v5.pipeline_capture import Capture, await_index_state, own_messages
from scripts.legacy_v5.pipeline_graph import graph_snapshot
from scripts.legacy_v9 import pipeline_management
from scripts.legacy_v9.http_evidence import evidence_run, write_json
from scripts.legacy_v9.pipeline_http import error_record, final_write
from scripts.legacy_v9.pipeline_http import request as capture_request
from scripts.legacy_v9.pipeline_identity import Authentication, authenticate
from scripts.legacy_v9.pipeline_launch import (
    BUILD_MANIFEST_SHA256,
    DATABASES,
    REDIS_DATABASES,
    SOURCE_COMMIT,
    VHOSTS,
    prepare_databases,
    prepare_vhost,
    verify_runtime,
    verify_source,
)

ES = "http://127.0.0.1:59202"
_WINDOWS = sys.platform == "win32"

FIRST = "# First v8 section\n\nSynthetic review lifecycle knowledge."
SECOND = "# Second v8 heading\n\nA replacement synthetic paragraph."
FAILURE = "# Failure fixture\n\n__KH_SYNTHETIC_EMBEDDING_ERROR__ __KH_SYNTHETIC_KG_ERROR__"
RECIPES = (
    "scripts/legacy_v9/pipeline_capture.py",
    "scripts/legacy_v9/pipeline_launch.py",
    "scripts/legacy_v9/pipeline_identity.py",
    "scripts/legacy_v9/pipeline_http.py",
    "scripts/legacy_v9/pipeline_management.py",
    "scripts/legacy_v9/pipeline_model_server.py",
    "scripts/legacy_v9/pipeline_redis_owner.cjs",
    "scripts/legacy_v9/http_evidence.py",
    "scripts/legacy_v9/pipeline_start_original.mjs",
    "scripts/legacy_v8/smtp_sink.py",
    "scripts/legacy_v5/launch.py",
    "scripts/legacy_v5/pipeline_capture.py",
    "scripts/legacy_v5/pipeline_graph.py",
    "scripts/legacy_v5/chat_server.py",
    "scripts/legacy_v3/embedding_server.py",
)


def persist(output: Path, record: dict[str, Any]) -> None:
    raw = (json_util.dumps(record, ensure_ascii=True, indent=2) + "\n").encode()
    temporary = output / "observed.json.part"
    temporary.write_bytes(raw)
    replace_checkpoint(temporary, output / "observed.json")
    with (output / "checkpoints.jsonl").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(
            json.dumps(
                {
                    "at": datetime.now(UTC).isoformat(),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "stage": record.get("stage"),
                    "authentication": len(record.get("authentication", [])),
                    "management": len(record.get("management", [])),
                    "documents": len(record.get("documentAttempts", [])),
                }
            )
            + "\n"
        )


def checkpoint_io_error(
    target: Path, error: OSError, attempt: int, elapsed: float, exhausted: bool
) -> None:
    diagnostic = {
        "type": type(error).__name__,
        "message": str(error),
        "winerror": getattr(error, "winerror", None),
        "attempt": attempt,
        "elapsed": elapsed,
        "retryExhausted": exhausted,
    }
    try:
        with (target.parent / "checkpoint-io.jsonl").open(
            "a", encoding="utf-8", newline="\n"
        ) as stream:
            stream.write(json.dumps(diagnostic) + "\n")
    except BaseException as diagnostic_error:
        error.add_note(f"Checkpoint diagnostic append failed: {diagnostic_error}")
        raise error from diagnostic_error


def replace_checkpoint(temporary: Path, target: Path) -> None:
    """Retry only Windows replacement locks against an already complete part file."""
    started = time.monotonic()
    previous: OSError | None = None
    for attempt in range(1, 41):
        elapsed = time.monotonic() - started
        if previous is not None and elapsed >= 1.0:
            checkpoint_io_error(target, previous, attempt - 1, elapsed, True)
            raise previous
        try:
            temporary.replace(target)
            return
        except OSError as error:
            if not _WINDOWS or getattr(error, "winerror", None) not in (5, 32):
                raise
            elapsed = time.monotonic() - started
            exhausted = attempt == 40 or elapsed + 0.025 >= 1.0
            checkpoint_io_error(target, error, attempt, elapsed, exhausted)
            if exhausted:
                raise
            previous = error
            time.sleep(0.025)


class ReviewCapture(Capture):
    def __init__(
        self, *args: Any, approval_mode: str, output: Path, record: dict[str, Any]
    ) -> None:
        super().__init__(*args)
        port, self.database, _, _ = DATABASES[approval_mode]
        self.original = f"http://127.0.0.1:{port}"
        self.output, self.record = output, record
        self.attempts: list[dict[str, Any]] = []
        self.management: list[dict[str, Any]] = []
        self.bindings: dict[str, str] = {}
        self.authentication = Authentication(
            {}, [], None, "v9_pipeline_" + uuid4().hex[:16], REDIS_DATABASES[approval_mode]
        )
        record.update(
            authentication=self.authentication.records,
            management=self.management,
            bindings=self.bindings,
            steps=self.steps,
            documentAttempts=self.attempts,
            identityRedisReads=self.authentication.redis_reads,
        )

    def checkpoint(self) -> None:
        self.record.update(
            creatorId=self.authentication.creator_id,
            identityRedisAfter=self.authentication.redis_after,
            documentIds=self.identities,
        )
        persist(self.output, self.record)

    def identity_state(self) -> dict[str, Any]:
        return {
            name: self.pg.execute(f"SELECT * FROM {table} ORDER BY id").fetchall()
            for name, table in (
                ("users", "kh_user"),
                ("roles", "kh_role"),
                ("links", "kh_user_role"),
                ("permissions", "kh_permission"),
                ("rolePermissions", "kh_role_permission"),
                ("userPermissions", "kh_user_permission"),
                ("teams", "kh_team"),
                ("teamMembers", "kh_team_member"),
            )
        }

    async def snapshot(self) -> dict[str, Any]:
        started = self.pg.execute("SELECT clock_timestamp() AS instant").fetchone()["instant"]
        result = self.identity_state()
        result.update(
            documents=self.pg.execute("SELECT * FROM kh_document ORDER BY id").fetchall(),
            reviews=self.pg.execute("SELECT * FROM kh_document_review ORDER BY id").fetchall(),
        )
        finished = self.pg.execute("SELECT clock_timestamp() AS instant").fetchone()["instant"]
        async with Redis(
            host="127.0.0.1",
            port=56380,
            db=self.authentication.redis_database,
            decode_responses=True,
        ) as redis:
            assert await redis.get("_v9_pipeline_owner") == self.database
            keys = sorted([key async for key in redis.scan_iter()])
            values = [
                {
                    "key": key,
                    "type": await redis.type(key),
                    "value": await redis.get(key),
                    "pttl": await redis.pttl(key),
                }
                for key in keys
            ]
        return {
            "postgres": result,
            "mongo": list(self.mongo[self.database].document_content.find().sort("_id", 1)),
            "redis": values,
            "databaseStarted": started,
            "databaseFinished": finished,
        }

    async def manage(
        self,
        name: str,
        method: str,
        path: str,
        body: Any = None,
        *,
        actor: str | None = "admin",
        expected_status: int | None = None,
    ) -> Any:
        result = await capture_request(
            self.client,
            self.original,
            self.management,
            name,
            method,
            path,
            body,
            token=self.authentication.tokens[actor] if actor is not None else None,
            expected_status=expected_status,
            snapshot=self.snapshot,
            checkpoint=self.checkpoint,
            phase=str(self.record["stage"]),
        )
        # All management requests share an otherwise exclusive probe; none may publish MQ.
        unexpected = []
        while (message := await self.probe.get(fail=False)) is not None:
            unexpected.append(
                {
                    "exchange": message.exchange,
                    "routingKey": message.routing_key,
                    "bodyBase64": base64.b64encode(message.body).decode(),
                }
            )
            await message.ack()
        self.management[-1]["unexpectedMessages"] = unexpected
        self.checkpoint()
        assert not unexpected, name
        return result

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
        if method == "POST" and path == "/documents" and isinstance(body, dict):
            body = body | {"teamId": self.bindings["childTeamId"]}
        role = actor or ("reviewer" if path.startswith("/documents/reviews/tasks") else "user")
        attempt: dict[str, Any] = {
            "name": name,
            "kind": "http",
            "mode": mode,
            "started": datetime.now(UTC).isoformat(),
            "stage": "before",
            "request": {
                "method": method,
                "path": path,
                "body": body,
                "actor": role,
                "headers": {"authorization": "Bearer " + self.authentication.tokens[role]},
            },
        }
        self.attempts.append(attempt)
        failure: BaseException | None = None
        result: Any = None
        try:
            self.checkpoint()
            attempt["before"] = await self.snapshot()
            self.checkpoint()
            result = await self._execute_request(
                name,
                method,
                path,
                body,
                mode=mode,
                identity=identity,
                expected_status=expected_status,
                actor=actor,
                attempt=attempt,
            )
        except BaseException as error:
            failure = error
            attempt["failure"] = error_record(error)
        finally:
            try:
                attempt["after"] = await self.snapshot()
            except BaseException as error:
                attempt["afterFailure"] = error_record(error)
                if failure is None:
                    failure = error
            attempt["finished"] = datetime.now(UTC).isoformat()
            try:
                self.checkpoint()
            except BaseException as error:
                attempt["checkpointFailure"] = error_record(error)
                if failure is None:
                    failure = error
        if failure is not None:
            raise failure
        return result

    async def replay(self, exchange: Any, message: dict[str, Any], name: str) -> None:
        attempt: dict[str, Any] = {
            "name": name,
            "kind": "replay-index",
            "message": message,
            "started": datetime.now(UTC).isoformat(),
        }
        self.attempts.append(attempt)
        failure: BaseException | None = None
        try:
            self.checkpoint()
            attempt["before"] = await self.snapshot()
            self.checkpoint()
            await self._execute_replay(exchange, message, name, attempt)
            attempt["stage"] = "completed"
        except BaseException as error:
            failure = error
            attempt["failure"] = error_record(error)
        finally:
            try:
                attempt["after"] = await self.snapshot()
            except BaseException as error:
                attempt["afterFailure"] = error_record(error)
                if failure is None:
                    failure = error
            attempt["finished"] = datetime.now(UTC).isoformat()
            try:
                self.checkpoint()
            except BaseException as error:
                attempt["checkpointFailure"] = error_record(error)
                if failure is None:
                    failure = error
        if failure is not None:
            raise failure

    async def _execute_replay(
        self, exchange: Any, message: dict[str, Any], name: str, attempt: dict[str, Any]
    ) -> None:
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
        attempt["stage"] = "published"
        self.checkpoint()
        messages = await own_messages(self.probe, identity)
        attempt["messages"] = messages
        self.checkpoint()
        assert len(messages) == 1
        state = await await_index_state(
            self.client, identity, body["document"]["content"], "replay"
        )
        attempt["indexes"] = state
        self.checkpoint()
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

    async def _execute_request(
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
        attempt: dict[str, Any],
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
        attempt.update(
            status=response.status_code,
            headers=list(response.headers.multi_items()),
            contentType=response.headers.get("content-type"),
            responseBase64=base64.b64encode(response.content).decode(),
            responseSha256=hashlib.sha256(response.content).hexdigest(),
            stage="status",
        )
        self.checkpoint()
        if expected_status is None:
            response.raise_for_status()
        else:
            assert response.status_code == expected_status, (name, response.text)
        attempt["stage"] = "json"
        result = response.json() if response.content else None
        attempt["response"] = result
        if identity is None:
            assert isinstance(result, dict)
            identity = result["id"]
        if identity not in self.identities:
            self.identities.append(identity)
        attempt.update(documentId=identity, stage="messages")
        messages = await own_messages(self.probe, identity)
        attempt["messages"] = messages
        self.checkpoint()
        assert len(messages) == (0 if mode == "none" else 3), (name, messages)
        attempt["stage"] = "indexes"
        state = await self.wait_for_result(identity, messages, mode)
        attempt["indexes"] = state
        self.checkpoint()
        attempt["stage"] = "graph"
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
                "headers": list(response.headers.multi_items()),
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
        attempt["stage"] = "completed"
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
            "title": "Synthetic v8 approval",
            "content": FIRST,
            "categoryId": "11",
            "teamId": "13",
            "tags": "v8",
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
        {"title": "Synthetic v8 no approval", "content": FIRST, "status": 1},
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


def smtp_preflight(path: Path) -> tuple[Path, dict[str, Any], set[str]]:
    smtp_root = path.resolve()
    if not smtp_root.is_relative_to(Path(".local").resolve()):
        raise ValueError("SMTP evidence must be inside this worktree .local")
    ready = json.loads((smtp_root / "ready.json").read_bytes())
    if (
        ready.get("host") != "127.0.0.1"
        or ready.get("port") != 58118
        or ready.get("mode") != "accept"
    ):
        raise ValueError("Expected the owned loopback SMTP sink")
    return smtp_root, ready, {item.name for item in smtp_root.glob("message-*.eml")}


def smtp_messages(smtp_root: Path, before: set[str]) -> list[dict[str, str]]:
    result = []
    for path in sorted(smtp_root.glob("message-*.eml")):
        if path.name not in before:
            raw = path.read_bytes()
            result.append(
                {
                    "name": path.name,
                    "bodyBase64": base64.b64encode(raw).decode(),
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
    return result


def validate_smtp_messages(
    messages: list[dict[str, str]], identity: Authentication, base_url: str
) -> dict[str, Any]:
    recipient = identity.username + "@synthetic.invalid"
    matched: list[dict[str, Any]] = []
    unrelated = []
    for item in messages:
        parsed = BytesParser(policy=policy.default).parsebytes(base64.b64decode(item["bodyBase64"]))
        recipients = [address for _, address in getaddresses([str(parsed.get("To", ""))])]
        if recipients != [recipient]:
            unrelated.append(item["name"])
            continue
        parts = {
            part.get_content_type(): part.get_content()
            for part in parsed.walk()
            if part.get_content_type() in ("text/plain", "text/html")
        }
        matched.append(
            {"name": item["name"], "subject": str(parsed.get("Subject", "")), "parts": parts}
        )
    errors = []
    if len(identity.redis_reads) != 2:
        errors.append("activation token and reset code reads are incomplete")
    elif len(matched) != 2:
        errors.append("expected exactly two messages for this synthetic author")
    else:
        token, code = (row["value"] for row in identity.redis_reads)
        expected = {
            "激活您的知识库账户": base_url + "/auth/verify-email?token=" + token,
            "密码重置验证码": code,
        }
        if {item["subject"] for item in matched} != set(expected):
            errors.append("unexpected source subjects")
        for matched_mail in matched:
            needle = expected.get(matched_mail["subject"])
            if (
                not needle
                or set(matched_mail["parts"]) != {"text/plain", "text/html"}
                or not all(needle in part for part in matched_mail["parts"].values())
            ):
                errors.append(
                    "message body is not linked to the actual Redis value: " + matched_mail["name"]
                )
    return {
        "ok": not errors,
        "recipient": recipient,
        "matched": [item["name"] for item in matched],
        "unrelated": unrelated,
        "errors": errors,
    }


def recipe_hashes() -> dict[str, str]:
    return {name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in RECIPES}


def model_binding(ready_path: Path, kind: str) -> dict[str, Any]:
    ready = json.loads(ready_path.read_text(encoding="utf-8"))
    port = {"embedding": 58113, "chat": 58114}[kind]
    if ready["host"] != "127.0.0.1" or ready["port"] != port or ready["kind"] != kind:
        raise ValueError("Unexpected synthetic provider scope")
    log = Path(ready["log"]).resolve()
    if not log.is_relative_to(Path(".local").resolve()):
        raise ValueError("Provider log must be in this worktree .local")
    for name, binding in ready["recipes"].items():
        data = Path(name).read_bytes()
        if hashlib.sha256(data).hexdigest() != binding["sha256"] or len(data) != binding["bytes"]:
            raise ValueError("Synthetic provider recipe differs from its startup binding")
    return {"ready": ready, "logOffset": log.stat().st_size}


async def model_preflight(client: httpx.AsyncClient, ready_path: Path, kind: str) -> dict[str, Any]:
    binding = await asyncio.to_thread(model_binding, ready_path, kind)
    ready = binding["ready"]
    response = await client.get(f"http://127.0.0.1:{ready['port']}/")
    response.raise_for_status()
    if response.json() != {"synthetic": True, "ready": True, "kind": kind, "pid": ready["pid"]}:
        raise ValueError("Synthetic provider ready file is not the live process")
    return binding


def capture_model_logs(output: Path, records: dict[str, Any]) -> None:
    for kind, record in records.items():
        raw = Path(record["ready"]["log"]).read_bytes()[record["logOffset"] :]
        (output / (kind + "-requests.jsonl")).write_bytes(raw)
        rows = [json.loads(line) for line in raw.splitlines()]
        for row in rows:
            for prefix in ("body", "response"):
                encoded = base64.b64decode(row[prefix + "Base64"])
                assert hashlib.sha256(encoded).hexdigest() == row[prefix + "Sha256"]
        record.update(calls=rows, logSha256=hashlib.sha256(raw).hexdigest())


def smtp_live_preflight(path: Path) -> tuple[Path, dict[str, Any], set[str]]:
    root, ready, before = smtp_preflight(path)
    with smtplib.SMTP("127.0.0.1", 58118, timeout=5) as client:
        code, _ = client.noop()
        if code != 250:
            raise ValueError("Owned SMTP sink did not respond to NOOP")
    return root, ready, before


async def _run(
    args: argparse.Namespace, record: dict[str, Any], cleanup: list[tuple[str, Callable[[], Any]]]
) -> None:
    exported = args.source_export.resolve()
    cleanup.append(("legacyIndexScope", configure_index_scope()))
    verify_source(exported, args.manifest, args.manifest_sha256)
    record["runtimeBefore"] = verify_runtime(args.startup, exported, args.mode)
    record["sourceBuildManifest"] = json.loads(args.manifest.read_text(encoding="utf-8"))
    prepare_databases(exported, args.mode, initialize=False)
    prepare_vhost(args.mode, initialize=False)
    smtp_root, smtp_ready, before_mail = await asyncio.to_thread(
        smtp_live_preflight, args.smtp_output
    )
    record["smtpReady"] = smtp_ready
    record["mailBefore"] = sorted(before_mail)
    persist(args.output, record)
    _, database, _, _ = DATABASES[args.mode]
    connection = await aio_pika.connect(
        f"amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/{VHOSTS[args.mode]}"
    )
    cleanup.append(("rabbit", connection.close))
    pg = psycopg.connect(
        host="127.0.0.1",
        port=55432,
        user="kh_test",
        password="local-contract-only",
        dbname=database,
        row_factory=dict_row,
        autocommit=True,
    )
    cleanup.append(("postgres", pg.close))
    mongo: MongoClient[Any] = MongoClient(f"mongodb://127.0.0.1:57017/{database}")
    cleanup.append(("mongo", mongo.close))
    graph = AsyncGraphDatabase.driver(
        "bolt://127.0.0.1:57687", auth=("neo4j", "local-graph-contract-only")
    )
    cleanup.append(("graph", graph.close))
    client = httpx.AsyncClient(timeout=40, trust_env=False)
    cleanup.append(("http", client.aclose))
    record["models"] = {}
    for kind in ("embedding", "chat"):
        record["models"][kind] = await model_preflight(client, getattr(args, kind + "_ready"), kind)
        persist(args.output, record)
    for table in ("kh_document", "kh_document_review"):
        empty = pg.execute("SELECT COUNT(*) AS count FROM " + table).fetchone()
        assert empty is not None and empty["count"] == 0
    assert mongo[database].document_content.count_documents({}) == 0
    for index in ("kh_document", "kh_chunk"):
        response = await client.get(ES + "/" + index + "/_count")
        response.raise_for_status()
        if response.json()["count"] != 0:
            raise ValueError("Original ES contains prior data; no broad cleanup is allowed")
    async with graph.session() as session:
        result = await session.run("MATCH (d:Document) RETURN count(d) AS count")
        row = await result.single(strict=True)
        assert row is not None and row["count"] == 0, "Original graph contains prior document data"
    channel = await connection.channel()
    probe = await channel.declare_queue(
        "kh-v9-source-e2e-" + uuid4().hex, exclusive=True, auto_delete=True
    )
    for exchange, key in (
        ("rag.reindex.exchange", "rag.reindex.*"),
        ("search.index.exchange", "search.index.*"),
        ("kg.graph.exchange", "kg.graph.#"),
    ):
        await probe.bind(exchange, key)
    search = await channel.get_exchange("search.index.exchange")
    capture = ReviewCapture(
        client,
        probe,
        pg,
        mongo,
        graph,
        args.original_log,
        approval_mode=args.mode,
        output=args.output,
        record=record,
    )
    await run_session(capture, search, smtp_root, before_mail, args.mode)


async def run_session(
    capture: ReviewCapture, search: Any, smtp_root: Path, before_mail: set[str], mode: str
) -> None:
    record = capture.record
    record.update(stage="authentication", identityBefore=capture.identity_state())
    capture.checkpoint()
    failure: BaseException | None = None
    try:
        await execute_steps(capture, search, mode)
    except BaseException as error:
        failure = error
        record["sessionFailure"] = error_record(error)
    finally:
        record["sessionFinalizationErrors"] = []
        try:
            mail = await asyncio.to_thread(smtp_messages, smtp_root, before_mail)
            record["smtpMessages"] = mail
            record["smtpValidation"] = validate_smtp_messages(
                mail, capture.authentication, capture.original
            )
            if not record["smtpValidation"]["ok"]:
                raise RuntimeError(
                    "SMTP evidence does not match this author and actual Redis values"
                )
        except BaseException as error:
            record["sessionFinalizationErrors"].append({"phase": "smtp", **error_record(error)})
            if failure is None:
                failure = error
        try:
            capture.checkpoint()
        except BaseException as error:
            record["sessionFinalizationErrors"].append(
                {"phase": "checkpoint", **error_record(error)}
            )
            if failure is None:
                failure = error
    if failure is not None:
        raise failure


async def execute_steps(capture: ReviewCapture, search: Any, mode: str) -> None:
    record = capture.record
    await authenticate(
        capture.client,
        capture.original,
        capture.authentication,
        snapshot=capture.snapshot,
        checkpoint=capture.checkpoint,
    )
    record["stage"] = "management-before"
    await pipeline_management.setup(capture)
    record["stage"] = "documents"
    capture.checkpoint()
    if mode == "default":
        await default_steps(capture)
    else:
        await no_review_steps(capture, search)
    record["stage"] = "management-after"
    await pipeline_management.cleanup(capture)
    record["stage"] = "capture-complete"
    record["identityAfter"] = capture.identity_state()
    # Exact own document IDs only. This restores ES after deliberate late INDEX replay.
    record["indexCleanup"] = []
    for identity in capture.identities:
        deleted = await capture.client.delete(
            ES + "/kh_document/_doc/" + identity, params={"refresh": "true"}
        )
        record["indexCleanup"].append({"documentId": identity, "status": deleted.status_code})
        if deleted.status_code != 404:
            deleted.raise_for_status()
        chunks = await capture.client.post(
            ES + "/kh_chunk/_delete_by_query",
            params={"refresh": "true"},
            json={"query": {"term": {"document_id": identity}}},
        )
        chunks.raise_for_status()
        record["indexCleanup"][-1]["chunks"] = chunks.json()
        capture.checkpoint()


async def capture(args: argparse.Namespace) -> None:
    exported = args.source_export.resolve()
    recipes = [Path(name) for name in RECIPES]
    with evidence_run(args.output, recipes, exported, args.manifest):
        record: dict[str, Any] = {
            "sourceCommit": SOURCE_COMMIT,
            "approvalMode": args.mode,
            "kind": "real-original-v9-http-pg-mongo-redis-smtp-rabbitmq-models-es-neo4j",
            "started": datetime.now(UTC).isoformat(),
            "stage": "preflight",
            "status": "running",
        }
        persist(args.output, record)
        cleanup: list[tuple[str, Callable[[], Any]]] = []
        failure: BaseException | None = None
        try:
            record["recipeHashes"] = recipe_hashes()
            await _run(args, record, cleanup)
        except BaseException as error:
            failure = error
            record["failure"] = error_record(error)
        finally:
            record["finalizationErrors"] = []
            finalizers: list[tuple[str, Callable[[], Any]]] = [
                ("recipePostflight", lambda: verify_recipes(record)),
                ("modelLogs", lambda: capture_model_logs(args.output, record.get("models", {}))),
                (
                    "sourcePostflight",
                    lambda: verify_source(exported, args.manifest, args.manifest_sha256),
                ),
                (
                    "runtimePostflight",
                    lambda: runtime_postflight(args, exported, record),
                ),
                *reversed(cleanup),
            ]
            for name, finalizer in finalizers:
                try:
                    result = finalizer()
                    if inspect.isawaitable(result):
                        await result
                except BaseException as error:
                    record["finalizationErrors"].append({"phase": name, **error_record(error)})
                    if failure is None:
                        failure = error
            record.update(
                finished=datetime.now(UTC).isoformat(), status="failed" if failure else "success"
            )
            failure = final_write(
                lambda: persist(args.output, record),
                failure,
                record["finalizationErrors"],
                "observedWrite",
                lambda: write_json(
                    args.output / "finalization-errors.json", record["finalizationErrors"]
                ),
            )
        if failure is not None:
            raise failure
    files = {
        path.relative_to(args.output).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(args.output.rglob("*"))
        if path.is_file()
    }
    write_json(args.output / "manifest.json", {"sourceCommit": SOURCE_COMMIT, "files": files})


def verify_recipes(record: dict[str, Any]) -> None:
    ending = recipe_hashes()
    record.update(
        recipeHashesAtEnd=ending, recipeHashesUnchanged=record.get("recipeHashes") == ending
    )
    if not record["recipeHashesUnchanged"]:
        raise RuntimeError("Pipeline recipe binding drift; raw failure evidence retained")


def runtime_postflight(args: argparse.Namespace, exported: Path, record: dict[str, Any]) -> None:
    ending = verify_runtime(args.startup, exported, args.mode)
    record["runtimeAfter"] = ending
    if "runtimeBefore" in record and record["runtimeBefore"] != ending:
        raise RuntimeError("Pipeline runtime/startup binding drift")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=DATABASES, required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--startup", required=True, type=Path)
    parser.add_argument("--original-log", required=True, type=Path)
    parser.add_argument("--smtp-output", required=True, type=Path)
    parser.add_argument("--embedding-ready", required=True, type=Path)
    parser.add_argument("--chat-ready", required=True, type=Path)
    parser.add_argument("--source-export", type=Path, default=Path(".local/legacy-v9"))
    parser.add_argument(
        "--manifest", type=Path, default=Path(".local/v9-source-build-manifest.json")
    )
    parser.add_argument("--manifest-sha256", default=BUILD_MANIFEST_SHA256)
    await capture(parser.parse_args())


def configure_index_scope() -> Callable[[], None]:
    previous = legacy_pipeline.ES
    legacy_pipeline.ES = ES

    def restore() -> None:
        legacy_pipeline.ES = previous

    return restore


if __name__ == "__main__":
    asyncio.run(main())
