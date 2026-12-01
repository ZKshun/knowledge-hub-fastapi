"""Synthetic HTTP responses corresponding to the fixed original Search captures."""

from asyncio import Server
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

from aiohttp import web

from knowledge_hub.core.json_values import UNDEFINED


def error_body(kind: str, reason: str) -> dict[str, object]:
    return {
        "error": {"root_cause": [{"type": kind, "reason": reason}], "type": kind, "reason": reason},
        "status": 400,
    }


class SearchEndpoint:
    def __init__(self, scenario: str, response_body: object = UNDEFINED) -> None:
        self.scenario = scenario
        self.response_body = response_body
        self.requests: list[dict[str, str]] = []
        self.headers: list[dict[str, str]] = []

    async def handle(self, request: web.Request) -> web.Response:
        raw = await request.read()
        self.requests.append(
            {"method": request.method, "url": request.raw_path, "bodyUtf8": raw.decode("utf-8")}
        )
        self.headers.append(
            {
                key: request.headers[key]
                for key in ("accept", "content-type")
                if key in request.headers
            }
        )
        status, body = self.response(request.method, request.path)
        headers = {"x-elastic-product": "Elasticsearch"}
        if self.scenario == "missing_product_init" or (
            self.scenario == "missing_product_index" and request.method == "PUT"
        ):
            headers = {}
        if self.scenario == "delete_404_empty" and request.method == "DELETE":
            return web.Response(status=status, headers=headers, content_type="application/json")
        return web.json_response(body, status=status, headers=headers)

    def response(self, method: str, path: str) -> tuple[int, object]:
        scenario = self.scenario
        if path == "/_cluster/health":
            return self.health_response()
        if method == "HEAD":
            return (
                500
                if scenario == "exists_500"
                else 404
                if scenario in {"missing", "create_race", "create_failure"}
                else 200,
                {},
            )
        if self.response_body is not UNDEFINED:
            return 500, self.response_body
        if method == "PUT" and path == "/kh_document":
            if scenario == "create_race":
                return 400, error_body("resource_already_exists_exception", "already exists")
            if scenario == "create_failure":
                return 400, error_body("mapper_parsing_exception", "bad mapping")
            return 200, {"acknowledged": True}
        if method == "DELETE":
            return self.delete_response()
        if scenario in {"index_299", "index_302"}:
            return int(scenario[6:]), {"result": "ok"}
        if scenario in {"index_400", "index_503"}:
            return int(scenario[6:]), error_body("synthetic_error", "index failed")
        return 201, {"result": "created"}

    def health_response(self) -> tuple[int, object]:
        if self.scenario in {
            "missing_product_init",
            "missing_product_index",
            "index_299",
            "index_302",
            "delete_302",
        }:
            return 200, {"status": "green"}
        if self.scenario == "health_null":
            return 200, None
        if self.scenario == "health_no_status":
            return 200, {}
        if self.scenario in {"health_500", "health_503"}:
            return int(self.scenario[7:]), error_body("synthetic_error", "health failed")
        return 200, {"status": "red"}

    def delete_response(self) -> tuple[int, object]:
        responses: dict[str, tuple[int, object]] = {
            "delete_302": (302, {"result": "ok"}),
            "delete_404": (404, error_body("document_missing_exception", "missing")),
            "delete_404_empty": (404, None),
            "delete_500": (500, error_body("synthetic_error", "delete failed")),
            "delete_message404": (500, error_body("synthetic_error", "contains 404")),
            "delete_false": (500, False),
            "delete_zero": (500, 0),
            "delete_number": (500, 42),
            "delete_null": (500, None),
            "delete_array": (500, []),
            "delete_object": (500, {"message": "plain"}),
        }
        return responses.get(self.scenario, (200, {"result": "deleted"}))


@asynccontextmanager
async def search_endpoint(
    scenario: str, response_body: object = UNDEFINED
) -> AsyncIterator[tuple[SearchEndpoint, str]]:
    endpoint = SearchEndpoint(scenario, response_body)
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
