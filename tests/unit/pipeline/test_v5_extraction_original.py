"""Replay fixed v5 original extraction against real synthetic loopback HTTP."""

import hashlib
import json
import logging
import re
from dataclasses import asdict
from pathlib import Path

import pytest
from aiohttp import web

from knowledge_hub.core.config import Settings
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.pipeline.extraction import ExtractionService

FIXTURES = Path(__file__).parents[2] / "fixtures/contracts/v5/extraction"
RECORD = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))
SUPPLEMENT = json.loads((FIXTURES / "supplement.json").read_text(encoding="utf-8"))
REVIEW = json.loads((FIXTURES / "review.json").read_text(encoding="utf-8"))
HEADER_NAMES = {
    "authorization",
    "content-type",
    "openai-organization",
    "openai-project",
    "x-synthetic",
    "x-stainless-helper-method",
}


def settings_for(recipe: dict, base: str) -> Settings:
    values = {
        "OPENAI_API_KEY": "synthetic-local-key",
        "OPENAI_BASE_URL": base + recipe.get("baseSuffix", ""),
        **recipe.get("config", {}),
        **recipe.get("env", {}),
    }
    return Settings(_env_file=None, **values)


def observed_error(error: Exception) -> dict:
    name = getattr(error, "name", "TypeError" if isinstance(error, TypeError) else "Error")
    return {"kind": "error", "name": name, "message": str(error)}


def stable_logs(lines: list[str]) -> list[str]:
    return [re.sub(r"elapsed=\d+ms", "elapsed=<clock>ms", line) for line in lines]


@pytest.mark.parametrize(
    "case",
    RECORD["observations"] + SUPPLEMENT["observations"] + REVIEW["observations"],
    ids=lambda case: case["recipe"]["name"],
)
async def test_original_extraction(case: dict, caplog: pytest.LogCaptureFixture) -> None:
    import asyncio

    caplog.set_level(logging.INFO, logger="knowledge_hub.modules.pipeline.extraction")
    recipe = case["recipe"]
    wire = []

    async def handle(request: web.Request) -> web.StreamResponse:
        raw = (await request.read()).decode()
        wire.append(
            {
                "method": request.method,
                "path": request.path_qs,
                "raw": raw,
                "body": json.loads(raw),
                "headers": {
                    k.lower(): v for k, v in request.headers.items() if k.lower() in HEADER_NAMES
                },
            }
        )
        expected = case["responses"][min(len(wire) - 1, len(case["responses"]) - 1)]
        if expected.get("disconnect"):
            assert request.transport is not None
            request.transport.close()
            return web.Response()
        if recipe.get("headersDelayMs"):
            await asyncio.sleep(recipe["headersDelayMs"] / 1000)
        raw_response = expected["raw"].encode()
        response = web.StreamResponse(
            status=expected["status"],
            headers={
                **expected["headers"],
                "content-length": str(len(raw_response) + (10 if recipe.get("eof") else 0)),
            },
        )
        try:
            await response.prepare(request)
            if recipe.get("bodyDelayMs"):
                await asyncio.sleep(recipe["bodyDelayMs"] / 1000)
            if recipe.get("eof"):
                await response.write(b'{"choices":')
                assert request.transport is not None
                request.transport.close()
            else:
                await response.write(raw_response)
                await response.write_eof()
        except (ConnectionError, RuntimeError):
            pass  # The deliberate header deadline closes the original connection too.
        return response

    app = web.Application()
    app.router.add_route("*", "/{path:.*}", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/v1"
    service = ExtractionService(settings_for(recipe, base))
    try:
        if recipe.get("mode") == "config":
            assert service._model is not None
            config = service._model.config
            assert {
                "model": config.model,
                "temperature": 0.1,
                "timeout": config.timeout_ms,
                "maxRetries": 0,
                "apiKey": config.api_key,
                "baseURL": "$BASE" if config.base_url == base else config.base_url,
            } == case["effective"]["chat"]
        else:
            try:
                value = await service.extract(
                    UNDEFINED
                    if recipe.get("omitContent")
                    else recipe.get("content", "合成财务部负责差旅报销。"),
                    recipe.get("heading"),
                    recipe.get("title", "合成制度"),
                )
                result = {"kind": "success", "value": asdict(value)}
            except Exception as error:
                result = observed_error(error)
            assert result == case["result"]
        assert wire == case["wire"]
        actual_logs = [
            item.getMessage()
            for item in caplog.records
            if item.name == "knowledge_hub.modules.pipeline.extraction"
        ]
        assert stable_logs(actual_logs) == stable_logs(case["logs"])
    finally:
        await service.close()
        await runner.cleanup()


def test_original_capture_hashes() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((FIXTURES / name).read_bytes()).hexdigest() == digest
    for name, digest in manifest["recipes"].items():
        assert hashlib.sha256((Path("scripts/legacy_v5") / name).read_bytes()).hexdigest() == digest
