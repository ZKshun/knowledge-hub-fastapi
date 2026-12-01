"""Fixed SDK supplements: response stages, Buffer acceptance and environment defaults."""

import base64
import json
from pathlib import Path

import httpx
import pytest

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.llm.embeddings import EmbeddingService

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v3/embedding"
RECORD = json.loads((ARCHIVE / "supplement.json").read_text(encoding="utf-8"))
CASES = [
    item
    for item in RECORD["observations"]
    if item["recipe"]["name"] not in {"delayed-body", "delayed-headers", "body-eof"}
]
ENV_NAMES = [
    "OPENAI_API_KEY",
    "OPENAI_ORGANIZATION",
    "OPENAI_ORG_ID",
    "OPENAI_PROJECT_ID",
    "OPENAI_BASE_URL",
    "OPENAI_CUSTOM_HEADERS",
    "OPENAI_ADMIN_KEY",
]


def settings_for(recipe: dict, monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    for name, value in recipe.get("env", {}).items():
        monkeypatch.setenv(name, value)
    return Settings(
        _env_file=None,
        **{
            "EMBEDDING_API_KEY": "synthetic",
            "EMBEDDING_BASE_URL": "http://127.0.0.1:58103/v1",
            "EMBEDDING_DIMENSION": 4,
            **recipe.get("config", {}),
        },
    )


@pytest.mark.parametrize("case", CASES, ids=lambda item: item["recipe"]["name"])
async def test_fixed_sdk_supplement(case: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    recipe = case["recipe"]
    calls, delays, urls = [], [], []

    async def respond(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url) if request.url.host == "api.openai.com" else request.url.path)
        calls.append(
            {
                "method": request.method,
                "path": request.url.path,
                "body": json.loads(request.content),
                "headers": {
                    key: value
                    for key, value in request.headers.items()
                    if key
                    in {"authorization", "openai-organization", "openai-project", "x-synthetic"}
                },
            }
        )
        return httpx.Response(
            recipe["status"],
            content=recipe["raw"].encode(),
            headers={
                "Content-Type": recipe["type"],
                "Content-Length": str(len(recipe["raw"].encode())),
                **recipe.get("headers", {}),
            },
        )

    async def sleep(delay: float) -> None:
        delays.append(delay)

    service = EmbeddingService(
        settings_for(recipe, monkeypatch),
        transport=httpx.MockTransport(respond),
        sleep=sleep,
        random=lambda: 0.5,
    )
    try:
        result = {"kind": "success", "vectors": await service.embed_batch(["x"])}
    except Exception as error:
        result = {
            "kind": "error",
            "name": getattr(error, "name", type(error).__name__),
            "message": str(error),
        }
    finally:
        await service.close()
    assert result == case["result"]
    assert calls == case["wire"]
    assert urls == case["requestedURLs"]
    assert len(delays) == len(case["requestedRetryDelaysMs"])


async def test_original_request_bytes_include_integer_dimension_and_utf16() -> None:
    record = json.loads((ARCHIVE / "request-bytes.json").read_text(encoding="utf-8"))
    calls = []

    async def respond(request: httpx.Request) -> httpx.Response:
        calls.append(base64.b64encode(request.content).decode())
        return httpx.Response(
            200, json={"data": [{"embedding": "AACAPw=="} for _ in record["texts"]]}
        )

    service = EmbeddingService(
        Settings(
            _env_file=None,
            embedding_api_key="synthetic",
            embedding_base_url="http://127.0.0.1:58103/v1",
            embedding_model="synthetic",
            embedding_dimension=4,
        ),
        transport=httpx.MockTransport(respond),
    )
    try:
        assert await service.embed_batch(record["texts"]) == record["vectors"]
        assert calls == record["requests"]
    finally:
        await service.close()


def test_original_embedding_provenance_and_corruption_guard(tmp_path: Path) -> None:
    from scripts.legacy_v3.embedding_manifest import verify

    assert verify() == 8
    (tmp_path / "original.json").write_bytes((ARCHIVE / "original.json").read_bytes() + b" ")
    with pytest.raises(ValueError, match="Original26.*SHA256"):
        verify(tmp_path)


async def test_sdk_custom_headers_trim_name_before_library_user_agent_precedence() -> None:
    calls = []

    async def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers)
        return httpx.Response(200, json={"data": [{"embedding": "AACAPw=="}]})

    service = EmbeddingService(
        Settings(
            _env_file=None,
            embedding_api_key="synthetic",
            openai_custom_headers=" User-Agent : synthetic-forbidden\n X-Trace : yes",
        ),
        transport=httpx.MockTransport(respond),
    )
    try:
        await service.embed_batch(["x"])
        assert calls[0]["x-trace"] == "yes"
        assert calls[0]["user-agent"] != "synthetic-forbidden"
    finally:
        await service.close()
