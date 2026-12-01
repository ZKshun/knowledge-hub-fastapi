"""Python HTTP ownership and source's independent concurrent Chat calls."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from aiohttp import web

from knowledge_hub.core.config import Settings
from knowledge_hub.modules.pipeline.extraction import ExtractionService


@asynccontextmanager
async def loopback(handler) -> AsyncIterator[str]:
    app = web.Application()
    app.router.add_post("/v1/chat/completions", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    try:
        yield f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/v1"
    finally:
        await runner.cleanup()


def service_for(base: str) -> ExtractionService:
    return ExtractionService(
        Settings(_env_file=None, openai_api_key="synthetic", openai_base_url=base)
    )


async def test_cancel_body_read_then_close_owned_client() -> None:
    entered, release = asyncio.Event(), asyncio.Event()

    async def handle(request: web.Request) -> web.StreamResponse:
        await request.read()
        response = web.StreamResponse(headers={"content-type": "application/json"})
        await response.prepare(request)
        entered.set()
        await release.wait()
        return response

    async with loopback(handle) as base:
        service = service_for(base)
        task = asyncio.create_task(service.extract("synthetic", None, "title"))
        try:
            await asyncio.wait_for(entered.wait(), 3)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await service.close()
            assert service._model is not None
            assert service._model._client is not None
            assert service._model._client.is_closed
            await service.close()
        finally:
            release.set()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await service.close()


async def test_three_calls_reach_provider_before_any_response() -> None:
    calls = []
    all_entered = asyncio.Event()

    async def handle(request: web.Request) -> web.Response:
        calls.append(await request.json())
        if len(calls) == 3:
            all_entered.set()
        await asyncio.wait_for(all_entered.wait(), 3)
        return web.json_response(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"entities": [], "relations": []}),
                        },
                        "finish_reason": "stop",
                    }
                ]
            }
        )

    async with loopback(handle) as base:
        service = service_for(base)
        try:
            results = await asyncio.gather(
                *(service.extract(f"content-{i}", None, "title") for i in range(3))
            )
            assert len(calls) == len(results) == 3
            assert all(result.entities == result.relations == [] for result in results)
        finally:
            await service.close()
