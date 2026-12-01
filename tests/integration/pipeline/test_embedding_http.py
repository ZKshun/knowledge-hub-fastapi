"""Real TCP replay of the fixed SDK supplements, always remapped to loopback."""

import asyncio
import json
import socket
import sys
from pathlib import Path

import httpx
import pytest
from aiohttp import web

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.llm import embeddings
from knowledge_hub.integrations.llm.embeddings import EmbeddingService
from tests.unit.pipeline.test_embeddings_supplement import RECORD, settings_for

# Preserve the source probe's 3:1 delay/deadline ratio while allowing TCP setup
# under coverage. The archived 100/300ms recipe and production 600s stay intact.
_DIAGNOSTIC_TIME_SCALE = 5


class LoopbackTransport(httpx.AsyncBaseTransport):
    def __init__(self, base: str) -> None:
        self.base = base
        self.transport = httpx.AsyncHTTPTransport()
        self.urls: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host in {"127.0.0.1", "api.openai.com"}
        self.urls.append(
            str(request.url) if request.url.host == "api.openai.com" else request.url.path
        )
        request.url = httpx.URL(self.base + request.url.raw_path.decode())
        request.headers["host"] = request.url.netloc.decode()
        return await self.transport.handle_async_request(request)

    async def aclose(self) -> None:
        await self.transport.aclose()


@pytest.mark.parametrize("case", RECORD["observations"], ids=lambda item: item["recipe"]["name"])
async def test_actual_http_matches_original_sdk(
    case: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    recipe = case["recipe"]
    calls, delays = [], []

    async def handle(request: web.Request) -> web.StreamResponse:
        raw = await request.read()
        calls.append(
            {
                "method": request.method,
                "path": request.path,
                "body": json.loads(raw),
                "headers": {
                    key.lower(): value
                    for key, value in request.headers.items()
                    if key.lower()
                    in {"authorization", "openai-organization", "openai-project", "x-synthetic"}
                },
            }
        )
        if recipe.get("headersDelayMs"):
            await asyncio.sleep(recipe["headersDelayMs"] * _DIAGNOSTIC_TIME_SCALE / 1000)
        body = recipe["raw"].encode()
        response = web.StreamResponse(
            status=recipe["status"],
            headers={
                "Content-Type": recipe["type"],
                "Content-Length": str(len(body) + (10 if recipe.get("eof") else 0)),
                **recipe.get("headers", {}),
            },
        )
        try:
            await response.prepare(request)
            if recipe.get("bodyDelayMs"):
                await asyncio.sleep(recipe["bodyDelayMs"] * _DIAGNOSTIC_TIME_SCALE / 1000)
            if recipe.get("eof"):
                await response.write(b'{"data":')
                assert request.transport is not None
                request.transport.close()
            elif recipe["status"] != 204:
                await response.write(body)
        except (ConnectionError, RuntimeError):
            pass  # Timed-out clients have intentionally gone away.
        return response

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    transport = LoopbackTransport(f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}")
    if "timeoutMs" in recipe:
        monkeypatch.setattr(
            embeddings,
            "_REQUEST_TIMEOUT_SECONDS",
            recipe["timeoutMs"] * _DIAGNOSTIC_TIME_SCALE / 1000,
        )

    async def sleep(delay: float) -> None:
        delays.append(delay)

    service = EmbeddingService(
        settings_for(recipe, monkeypatch), transport=transport, sleep=sleep, random=lambda: 0.5
    )
    try:
        try:
            result = {"kind": "success", "vectors": await service.embed_batch(["x"])}
        except Exception as error:
            result = {
                "kind": "error",
                "name": getattr(error, "name", type(error).__name__),
                "message": str(error),
            }
        assert result == case["result"]
        assert calls == case["wire"]
        assert transport.urls == case["requestedURLs"]
        assert len(delays) == len(case["requestedRetryDelaysMs"])
    finally:
        await service.close()
        await runner.cleanup()


async def test_concurrent_calls_share_two_slots_and_cancellation_releases_connection() -> None:
    active = peak = 0
    started, release = asyncio.Event(), asyncio.Event()

    async def handle(request: web.Request) -> web.Response:
        nonlocal active, peak
        body = await request.json()
        active += 1
        peak = max(active, peak)
        try:
            if body["input"] == ["cancel"]:
                started.set()
                await release.wait()
            else:
                await asyncio.sleep(0.025)
            return web.json_response({"data": [{"embedding": "AACAPw=="}]})
        finally:
            active -= 1

    app = web.Application()
    app.router.add_post("/v1/embeddings", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    service = EmbeddingService(
        Settings(
            _env_file=None,
            embedding_api_key="synthetic",
            embedding_base_url=f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/v1",
            embedding_batch_size=1,
        )
    )
    try:
        values = await asyncio.gather(
            service.embed_batch(["a", "b", "c"]), service.embed_batch(["d", "e", "f"])
        )
        assert values == [[[1.0]] * 3] * 2
        assert peak == 2
        task = asyncio.create_task(service.embed_batch(["cancel"]))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        release.set()
        assert await service.embed_batch(["after-cancel"]) == [[1.0]]
    finally:
        release.set()
        await service.close()
        await runner.cleanup()


async def test_synthetic_provider_cli_marker_returns_400(tmp_path: Path) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "scripts/legacy_v3/embedding_server.py",
        "--port",
        str(port),
        "--log",
        str(tmp_path / "provider.jsonl"),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with httpx.AsyncClient() as client:
            for _ in range(100):
                try:
                    await client.get(f"http://127.0.0.1:{port}")
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.01)
            response = await client.post(
                f"http://127.0.0.1:{port}/v1/embeddings",
                json={
                    "input": ["prefix __KH_SYNTHETIC_EMBEDDING_ERROR__ suffix"],
                    "model": "fixture",
                },
            )
        assert response.status_code == 400
        assert response.json()["error"]["type"] == "fixture_error"
    finally:
        process.terminate()
        await asyncio.wait_for(process.communicate(), timeout=5)
