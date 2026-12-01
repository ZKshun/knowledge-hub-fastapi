"""Independent original probes catch HEAD degradation, extra writes and wrong catch branches."""

import hashlib
import json
import logging
from asyncio import Server
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

import pytest
from aiohttp import web

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.pipeline.search_index import ElasticsearchSearchIndex

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v4/search"
SOURCE = json.loads((ARCHIVE / "review-regressions.json").read_text(encoding="utf-8"))


class ReviewEndpoint:
    def __init__(self, scenario: str) -> None:
        self.scenario = scenario
        self.requests: list[str] = []

    async def handle(self, request: web.Request) -> web.Response:
        await request.read()
        self.requests.append(request.method + " " + request.raw_path)
        headers = {"x-elastic-product": "Elasticsearch"}
        if request.path == "/_cluster/health":
            return web.json_response({"status": "green"}, headers=headers)
        if request.method == "HEAD":
            return web.Response(
                status=302 if self.scenario == "head_302" else 200,
                headers=headers,
            )
        if request.path == "/kh_document":
            return web.json_response(
                {"error": {"type": "resource_already_exists_exception"}},
                status=400,
                headers=headers,
            )
        if (
            self.scenario == "index_redirect"
            and request.method == "PUT"
            and request.path.startswith("/kh_document/_doc/")
        ):
            return web.json_response(
                {"result": "redirect"},
                status=302,
                headers={**headers, "location": "/redirect-target"},
            )
        if self.scenario == "cause_array":
            return web.json_response(
                {"error": {"type": False, "caused_by": []}}, status=500, headers=headers
            )
        return web.json_response({"result": "ok"}, headers=headers)


@asynccontextmanager
async def review_endpoint(scenario: str) -> AsyncIterator[tuple[ReviewEndpoint, str]]:
    endpoint = ReviewEndpoint(scenario)
    app = web.Application()
    app.router.add_route("*", "/{path:.*}", endpoint.handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    assert site._server is not None
    port = cast(Server, site._server).sockets[0].getsockname()[1]
    try:
        yield endpoint, f"http://127.0.0.1:{port}"
    finally:
        await runner.cleanup()


def test_review_evidence_binds_fixed_original_build_and_recipe() -> None:
    manifest = json.loads((ARCHIVE / "review-regressions-manifest.json").read_text("utf-8"))
    assert (
        hashlib.sha256((ARCHIVE / manifest["file"]).read_bytes()).hexdigest() == manifest["sha256"]
    )
    recipe = ARCHIVE.parents[4] / "scripts/legacy_v4/search_review_capture.cjs"
    assert hashlib.sha256(recipe.read_bytes()).hexdigest() == manifest["recipeSha256"]
    build = json.loads((ARCHIVE.parent / "lifecycle/source-build.json").read_text("utf-8"))
    assert manifest["sourceCommit"] == SOURCE["source"] == build["source_commit"]
    compiled = next(
        item
        for item in build["compiled_files"]
        if item["path"] == "dist/pipeline/search-index.service.js"
    )
    assert manifest["compiledSha256"] == SOURCE["compiledSha256"] == compiled["sha256"]


@pytest.mark.parametrize("source", SOURCE["observations"], ids=lambda item: item["scenario"])
async def test_reviewed_original_head_redirect_and_cause_array_trace(
    source: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="knowledge_hub.modules.pipeline.search_index")
    async with review_endpoint(source["scenario"]) as (endpoint, node):
        service = ElasticsearchSearchIndex(enabled=True, node=node)
        steps = []
        try:
            for label, call in [
                ("initialize", service.initialize),
                ("index", lambda: service.index_document({"id": "review-owned"})),
                ("delete", lambda: service.delete_document("review-owned")),
            ]:
                try:
                    await call()
                    steps.append({"label": label, "error": None})
                except Exception as error:
                    message = getattr(error, "message", UNDEFINED)
                    steps.append(
                        {
                            "label": label,
                            "error": {
                                "name": getattr(error, "name", type(error).__name__),
                                "message": str(error) if message is UNDEFINED else message,
                            },
                        }
                    )
            assert endpoint.requests == source["requests"]
            assert steps == source["steps"]
            assert [
                [record.levelname.lower(), record.getMessage().replace(node, "<NODE>")]
                for record in caplog.records
                if record.name == "knowledge_hub.modules.pipeline.search_index"
            ] == source["logs"]
        finally:
            await service.close()
