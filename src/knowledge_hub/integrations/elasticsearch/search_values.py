"""The v4 Search boundary's JavaScript property, String, spread and URI rules.

Inputs are the original unvalidated JSON message values, not a document DTO.
"""

from typing import cast
from urllib.parse import quote

from knowledge_hub.core.js_values import js_property as property_value
from knowledge_hub.core.js_values import js_string as string_value
from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json

__all__ = ["encoded_id", "method_string", "property_value", "spread_document", "string_value"]


class SearchUriError(ValueError):
    name = "URIError"


def method_string(value: object) -> str:
    """The SDK calls id.toString(), not String(id), on DELETE."""
    if value is None or value is UNDEFINED:
        return string_value(property_value(value, "toString"))
    if isinstance(value, dict) and "toString" in value:
        raise TypeError("params.id.toString is not a function")
    return string_value(value)


def encoded_id(value: str) -> str:
    try:
        # Adjacent escaped UTF16 surrogate pairs represent one Unicode scalar.
        scalar = value.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
        return quote(scalar, safe="!'()*-._~")
    except UnicodeError:
        raise SearchUriError("URI malformed") from None


def spread_document(document: object, indexed_at: str) -> bytes:
    if isinstance(document, dict):
        fields = {key: value for key, value in document.items() if value is not UNDEFINED}
    elif isinstance(document, list):
        fields = {str(i): value for i, value in enumerate(document)}
    elif isinstance(document, str):
        raw = document.encode("utf-16-le", "surrogatepass")
        fields = {
            str(i // 2): raw[i : i + 2].decode("utf-16-le", "surrogatepass")
            for i in range(0, len(raw), 2)
        }
    else:
        fields = {}
    fields["indexedAt"] = indexed_at
    return encode_json(cast(JsonValue, fields))
