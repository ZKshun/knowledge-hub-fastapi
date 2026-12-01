import base64
import json
import struct
from pathlib import Path

import httpx
import pytest

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.llm.embeddings import EmbeddingService

EVIDENCE = json.loads(
    Path("tests/fixtures/contracts/v3/embedding/original.json").read_text(encoding="utf-8")
)


def fixture_data(body: dict, mode: str | None) -> list[dict]:
    data = []
    for index, _ in enumerate(body["input"]):
        values = [index + 0.25, -0.5, 1.125, 0]
        packed = struct.pack("<4f", *values)
        embedding = base64.b64encode(packed).decode()
        if mode == "numeric":
            embedding = values
        elif mode == "bad-base64":
            embedding = "!!!"
        elif mode == "base64-tail":
            embedding = base64.b64encode(packed + b"\x01").decode()
        data.append(
            {
                "object": "embedding",
                "index": 99 - index if mode == "reverse-index" else index,
                "embedding": embedding,
            }
        )
    return data[:1] if mode == "short" else data


@pytest.mark.parametrize("case", EVIDENCE["observations"], ids=lambda case: case["recipe"]["name"])
async def test_original_embedding_wire_results_and_retry_counts(case: dict) -> None:
    recipe = case["recipe"]
    calls = []
    delays = []

    async def sleep(delay: float) -> None:
        delays.append(delay)

    async def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(
            {
                "path": request.url.path,
                "method": request.method,
                "body": body,
                "authorization": request.headers["authorization"],
            }
        )
        if recipe.get("status") and len(calls) <= recipe.get("failCount", float("inf")):
            return httpx.Response(
                recipe["status"],
                headers={"Retry-After": recipe["retryAfter"]} if "retryAfter" in recipe else {},
                json={
                    "error": {
                        "message": "synthetic provider failure",
                        "type": "fixture_error",
                        "code": recipe.get("errorCode", "synthetic_error"),
                    }
                },
            )
        data = fixture_data(body, recipe.get("mode"))
        return httpx.Response(200, json={"object": "list", "model": "synthetic-v3", "data": data})

    settings = Settings(
        **{
            "EMBEDDING_API_KEY": "synthetic-local-key",
            "EMBEDDING_BASE_URL": "http://127.0.0.1:58103/v1",
            "EMBEDDING_MODEL": "synthetic-v3",
            "EMBEDDING_DIMENSION": "4",
            **recipe["config"],
        }
    )
    result = None
    service = None
    try:
        service = EmbeddingService(
            settings, transport=httpx.MockTransport(respond), sleep=sleep, random=lambda: 0.5
        )
        result = {"kind": "success", "vectors": await service.embed_batch(recipe["texts"])}
    except Exception as error:
        result = {
            "kind": "error",
            "name": getattr(error, "name", type(error).__name__),
            "message": str(error),
        }
    finally:
        if service:
            await service.close()
    assert result == case["result"]
    assert calls == case["wire"]
    assert len(delays) == len(case["requestedRetryDelaysMs"])
    for attempt, (actual, original) in enumerate(
        zip(delays, case["requestedRetryDelaysMs"], strict=True)
    ):
        assert actual == 1.5 * 2**attempt
        assert 1000 * 2**attempt <= original <= 2000 * 2**attempt
