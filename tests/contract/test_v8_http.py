"""New protected routes must execute the real authentication boundary before business."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.comparison import assert_equivalent

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v8/http"
ORIGINAL = json.loads((FIXTURES / "default/observed.json").read_text(encoding="utf-8"))
ANONYMOUS = [
    row
    for row in ORIGINAL["observations"]
    if row["case"]["name"].startswith("route-None-")
    and (
        row["request"]["path"].startswith(("/users", "/roles"))
        or row["request"]["path"] == "/auth/logout"
    )
]


@pytest.mark.parametrize("row", ANONYMOUS, ids=lambda row: row["case"]["name"])
async def test_v8_original_anonymous_management_http(row: dict[str, Any]) -> None:
    # Missing Bearer fails in the production guard before DI/DB access; no fake auth.
    app = create_app(
        Settings(
            rabbitmq_enabled=False,
            elasticsearch_enabled=False,
            neo4j_enabled=False,
            rustfs_enabled=False,
        )
    )
    request = row["request"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.request(
            request["method"],
            request["path"],
            headers=request["headers"],
            content=bytes.fromhex(request["bodyHex"]),
        )
    expected = row["response"]
    headers = {name.lower(): value for name, value in expected["headers"]}
    assert response.status_code == expected["status"]
    assert response.headers.get("content-type") == headers.get("content-type")
    assert_equivalent(json.loads(bytes.fromhex(expected["bodyHex"])), response.json())
