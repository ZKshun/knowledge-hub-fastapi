"""Fixed original requests catch missing mapping, changed fields and failure boundaries."""

import asyncio
import hashlib
import importlib
import json
import math
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from aiohttp import web

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.pipeline.models import DocumentChunk

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v3/vector"


@dataclass
class FixedClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 1, 0, 0, 0, 123000, UTC)


def original(name: str) -> dict[str, Any]:
    return json.loads((ARCHIVE / f"{name}.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def chunks(name: str) -> list[DocumentChunk]:
    if name == "nonfinite":
        return [
            DocumentChunk(
                chunk_id="chunk-A",
                document_id=DocumentId("9007199254740993"),
                document_title="标题 🦊",
                content="正文\nA",
                chunk_index=0,
                total_chunks=2,
                embedding=[math.nan, math.inf, -math.inf],
            )
        ]
    output = []
    fields = {
        "chunkId": "chunk_id",
        "documentId": "document_id",
        "documentTitle": "document_title",
        "chunkIndex": "chunk_index",
        "totalChunks": "total_chunks",
        "categoryId": "category_id",
        "authorId": "author_id",
        "teamId": "team_id",
        "docStatus": "doc_status",
        "publishTime": "publish_time",
    }
    for item in original(name)["inputChunks"]:
        output.append(DocumentChunk(**{fields.get(k, k): v for k, v in item.items()}))
    return output


class Endpoint:
    def __init__(self, name: str) -> None:
        self.name = name
        self.exists = name not in {"missing_index", "create_race", "create_failure"}
        self.requests: list[dict[str, Any]] = []
        self.bulk_body: dict[str, Any] | None = None

    async def handle(self, request: web.Request) -> web.Response:
        raw = await request.read()
        self.requests.append(
            {"method": request.method, "url": request.raw_path, "bodyUtf8": raw.decode("utf-8")}
        )
        status, body = self.response(request)
        return web.json_response(
            body, status=status, headers={"x-elastic-product": "Elasticsearch"}
        )

    def response(self, request: web.Request) -> tuple[int, object]:
        def error(status: int, kind: str, reason: str) -> tuple[int, object]:
            return status, {
                "error": {
                    "root_cause": [{"type": kind, "reason": reason}],
                    "type": kind,
                    "reason": reason,
                },
                "status": 400,
            }

        if request.path == "/_cluster/health":
            if self.name.startswith("health_"):
                return error(int(self.name[7:]), "synthetic_error", "health failed")
            return 200, {"status": "red"}
        if request.method == "HEAD":
            return (200 if self.exists else 404), {}
        if request.method == "PUT":
            self.exists = True
            if self.name in {"create_race", "create_failure"}:
                kind, reason = (
                    ("resource_already_exists_exception", "already exists")
                    if self.name == "create_race"
                    else ("mapper_parsing_exception", "invalid dims")
                )
                return error(400, kind, reason)
            return 200, {"acknowledged": True}
        if request.path.endswith("_delete_by_query"):
            if self.name in {"delete_failure", "delete_missing"}:
                status, kind, reason = (
                    (500, "synthetic_error", "delete failed")
                    if self.name == "delete_failure"
                    else (404, "index_not_found_exception", "missing")
                )
                return error(status, kind, reason)
            return 200, {"deleted": 2}
        return self.bulk_response()

    def bulk_response(self) -> tuple[int, object]:
        if self.bulk_body is not None:
            return 200, self.bulk_body
        items = [
            {"index": {"_id": "chunk-A", "status": 201}},
            {"index": {"_id": "chunk-B", "status": 201}},
        ]
        if self.name == "bulk_partial":
            items[1]["index"]["error"] = {
                "type": "mapper_parsing_exception",
                "reason": "bad vector",
            }
        return 200, {"errors": self.name in {"bulk_partial", "bulk_empty_errors"}, "items": items}


@pytest.fixture
async def endpoint(request: pytest.FixtureRequest) -> AsyncIterator[tuple[Endpoint, str]]:
    server = Endpoint(request.param)
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", server.handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    port = site._server.sockets[0].getsockname()[1]
    try:
        yield server, f"http://127.0.0.1:{port}"
    finally:
        await runner.cleanup()


def make_index(node: str, *, enabled: bool = True) -> Any:
    name = "knowledge_hub.modules.pipeline.vector_index"
    assert importlib.util.find_spec(name) is not None, "VectorIndex adapter is not implemented"
    module = importlib.import_module(name)
    return module.ElasticsearchVectorIndex(
        enabled=enabled, node=node, embedding_dimension=3, clock=FixedClock()
    )


def parsed_requests(requests: list[dict[str, Any]]) -> list[tuple[str, str, object]]:
    output = []
    for item in requests:
        raw = item["bodyUtf8"]
        body = (
            [json.loads(line) for line in raw.splitlines()]
            if "/_bulk" in item["url"]
            else (json.loads(raw) if raw else None)
        )
        output.append((item["method"], item["url"], body))
    return output


@pytest.mark.parametrize(
    "endpoint",
    [
        "missing_index",
        "existing_index",
        "disabled",
        "create_race",
        "create_failure",
        "delete_failure",
        "delete_missing",
        "bulk_partial",
        "bulk_empty_errors",
        "nonfinite",
    ],
    indirect=True,
)
async def test_original_index_wire_and_failure_boundaries(endpoint: tuple[Endpoint, str]) -> None:
    server, node = endpoint
    source = original(server.name)
    index = make_index(node, enabled=server.name != "disabled")
    steps: list[dict[str, object]] = []
    try:
        for label, call in [
            ("initialize", index.initialize),
            ("delete", lambda: index.delete_by_doc_id(DocumentId("9007199254740993"))),
            ("index", lambda: index.index_chunks(chunks(server.name))),
            ("empty_index", lambda: index.index_chunks([])),
            ("close", index.close),
        ]:
            try:
                await call()
                steps.append({"label": label, "error": None})
            except Exception as exc:
                steps.append({"label": label, "error": {"name": "Error", "message": str(exc)}})
    finally:
        await index.close()
    assert steps == source["steps"]
    assert parsed_requests(server.requests) == parsed_requests(source["requests"])


@pytest.mark.parametrize(
    "endpoint",
    ["health_429", "health_500", "health_502", "health_503", "health_504"],
    indirect=True,
)
async def test_original_retry_status_and_permanent_startup_degradation(
    endpoint: tuple[Endpoint, str],
) -> None:
    server, node = endpoint
    index = make_index(node)
    try:
        await index.initialize()
        await index.delete_by_doc_id(DocumentId("9007199254740993"))
        await index.index_chunks(chunks("existing_index"))
    finally:
        await index.close()
    assert parsed_requests(server.requests) == parsed_requests(original(server.name)["requests"])


async def test_invalid_client_constructor_is_not_swallowed() -> None:
    index = make_index("not a URL")
    with pytest.raises(ValueError):
        await index.initialize()
    await index.close()


def test_fixed_original_archive_is_complete_and_unchanged() -> None:
    manifest = json.loads((ARCHIVE / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["sourceCommit"] == "96707be645ed649dbf306b2c8585016dbb4f7ebc"
    for item in manifest["captures"]:
        assert hashlib.sha256((ARCHIVE / item["file"]).read_bytes()).hexdigest() == item["sha256"]
    supplement = original("supplement-manifest")
    root = Path(__file__).resolve().parents[3]
    for item in supplement["artifacts"]:
        assert hashlib.sha256((root / item["path"]).read_bytes()).hexdigest() == item["sha256"]


def test_json_numbers_and_surrogates_follow_fixed_original_serializer() -> None:
    from knowledge_hub.integrations.elasticsearch.client import OriginalJsonSerializer

    source = original("numbers")
    serializer = OriginalJsonSerializer()
    for item in source["observations"]:
        data = (
            {"content": chr(0xD800)}
            if item["input"] == "lone-surrogate"
            else {"embedding": [float(item["input"])]}
        )
        assert serializer.dumps(data) == item["body"].encode("utf-8")


async def test_connection_reset_preserves_original_retry_backoff() -> None:
    from knowledge_hub.integrations.elasticsearch.client import create_client

    moments = []
    loop = asyncio.get_running_loop()

    async def drop(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read(8192)
        moments.append(loop.time())
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(drop, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    client = create_client(f"http://127.0.0.1:{port}")
    try:
        from elastic_transport import ConnectionError

        with pytest.raises(ConnectionError):
            await client.cluster.health()
    finally:
        await client.close()
        server.close()
        await server.wait_closed()
    assert len(moments) == len(original("connection_reset")["requests"]) == 4
    assert 0.95 <= moments[1] - moments[0] < 2.2
    assert all(
        1.95 <= later - earlier < 4.2
        for earlier, later in zip(moments[1:], moments[2:], strict=False)
    )


@pytest.mark.parametrize("endpoint", ["existing_index"], indirect=True)
async def test_bulk_error_count_uses_original_javascript_truthiness(
    endpoint: tuple[Endpoint, str],
) -> None:
    server, node = endpoint
    index = make_index(node)
    try:
        await index.initialize()
        for item in original("bulk-errors")["observations"]:
            server.bulk_body = item["response"]
            if item["error"] is None:
                await index.index_chunks(chunks("existing_index"))
            else:
                with pytest.raises(RuntimeError, match=item["error"]["message"]):
                    await index.index_chunks(chunks("existing_index"))
    finally:
        await index.close()


async def test_effective_timeout_and_no_timeout_retry() -> None:
    from elastic_transport import ConnectionTimeout

    from knowledge_hub.integrations.elasticsearch.client import create_client

    requests = []
    writers = []

    async def hang(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        requests.append(await reader.read(8192))
        writers.append(writer)
        await reader.read()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(hang, "127.0.0.1", 0)
    client = create_client(f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
    try:
        source_timeout = original("effective-options")["effectiveOptions"]["request timeout"] / 1000
        # Client options override the node's default on each request, as in Node.
        assert client._request_timeout == source_timeout == 600
        with pytest.raises(ConnectionTimeout):
            await client.options(request_timeout=0.04).cluster.health()
        assert len(requests) == len(original("timeout")["requests"]) == 1
    finally:
        await client.close()
        for writer in writers:
            writer.close()
            await writer.wait_closed()
        server.close()
        await server.wait_closed()


async def test_cancelled_initialization_propagates_and_client_can_close() -> None:
    started = asyncio.Event()
    release = asyncio.Event()

    async def held(request: web.Request) -> web.Response:
        started.set()
        await release.wait()
        return web.json_response({"status": "red"}, headers={"x-elastic-product": "Elasticsearch"})

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", held)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    other = make_index(f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}")
    task = asyncio.create_task(other.initialize())
    try:
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        release.set()
        await other.close()
        await runner.cleanup()
