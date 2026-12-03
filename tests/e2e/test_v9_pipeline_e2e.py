"""Replay complete fixed original v9 modes with real identity, management and pipelines."""

import asyncio
import base64
import hashlib
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

import aio_pika
import httpx
import pytest
from neo4j import AsyncGraphDatabase
from redis.asyncio import Redis

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from scripts.legacy_v8.smtp_sink import PASSWORD, USER, Sink
from tests.e2e.test_v5_pipeline_e2e import ES
from tests.support.v3_pipeline import embedding_http, isolated_vhost
from tests.support.v5_pipeline import chat_http
from tests.support.v9_pipeline_auth import SECRET
from tests.support.v9_pipeline_state import OWNER

FIXTURES = Path("tests/fixtures/contracts/v9/pipeline")
ARCHIVES = {"default": "default-003", "no-review": "no-review-002"}


@pytest.mark.parametrize("mode", ["default", "no-review"])
async def test_original_v9_two_review_modes_and_three_pipelines(storage, mode, tmp_path):
    if (
        os.environ.get("KH_RUN_PIPELINE_TESTS") != "1"
        or os.environ.get("KH_RUN_GRAPH_NEO4J_TESTS") != "1"
        or os.environ.get("KH_RUN_REDIS_TESTS") != "1"
    ):
        pytest.skip("Requires isolated MQ/ES/DB/Neo4j and both pipeline/graph switches")
    source = json.loads((FIXTURES / f"{mode}.json").read_text("utf-8"))
    async with (
        identity_resources(storage.schema, tmp_path) as (redis, mail_port),
        embedding_http() as (provider, calls),
        chat_http() as (chat_provider, chat_calls),
        isolated_vhost() as amqp,
        AsyncGraphDatabase.driver(
            "bolt://127.0.0.1:57688", auth=("neo4j", "local-graph-contract-only")
        ) as graph,
    ):
        settings = Settings(
            jwt_secret=SECRET,
            require_email_verification="true",
            redis_host="127.0.0.1",
            redis_port=int(os.environ.get("KH_V9_REDIS_PORT", "56380")),
            redis_db=15,
            mail_host="127.0.0.1",
            mail_port=mail_port,
            mail_secure="false",
            mail_user=USER,
            mail_pass=PASSWORD,
            mail_from="Knowledge Hub <noreply@synthetic.invalid>",
            app_public_url="http://127.0.0.1:" + ("43128" if mode == "no-review" else "43127"),
            rustfs_enabled=False,
            document_require_approval="false" if mode == "no-review" else "true",
            rabbitmq_enabled=True,
            rabbitmq_url=amqp,
            elasticsearch_enabled=True,
            elasticsearch_node=ES,
            embedding_api_key="synthetic-v9-local-only",
            embedding_base_url=provider,
            embedding_model="synthetic-v9",
            embedding_dimension=4,
            openai_api_key="synthetic-v9-chat-local-only",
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
                from tests.support.v9_pipeline import replay_steps

                identities = await replay_steps(
                    source, client, external, probe, exchange, storage, graph, redis, tmp_path
                )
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
                for line in (FIXTURES / ARCHIVES[mode] / "chat-requests.jsonl")
                .read_text("utf-8")
                .splitlines()
            ]
            assert chat_calls == expected_chat
            expected_embedding = [
                json.loads(line)["body"]
                for line in (FIXTURES / ARCHIVES[mode] / "embedding-requests.jsonl")
                .read_text("utf-8")
                .splitlines()
            ]
            assert calls == expected_embedding
            assert len(calls) == (3 if mode == "default" else 6)


@asynccontextmanager
async def identity_resources(owner, folder):
    """Claim empty dedicated DB15 and only release keys under its unchanged owner."""
    assert owner.startswith("kh_t3_") or owner.startswith("kh_cli_v9_")
    redis = Redis(
        host="127.0.0.1",
        port=int(os.environ.get("KH_V9_REDIS_PORT", "56380")),
        db=15,
        decode_responses=True,
    )
    assert await redis.dbsize() == 0, "Refusing to claim a nonempty Redis database"
    assert await redis.set(OWNER, owner, nx=True)
    sink = Sink(folder, "accept")
    server = await asyncio.start_server(sink.handle, "127.0.0.1", 0, limit=4 * 1024 * 1024)
    try:
        yield redis, server.sockets[0].getsockname()[1]
    finally:
        server.close()
        await server.wait_closed()
        assert await redis.get(OWNER) == owner
        keys = [key async for key in redis.scan_iter() if key != OWNER]
        assert all(key.startswith(("email:activation:", "password:reset:code:")) for key in keys)
        if keys:
            await redis.delete(*keys)
        assert await redis.get(OWNER) == owner
        await redis.delete(OWNER)
        await redis.aclose()


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def raw(record, field, expected, sha):
    body = base64.b64decode(record[field], validate=True)
    assert hashlib.sha256(body).hexdigest() == record[sha]
    assert (json.loads(body) if body else None) == record[expected]


def test_original_v9_pipeline_provenance_and_raw_evidence():
    manifest = load(FIXTURES / "manifest.json")
    source_commit = "64dedb2f442aed9d54b15da9877f34f38a256081"
    build_sha = "f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0"
    assert manifest["sourceCommit"] == source_commit
    assert manifest["sourceBuildManifestSha256"] == build_sha
    assert set(manifest["files"]) == {
        path.relative_to(FIXTURES).as_posix()
        for path in FIXTURES.rglob("*")
        if path.is_file() and path != FIXTURES / "manifest.json"
    }
    for name, expected in manifest["files"].items():
        path = FIXTURES / name
        assert path.stat().st_size == expected["bytes"] and digest(path) == expected["sha256"], name
    assert set(manifest["captures"]) == {"default-002", "default-003", "no-review-002"}
    for name, capture in manifest["captures"].items():
        assert_capture_provenance(name, capture)


