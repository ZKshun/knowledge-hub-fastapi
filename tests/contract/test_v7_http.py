"""Original parser/URI/public/anonymous boundaries, requiring no database access."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore
from tests.contract.comparison import assert_equivalent

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v7/http"
ORIGINAL = json.loads((FIXTURES / "default.json").read_text(encoding="utf-8"))
ANONYMOUS = [
    row
    for row in ORIGINAL["observations"]
    if row["case"]["name"].startswith(
        ("route-None-", "public-invalid-", "precedence-None-", "routing-None-", "method-None-")
    )
]


@pytest.mark.parametrize("row", ANONYMOUS, ids=lambda row: row["case"]["name"])
async def test_v7_original_anonymous_http(row: dict[str, Any]) -> None:
    app = create_app(
        Settings(
            rabbitmq_enabled=False,
            elasticsearch_enabled=False,
            neo4j_enabled=False,
            rustfs_enabled=False,
        ),
        document_store=MemoryStore(),
    )
    request = row["request"]
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client,
    ):
        response = await client.request(
            request["method"],
            request["path"],
            headers=request["headers"],
            content=bytes.fromhex(request["bodyHex"]),
        )
        get_response = (
            await client.get(request["path"], headers=request["headers"])
            if request["method"] == "HEAD"
            else None
        )
    expected = row["response"]
    assert response.status_code == expected["status"]
    original_headers = {name.lower(): value for name, value in expected["headers"]}
    assert response.headers.get("content-type") == original_headers.get("content-type")
    raw = bytes.fromhex(expected["bodyHex"])
    if raw and original_headers.get("content-type", "").startswith("application/json"):
        assert_equivalent(json.loads(raw), response.json())
    else:
        assert response.content == raw
        if original_headers.get("content-type", "").startswith("application/json"):
            assert get_response is not None
            original_get = next(
                item
                for item in ANONYMOUS
                if item["case"]["method"] == "GET" and item["case"]["path"] == row["case"]["path"]
            )["response"]
            get_body = bytes.fromhex(original_get["bodyHex"])
            assert int(original_headers["content-length"]) == len(get_body)
            assert int(response.headers["content-length"]) == len(get_response.content)
            assert_equivalent(json.loads(get_body), get_response.json())
        else:
            assert response.headers.get("content-length") == original_headers.get("content-length")
