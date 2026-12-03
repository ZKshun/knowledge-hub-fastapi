"""Original v9 routes exercise real guards before unconfigured stores."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.comparison import assert_equivalent

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v9/http"
ORIGINAL = json.loads((FIXTURES / "default-001/observed.json").read_text(encoding="utf-8"))
BOUNDARY = [
    row
    for row in ORIGINAL["observations"]
    if (
        row["case"]["name"].startswith("v9-route-None-") and row["response"]["status"] in (401, 403)
    )
    or row["case"]["name"].startswith("v9-tree-")
]


@pytest.mark.parametrize("row", BOUNDARY, ids=lambda row: row["case"]["name"])
async def test_v9_original_unauthenticated_and_public_roles_boundary(row: dict[str, Any]) -> None:
    app = create_app(
        Settings(
            _env_file=None,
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
    if request["method"] == "HEAD":
        assert response.content == bytes.fromhex(expected["bodyHex"]) == b""
    else:
        assert_equivalent(json.loads(bytes.fromhex(expected["bodyHex"])), response.json())