def assert_capture_provenance(name, capture):
    source_commit = "64dedb2f442aed9d54b15da9877f34f38a256081"
    build_sha = "f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0"
    folder = FIXTURES / name
    observed = load(folder / "observed.json")
    assert (FIXTURES / capture["canonical"]).read_bytes() == (folder / "observed.json").read_bytes()
    assert observed["sourceCommit"] == source_commit and observed["status"] == "success"
    assert (
        observed["recipeHashesUnchanged"]
        and observed["recipeHashes"] == observed["recipeHashesAtEnd"]
    )
    assert observed["runtimeBefore"] == observed["runtimeAfter"]
    assert observed["finalizationErrors"] == [] and observed["smtpValidation"]["ok"]
    run = load(folder / "capture-run.json")
    assert run["status"] == "success" and run["bindingDrift"] is False
    assert run["bindingsBefore"] == run["bindingsAfter"]
    assert run["bindingsBefore"]["sourceManifest"]["sha256"] == build_sha
    assert len(run["bindingsBefore"]["sourceFiles"]) == 377
    for relative, expected in load(folder / "manifest.json")["files"].items():
        assert digest(folder / relative) == expected
    snapshots = folder / "provenance/recipe-snapshots"
    snapshot_manifest = load(snapshots / "manifest.json")
    for recipe, sha in observed["recipeHashes"].items():
        item = snapshot_manifest["files"][recipe]
        path = snapshots / item["snapshot"]
        assert path.stat().st_size == item["bytes"] and digest(path) == item["sha256"] == sha
        assert run["bindingsBefore"]["recipes"][recipe] == {
            "bytes": item["bytes"],
            "sha256": sha,
        }
        if name != "default-002":
            assert digest(Path(recipe)) == sha, recipe
    assert digest(snapshots / "v9-source-build-manifest.json") == build_sha
    startup = folder / "provenance/startup"
    assert digest(startup / "startup.json") == observed["runtimeBefore"]["startupSha256"]
    assert digest(startup / "runtime-start.json") == observed["runtimeBefore"]["runtimeStartSha256"]
    runtime = load(startup / "runtime-start.json")
    assert runtime["node"] == "v22.23.2" and len(runtime["files"]) == 4307
    for relative, binding in runtime["files"].items():
        if relative.startswith("dist/"):
            assert binding == run["bindingsBefore"]["sourceFiles"][relative]
    launcher = load(startup / "launcher-evidence/capture-run.json")
    assert launcher["bindingDrift"] is False
    assert launcher["bindingsBefore"] == launcher["bindingsAfter"]
    assert load(startup / "completed.json")["exitCode"] == 4294967295
    assert not (startup / "runtime-ending.json").exists()
    assert_raw_evidence(folder, observed, capture)


def assert_raw_evidence(folder, observed, capture):
    tables = {
        "users",
        "roles",
        "links",
        "permissions",
        "rolePermissions",
        "userPermissions",
        "teams",
        "teamMembers",
        "documents",
        "reviews",
    }
    for record in [
        *observed["authentication"],
        *observed["management"],
        *observed["documentAttempts"],
    ]:
        for side in ["before", "after"]:
            assert set(record[side]) == {
                "postgres",
                "mongo",
                "redis",
                "databaseStarted",
                "databaseFinished",
            }
            assert set(record[side]["postgres"]) == tables
        if "responseBase64" in record:
            raw(record, "responseBase64", "response", "responseSha256")
    for step in observed["steps"]:
        if step["kind"] == "http":
            raw(step, "responseBase64", "response", "responseSha256")
        for message in step["messages"]:
            raw(message, "bodyBase64", "body", "bodySha256")
    assert_model_and_mail_evidence(folder, observed, capture)
    expected = capture["expectedCounts"]
    assert len(observed["authentication"]) == expected["authentication"] == 14
    assert len(observed["management"]) == expected["management"] == 31
    assert len(observed["steps"]) == expected["documentSteps"]
    assert sum(len(step["messages"]) for step in observed["steps"]) == expected["messages"]
    assert all(record["unexpectedMessages"] == [] for record in observed["management"])
    diagnostics = folder / "checkpoint-io.jsonl"
    if diagnostics.exists():
        rows = [json.loads(line) for line in diagnostics.read_text("utf-8").splitlines()]
        assert all(row["winerror"] in {5, 32} and not row["retryExhausted"] for row in rows)


def assert_model_and_mail_evidence(folder, observed, capture):
    for kind in ["embedding", "chat"]:
        path = folder / f"{kind}-requests.jsonl"
        model = observed["models"][kind]
        assert digest(path) == model["logSha256"]
        calls = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
        assert calls == model["calls"]
        assert len(calls) == capture["expectedCounts"][kind]
        assert load(folder / f"provenance/models/{kind}-ready.json") == model["ready"]
        for call in calls:
            raw(call, "bodyBase64", "body", "bodySha256")
            raw(call, "responseBase64", "response", "responseSha256")
    for mail in observed["smtpMessages"]:
        assert (
            hashlib.sha256(base64.b64decode(mail["bodyBase64"], validate=True)).hexdigest()
            == mail["sha256"]
        )
    assert len(observed["smtpMessages"]) == capture["expectedCounts"]["smtp"] == 2
