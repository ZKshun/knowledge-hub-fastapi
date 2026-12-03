import hashlib
import json
from pathlib import Path

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore
from tests.support.v7_contract_identity import ContractIdentityStore, authenticated_headers
from tests.support.v9_identity_ports import HistoricalPermissionStore

FIXTURES = Path(__file__).parents[1] / "fixtures/contracts"
SUPPLEMENT = json.loads((FIXTURES / "v1-http-boundaries.json").read_text(encoding="utf-8"))
V6_FORM = next(
    case
    for case in json.loads(
        (FIXTURES / "v6/http/regression-extra.json").read_text(encoding="utf-8")
    )["observations"]
    if case["name"] == "form-status-string"
)


@pytest.mark.parametrize(
    "case",
    SUPPLEMENT["cases"],
    ids=lambda c: c.get("reviewSupplement") or c["method"] + c["path"] + str(c.get("rawBody"))[:80],
)
async def test_real_legacy_transport_behavior_is_preserved(case):
    store = MemoryStore()
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=store,
        identity_store=ContractIdentityStore(),
        permission_store=HistoricalPermissionStore(),
    )
    body = case["rawBody"]
    if "rawBodyHex" in case:
        body = bytes.fromhex(case["rawBodyHex"])
    if "rawBodySpec" in case:
        spec = case["rawBodySpec"]
        body = json.dumps({"title": "x" * spec["titleLength"], "content": spec["content"]})
    if body is not None:
        encoded = body if isinstance(body, bytes) else body.encode()
        assert hashlib.sha256(encoded).hexdigest() == case["rawBodySha256"]
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
            headers=authenticated_headers(app),
        ) as client:
            headers = {}
            if case.get("requestContentType") is not None:
                headers["content-type"] = case["requestContentType"]
            if case.get("requestContentEncoding") is not None:
                headers["content-encoding"] = case["requestContentEncoding"]
            response = await client.request(
                case["method"],
                case["path"],
                content=body,
                headers=headers,
            )
    assert response.status_code == case["status"]
    assert response.headers["content-type"] == case["contentType"]
    assert response.headers.get("allow") == case["allow"]
    if case["body"] is not None:
        expected = json.loads(case["body"])
        if case["rawBody"] == "title=T&content=B&status=1":
            # The transport is unchanged; v6's status enum adds 3 to this DTO error.
            assert encoded.hex() == V6_FORM["bodyHex"]
            assert response.status_code == V6_FORM["status"]
            assert response.headers["content-type"] == V6_FORM["contentType"]
            expected = json.loads(bytes.fromhex(V6_FORM["responseHex"]))
        assert response.json() == expected
    if case["method"] == "HEAD":
        assert response.content == b""
    if case.get("reviewSupplement") == "review-final-rootless-form":
        assert store.documents == {}


def test_supplement_uses_same_compiled_fixed_source_as_original_baseline():
    manifest = json.loads((FIXTURES / "v1/manifest.json").read_text(encoding="utf-8"))
    assert SUPPLEMENT["sourceCommit"] == manifest["sourceCommit"]
    assert SUPPLEMENT["compiledMainSha256"] == manifest["compiledMainSha256"]
