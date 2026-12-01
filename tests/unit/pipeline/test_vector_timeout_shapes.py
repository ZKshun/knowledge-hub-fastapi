"""Real HTTP replay of original ES body-timeout and connection-pool observations."""

import asyncio
import hashlib
import json
from pathlib import Path

import pytest
from aiohttp import web

from knowledge_hub.integrations.elasticsearch.client import create_client

ROOT = Path(__file__).resolve().parents[3]
ARCHIVE = ROOT / "tests/fixtures/contracts/v3/vector"
SOURCE = json.loads((ARCHIVE / "timeout-shapes.json").read_bytes())


def test_original_timeout_shapes_and_recipe_are_hash_bound() -> None:
    manifest = json.loads((ARCHIVE / "timeout-shapes-manifest.json").read_bytes())
    assert (
        SOURCE["sourceCommit"]
        == manifest["sourceCommit"]
        == "96707be645ed649dbf306b2c8585016dbb4f7ebc"
    )
    for name, digest in manifest["artifacts"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
    recipe = ROOT / "scripts/legacy_v3/vector_timeout_shapes.cjs"
    assert hashlib.sha256(recipe.read_bytes()).hexdigest() == SOURCE["recipeSha256"]


@pytest.mark.parametrize("source", SOURCE["results"], ids=lambda item: item["mode"])
async def test_body_idle_timeout_retry_and_connection_limit_match_original(source: dict) -> None:
    mode = source["mode"]
    attempts = active = maximum = 0
    release = asyncio.Event()

    async def handle(request: web.Request) -> web.StreamResponse:
        nonlocal attempts, active, maximum
        attempts += 1
        active += 1
        maximum = max(maximum, active)
        response = web.StreamResponse(
            headers={"x-elastic-product": "Elasticsearch", "content-type": "application/json"}
        )
        await response.prepare(request)
        try:
            if mode == "first-body-stall" and attempts == 1:
                await response.write(b'{"status":')
                await release.wait()
            elif mode == "streaming-body":
                await response.write(b'{"status":"green","padding":"')
                for _ in range(6):
                    await asyncio.sleep(0.03)
                    await response.write(b"a")
                await asyncio.sleep(0.03)
                await response.write(b'"}')
            else:
                if mode == "parallel-connections":
                    await asyncio.sleep(0.15)
                await response.write(b'{"status":"green"}')
            await response.write_eof()
        except ConnectionResetError:
            pass
        finally:
            active -= 1
        return response

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", handle)
    runner = web.AppRunner(app, shutdown_timeout=0.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    client = create_client(f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}")
    try:
        if mode != "parallel-connections":
            # Only diagnostic timeout scaling, equivalent to original Client's
            # requestTimeout constructor option; no timing/retry algorithm stub.
            client._request_timeout = source["timeoutMs"] / 1000
            client.transport.node_pool.all()[0].config.request_timeout = client._request_timeout
        responses = await asyncio.gather(
            *(client.cluster.health() for _ in range(16 if mode == "parallel-connections" else 1))
        )
        assert [response.body for response in responses] == source["values"]
        assert attempts == source["attempts"]
        if mode == "parallel-connections":
            assert maximum == source["maximumConcurrent"] == 16
            assert client.transport.node_pool.all()[0].config.connections_per_node == 256
            assert client.transport.node_pool.all()[0].session.connector.limit == 256
    finally:
        await client.close()
        release.set()
        await runner.cleanup()


def test_default_timeout_is_bound_to_both_client_and_node() -> None:
    client = create_client("http://127.0.0.1:9200")
    assert (
        client._request_timeout == client.transport.node_pool.all()[0].config.request_timeout == 600
    )


async def test_cancel_during_response_body_propagates_without_retry() -> None:
    started = asyncio.Event()
    release = asyncio.Event()
    attempts = 0

    async def handle(request: web.Request) -> web.StreamResponse:
        nonlocal attempts
        attempts += 1
        response = web.StreamResponse(headers={"x-elastic-product": "Elasticsearch"})
        await response.prepare(request)
        await response.write(b'{"status":')
        started.set()
        await release.wait()
        return response

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", handle)
    runner = web.AppRunner(app, shutdown_timeout=0.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    client = create_client(f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}")
    task = asyncio.create_task(client.cluster.health())
    try:
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert attempts == 1
    finally:
        await client.close()
        release.set()
        await runner.cleanup()
    assert client.transport.node_pool.all()[0].session is None
