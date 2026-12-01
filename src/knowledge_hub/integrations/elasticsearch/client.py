"""Client defaults of the original @elastic/elasticsearch 8.19.2 application."""

import asyncio
import json
import math
import random
from dataclasses import replace
from decimal import Decimal
from typing import Any

from elastic_transport import (
    AsyncTransport,
    ConnectionError,
    ConnectionTimeout,
    JsonSerializer,
    NdjsonSerializer,
    TransportApiResponse,
)
from elastic_transport.client_utils import DEFAULT, url_to_node_config
from elasticsearch import AsyncElasticsearch

from knowledge_hub.integrations.elasticsearch.http_node import OriginalHttpNode


def _encode(value: Any) -> str:
    if isinstance(value, float):
        if not math.isfinite(value):
            return "null"
        if value == 0:
            return "0"
        text = repr(value)
        if 1e-6 <= abs(value) < 1e21:
            return format(Decimal(text), "f").removesuffix(".0")
        mantissa, exponent = text.split("e")
        return (
            f"{mantissa.removesuffix('.0')}e{int(exponent):+d}"
            if int(exponent) > 0
            else (f"{mantissa.removesuffix('.0')}e{int(exponent)}")
        )
    if isinstance(value, dict):
        return (
            "{" + ",".join(f"{_encode(key)}:{_encode(item)}" for key, item in value.items()) + "}"
        )
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_encode(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class OriginalJsonSerializer(JsonSerializer):
    def json_dumps(self, data: Any) -> bytes:
        return _encode(data).encode("utf-8", "backslashreplace")


class OriginalNdjsonSerializer(OriginalJsonSerializer, NdjsonSerializer):
    mimetype = "application/x-ndjson"


class OriginalTransport(AsyncTransport):
    async def perform_request(  # type: ignore[override]
        self, method: str, target: str, **kwargs: Any
    ) -> TransportApiResponse:
        # Python's generated bulk API uses PUT; the fixed Node API uses POST.
        if method == "PUT" and target.partition("?")[0] == "/_bulk":
            method = "POST"
        maximum = kwargs.pop("max_retries", DEFAULT)
        maximum = self.max_retries if maximum is DEFAULT else maximum
        retry_status = kwargs.get("retry_on_status", DEFAULT)
        retry_status = self.retry_on_status if retry_status is DEFAULT else retry_status
        for attempt in range(maximum + 1):
            try:
                response = await super().perform_request(method, target, max_retries=0, **kwargs)
            except ConnectionTimeout:
                raise
            except ConnectionError:
                if attempt == maximum:
                    raise
                # Source: @elastic/transport 8.10.2 Transport.ts, Apache-2.0,
                # connection-error equal-jitter retryBackoff(0, 4, attempts).
                if attempt + 1 >= len(self.node_pool.all()):
                    ceiling = min(4, 2 ** (attempt + 1)) / 2
                    await asyncio.sleep(ceiling + random.random() * ceiling)
            else:
                if response.meta.status not in retry_status or attempt == maximum:
                    return response
        raise AssertionError("Unreachable Elasticsearch retry state")


def create_client(
    node: str, *, node_class: type[OriginalHttpNode] = OriginalHttpNode
) -> AsyncElasticsearch:
    node_config = replace(url_to_node_config(node), request_timeout=600)
    return AsyncElasticsearch(
        [node_config],
        transport_class=OriginalTransport,
        node_class=node_class,
        request_timeout=600,
        connections_per_node=256,
        max_retries=3,
        retry_on_status=(502, 503, 504),
        retry_on_timeout=False,
        sniff_on_start=False,
        sniff_before_requests=False,
        sniff_on_node_failure=False,
        http_compress=False,
        serializers={
            "application/json": OriginalJsonSerializer(),
            "application/x-ndjson": OriginalNdjsonSerializer(),
        },
    )
