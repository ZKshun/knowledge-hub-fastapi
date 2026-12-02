"""Original v6 HTTP replay against FastAPI and isolated real PG/Mongo storage."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import httpx

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.support.storage import Databases
from tests.support.v7_contract_identity import authenticated_headers

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures/contracts/v6/http"
ORIGINAL = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))
CURRENT = ROOT / "tests/fixtures/contracts/v7/http/historical"
CURRENT_ORIGINAL = json.loads((CURRENT / "default/observed.json").read_text(encoding="utf-8"))
_DATES = frozenset({"createdAt", "updatedAt", "publishTime", "reviewedAt"})


def normalize(value: object, bindings: dict[str, str], field: str = "") -> object:
    if isinstance(value, dict):
        return {key: normalize(item, bindings, key) for key, item in value.items()}
    if isinstance(value, list):
        return [normalize(item, bindings) for item in value]
    if isinstance(value, str):
        if field in _DATES:
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", value)
            return "<timestamp-ms-utc>"
        for name, identifier in bindings.items():
            value = value.replace(identifier, "<" + name + ">")
    return value


def test_original_http_artifacts_are_byte_frozen() -> None:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    assert (
        hashlib.sha256((FIXTURES / "observed.json").read_bytes()).hexdigest()
        == manifest["observedSha256"]
    )
    assert (
        hashlib.sha256((FIXTURES / "source-build.json").read_bytes()).hexdigest()
        == manifest["sourceBuildSha256"]
    )
    assert len(ORIGINAL["observations"]) == manifest["count"] == 215
    for name, digest in manifest["recipes"].items():
        assert (
            hashlib.sha256((ROOT / "scripts/legacy_v6" / name).read_bytes()).hexdigest() == digest
        )
    for record in ORIGINAL["observations"]:
        assert (
            hashlib.sha256(bytes.fromhex(record["response"]["bodyHex"])).hexdigest()
            == record["response"]["sha256"]
        )


async def replay(
    client: httpx.AsyncClient,
    record: dict[str, Any],
    bindings: dict[str, str],
    original_bindings: dict[str, str] | None = None,
) -> None:
    case = record["case"]
    expected = record["response"]
    headers = {"content-type": case["content_type"]} if case["content_type"] else {}
    response = await client.request(
        case["method"],
        case["path"].format_map(bindings),
        content=bytes.fromhex(case["body_hex"]),
        headers=headers,
    )
    assert response.status_code == expected["status"], (case["name"], response.text)
    assert response.headers.get("content-type") == expected["headers"].get("content-type"), case[
        "name"
    ]
    if case["bind"] and response.status_code < 300:
        body = response.json()
        for name, key in case["bind"]:
            assert isinstance(body[key], str)
            assert (
                re.fullmatch(r"[0-9]+", body[key])
                if key == "id"
                else re.fullmatch(r"[0-9a-f]{24}", body[key])
            )
            bindings[name] = body[key]
    raw = bytes.fromhex(expected["bodyHex"])
    if case["method"] == "HEAD" or not expected["headers"].get("content-type", "").startswith(
        "application/json"
    ):
        assert response.content == raw, case["name"]
        assert response.headers.get("content-length") == expected["headers"].get(
            "content-length"
        ), case["name"]
    else:
        assert normalize(response.json(), bindings) == normalize(
            json.loads(raw),
            CURRENT_ORIGINAL["bindings"] if original_bindings is None else original_bindings,
        ), case["name"]


async def test_historical_http_matches_current_v7(storage: Databases) -> None:
    settings = Settings(
        _env_file=None,
        rabbitmq_enabled=False,
        elasticsearch_enabled=False,
        neo4j_enabled=False,
        rustfs_enabled=False,
        embedding_api_key="synthetic-v6-http-only",
    )
    app = create_app(
        settings, document_store=PostgresMongoDocumentStore(storage.postgres, storage.collection)
    )
    bindings: dict[str, str] = {}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app, raise_app_exceptions=False),
            base_url="http://testserver",
            headers=authenticated_headers(app),
        ) as client,
    ):
        for record in CURRENT_ORIGINAL["observations"]:
            await replay(client, record, bindings)


async def test_new_route_uri_matching_and_error_order(storage: Databases) -> None:
    record = json.loads((FIXTURES / "uri.json").read_text(encoding="utf-8"))
    manifest = json.loads((FIXTURES / "uri-manifest.json").read_text(encoding="utf-8"))
    assert (
        hashlib.sha256((FIXTURES / "uri.json").read_bytes()).hexdigest()
        == manifest["observedSha256"]
    )
    assert (
        hashlib.sha256((ROOT / "scripts/legacy_v6/http_uri_capture.py").read_bytes()).hexdigest()
        == manifest["recipeSha256"]
    )
    record = json.loads((CURRENT / "uri/observed.json").read_text(encoding="utf-8"))
    settings = Settings(
        _env_file=None,
        rabbitmq_enabled=False,
        elasticsearch_enabled=False,
        neo4j_enabled=False,
        rustfs_enabled=False,
        embedding_api_key="synthetic-v6-http-only",
    )
    app = create_app(
        settings, document_store=PostgresMongoDocumentStore(storage.postgres, storage.collection)
    )
    observed = []
    expected = []
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app, raise_app_exceptions=False),
            base_url="http://testserver",
            headers=authenticated_headers(app),
        ) as client,
    ):
        for case in record["observations"]:
            response = await client.request(
                case["method"],
                case["path"],
                content=bytes.fromhex(case["bodyHex"]),
                headers={"content-type": "application/json"},
            )
            observed.append(
                {
                    "name": case["name"],
                    "status": response.status_code,
                    "contentType": response.headers.get("content-type"),
                    "body": response.json(),
                }
            )
            expected.append(
                {
                    "name": case["name"],
                    "status": case["status"],
                    "contentType": case["headers"].get("content-type"),
                    "body": json.loads(bytes.fromhex(case["responseHex"])),
                }
            )
    assert observed == expected


async def test_no_review_mode_matches_original_http(storage: Databases) -> None:
    record = json.loads((FIXTURES / "no-review.json").read_text(encoding="utf-8"))
    manifest = json.loads((FIXTURES / "no-review-manifest.json").read_text(encoding="utf-8"))
    assert (
        hashlib.sha256((FIXTURES / "no-review.json").read_bytes()).hexdigest()
        == manifest["observedSha256"]
    )
    assert (
        hashlib.sha256(
            (ROOT / "scripts/legacy_v6/http_no_review_capture.py").read_bytes()
        ).hexdigest()
        == manifest["recipeSha256"]
    )
    assert len(record["observations"]) == manifest["count"] == 18
    record = json.loads((CURRENT / "no-review/observed.json").read_text(encoding="utf-8"))
    settings = Settings(
        _env_file=None,
        rabbitmq_enabled=False,
        elasticsearch_enabled=False,
        neo4j_enabled=False,
        rustfs_enabled=False,
        document_require_approval="false",
        embedding_api_key="synthetic-v6-http-only",
    )
    app = create_app(
        settings, document_store=PostgresMongoDocumentStore(storage.postgres, storage.collection)
    )
    bindings: dict[str, str] = {}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app, raise_app_exceptions=False),
            base_url="http://testserver",
            headers=authenticated_headers(app),
        ) as client,
    ):
        for case in record["observations"]:
            await replay(client, case, bindings, record["bindings"])
