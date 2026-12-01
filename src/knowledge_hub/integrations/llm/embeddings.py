"""Fixed v3 LangChain/OpenAI embedding semantics over async HTTP.

Rules derive from @langchain/openai1.5.6, core1.2.5 and openai6.49.0;
see pipeline-mapping and THIRD_PARTY_NOTICES for source/permission provenance.
"""

import asyncio
import logging
import math
import random as random_module
from collections.abc import Awaitable, Callable, Sequence

import httpx

from knowledge_hub.core.config import Settings
from knowledge_hub.core.json_values import JsonValue, encode_json
from knowledge_hub.core.text import javascript_trim
from knowledge_hub.integrations.llm.embedding_errors import (
    EmbeddingError as EmbeddingError,
)
from knowledge_hub.integrations.llm.embedding_errors import (
    error_response,
    retry_delay,
)
from knowledge_hub.integrations.llm.embedding_response import extract_embeddings, parse_response

logger = logging.getLogger(__name__)
_REQUEST_TIMEOUT_SECONDS = 600.0


def _headers(settings: Settings, key: str) -> dict[str, str]:
    headers = {"authorization": f"Bearer {key}"}
    organization = settings.openai_organization
    if organization is None:
        organization = javascript_trim(settings.openai_org_id) or None
    if organization is not None:
        headers["openai-organization"] = organization.strip(" \t\r\n")
    project = javascript_trim(settings.openai_project_id)
    if project:
        headers["openai-project"] = project
    for line in javascript_trim(settings.openai_custom_headers.get_secret_value()).split("\n"):
        name, separator, value = line.partition(":")
        name = javascript_trim(name).lower()
        if separator and name != "user-agent":
            headers[name] = javascript_trim(value)
    headers["content-type"] = "application/json"
    return headers


class EmbeddingService:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        random: Callable[[], float] = random_module.random,
    ) -> None:
        self._key = next(
            (
                secret.get_secret_value()
                for secret in (
                    settings.embedding_api_key,
                    settings.dashscope_api_key,
                    settings.openai_api_key,
                )
                if secret.get_secret_value()
            ),
            "",
        )
        if not self._key:
            raise EmbeddingError("未配置 EMBEDDING_API_KEY / DASHSCOPE_API_KEY / OPENAI_API_KEY")
        self._config = settings
        configured_batch = settings.embedding_batch_size
        self._batch_size = (
            min(configured_batch, 10)
            if math.isfinite(configured_batch) and configured_batch > 0
            else 10
        )
        if configured_batch > 10:
            logger.warning("EMBEDDING_BATCH_SIZE exceeds the original limit of 10")
        self._semaphore = asyncio.Semaphore(2)
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._sleep, self._random = sleep, random

    async def embed(self, text: str) -> list[float]:
        return (await self.embed_batch([text]))[0]

    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        batches: dict[int, list[str]] = {}
        for index, text in enumerate(texts):
            batches.setdefault(math.floor(index / self._batch_size), []).append(text)
        responses = await asyncio.gather(*(self._batch(batch) for batch in batches.values()))
        vectors: list[list[float]] = []
        for expected, (actual, batch, response) in enumerate(
            zip(batches, batches.values(), responses, strict=True)
        ):
            if actual != expected:
                raise EmbeddingError(
                    "Cannot destructure property 'data' of 'batchResponses[i]' as it is undefined.",
                    name="TypeError",
                )
            vectors.extend(extract_embeddings(response, len(batch)))
        return vectors

    async def _batch(self, batch: list[str]) -> object:
        async with self._semaphore:
            for attempt in range(7):
                try:
                    return await self._request(batch)
                except EmbeddingError as error:
                    floor = retry_delay(error)
                    if attempt == 6:
                        raise
                    delay = math.floor((self._random() + 1) * 1000 * 2**attempt + 0.5)
                    await self._sleep(max(delay, floor or 0) / 1000)
        raise AssertionError("unreachable retry state")

    async def _request(self, batch: list[str]) -> object:
        if self._client is None:
            # Node22.23.2's default Undici connector uses10s connect and300s
            # headers/body inactivity. The SDK's independent600s headers deadline
            # is below; it does not remain active while the body is parsed.
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(None, connect=10, read=300),
                transport=self._transport,
                follow_redirects=True,
                max_redirects=20,
            )
        body: dict[str, JsonValue] = {"model": self._config.embedding_model, "input": list(batch)}
        dimension = self._config.embedding_dimension
        if dimension != 0 and not math.isnan(dimension):
            body["dimensions"] = dimension if math.isfinite(dimension) else None
        body["encoding_format"] = "base64"
        base = (
            self._config.embedding_base_url
            or javascript_trim(self._config.openai_base_url)
            or "https://api.openai.com/v1"
        )
        url = base + ("" if base.endswith("/") else "/") + "embeddings"
        request = self._client.build_request(
            "POST", url, headers=_headers(self._config, self._key), content=encode_json(body)
        )
        try:
            async with asyncio.timeout(_REQUEST_TIMEOUT_SECONDS):
                response = await self._client.send(request, stream=True)
        except (TimeoutError, httpx.TimeoutException) as error:
            raise EmbeddingError("Request timed out.", name="TimeoutError") from error
        except httpx.HTTPError as error:
            raise EmbeddingError("Connection error.") from error
        try:
            try:
                await response.aread()
            except httpx.HTTPError as error:
                raise EmbeddingError("terminated", name="TypeError") from error
            if not response.is_success:
                raise error_response(response)
            return parse_response(response)
        finally:
            await response.aclose()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
