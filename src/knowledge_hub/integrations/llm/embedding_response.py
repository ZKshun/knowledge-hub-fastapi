"""Response parsing and Buffer/Float32 rules of fixed openai6.49.0 on Node."""

import base64
import math
import re
import struct
from typing import cast

import httpx

from knowledge_hub.core.json_errors import NodeJSONError, parse_json
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.integrations.llm.embedding_errors import EmbeddingError, truthy


def _property(value: object, name: str) -> object:
    if value is None or value is UNDEFINED:
        kind = "null" if value is None else "undefined"
        raise EmbeddingError(
            f"Cannot read properties of {kind} (reading '{name}')", name="TypeError"
        )
    return value.get(name, UNDEFINED) if isinstance(value, dict) else UNDEFINED


def _array_string(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ",".join(_array_string(item) for item in value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict):
        return "[object Object]"
    return str(value)


def _byte(value: object) -> int:
    number = javascript_number(_array_string(value) if isinstance(value, list) else value)
    return math.trunc(number) % 256 if math.isfinite(number) else 0


def _buffer(value: object) -> bytes:
    if isinstance(value, str):
        clean = re.sub(r"[^A-Za-z0-9+/_-]", "", value.split("=", 1)[0])
        if len(clean) % 4 == 1:
            clean = clean[:-1]
        return base64.b64decode(clean + "=" * (-len(clean) % 4), altchars=b"-_")
    if isinstance(value, list):
        return bytes(_byte(item) for item in value)
    if isinstance(value, dict):
        if value.get("type") == "Buffer" and isinstance(value.get("data"), list):
            return _buffer(value["data"])
        if "length" in value:
            length = value["length"]
            if not isinstance(length, int | float) or math.isnan(length):
                return b""
            return bytes(
                _byte(value.get(str(index))) for index in range(max(0, math.trunc(length)))
            )
    received = (
        "undefined" if value is UNDEFINED else "null" if value is None else "an instance of Object"
    )
    raise EmbeddingError(
        "The first argument must be of type string or an instance of Buffer, ArrayBuffer, "
        "or Array or an Array-like Object. Received " + received,
        name="TypeError",
    )


def decode_vector(value: object) -> list[float]:
    raw = _buffer(value)
    size = len(raw) // 4
    return list(struct.unpack(f"<{size}f", raw[: size * 4]))


def parse_response(response: httpx.Response) -> object:
    if response.status_code == 204:
        return None
    media = response.headers.get("content-type", "").split(";", 1)[0].strip()
    text = response.content.decode("utf-8-sig", errors="replace")
    if "application/json" not in media and not media.endswith("+json"):
        return text
    if response.headers.get("content-length") == "0":
        return UNDEFINED
    try:
        payload = parse_json(text)
    except NodeJSONError as error:
        raise EmbeddingError(str(error), name="SyntaxError") from error
    # The SDK's conversion runs within the retry promise. LangChain's indexing
    # below happens only after Promise.all, outside that retry promise.
    if payload is not None and payload is not UNDEFINED:
        data = _property(payload, "data")
        if data is not UNDEFINED and truthy(data):
            if not isinstance(data, list):
                raise EmbeddingError("response.data.forEach is not a function", name="TypeError")
            for item in data:
                vector = decode_vector(_property(item, "embedding"))
                if isinstance(item, dict):
                    item["embedding"] = vector
    return payload


def extract_embeddings(response: object, count: int) -> list[list[float]]:
    if response is None or response is UNDEFINED:
        kind = "null" if response is None else "undefined"
        raise EmbeddingError(
            f"Cannot destructure property 'data' of 'batchResponses[i]' as it is {kind}.",
            name="TypeError",
        )
    data = _property(response, "data")
    output = []
    for index in range(count):
        if data is None or data is UNDEFINED:
            kind = "null" if data is None else "undefined"
            raise EmbeddingError(
                f"Cannot read properties of {kind} (reading '{index}')", name="TypeError"
            )
        item = data[index] if isinstance(data, list) and index < len(data) else UNDEFINED
        output.append(cast(list[float], _property(item, "embedding")))
    return output
