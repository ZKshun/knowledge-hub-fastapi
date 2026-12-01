"""Fixed v4 raw Mongo preview, followed by the separate MQ JSON boundary."""

import math
from datetime import UTC, datetime

from bson import Code, Decimal128, ObjectId, Timestamp
from bson.datetime_ms import DatetimeMS

from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED, JsonValue
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.core.text import content_length, utf16_prefix
from knowledge_hub.modules.documents.models import Document
from knowledge_hub.modules.documents.publication_content import publication_content


def _truthy(value: object) -> bool:
    if value is None or value is UNDEFINED or value is False:
        return False
    if isinstance(value, Code):
        return True  # Node BSON Code is an object, including an empty Code.
    if isinstance(value, float) and math.isnan(value):
        return False
    if isinstance(value, str | int | float):
        return bool(value)
    return True


def _array_text(value: list[object]) -> str:
    parts = []
    for item in value:
        if item is None or item is UNDEFINED:
            parts.append("")
        elif isinstance(item, list):
            parts.append(_array_text(item))
        else:
            parts.append(_numeric_string(item))
    return ",".join(parts)


def _numeric_string(value: object) -> str:
    if isinstance(value, Code):
        return "[object Object]"
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, ObjectId | Decimal128):
        return str(value)
    if isinstance(value, Timestamp):
        return str((value.time << 32) | value.inc)
    if isinstance(value, dict | str | bool | int | float):
        return js_string(value)
    # This private intermediate is consumed only by Number. Date#toString,
    # native RegExp and remaining BSON object strings are all nonnumeric.
    return "NaN"


def _length_number(value: object) -> float:
    if isinstance(value, datetime):
        instant = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return instant.timestamp() * 1000
    if isinstance(value, DatetimeMS):
        return float(int(value)) if abs(int(value)) <= 8640000000000000 else math.nan
    if isinstance(value, list):
        return javascript_number(_array_text(value))
    if value is None or value is UNDEFINED:
        return javascript_number(value)
    return javascript_number(_numeric_string(value))


def _preview(content: object) -> object:
    if not _truthy(content):
        return None
    if type(content) is str:
        return utf16_prefix(content, 1000) if content_length(content) > 1000 else content
    length: object = UNDEFINED
    if isinstance(content, list):
        length = len(content)
    elif isinstance(content, dict):
        length = content.get("length", UNDEFINED)
    if _length_number(length) > 1000:
        raise TypeError("content.substring is not a function")
    return content


def _date(value: object, name: str) -> JsonValue:
    if value is None or value is UNDEFINED:
        return None
    if not isinstance(value, datetime | DatetimeMS):
        raise TypeError(f"document.{name}?.toISOString is not a function")
    converted = publication_content(value)
    if converted is None:
        raise ValueError("Invalid time value")
    return converted


def search_snapshot(document: Document, content: object) -> dict[str, object]:
    def field(name: str) -> object:
        return getattr(document, name, UNDEFINED)

    def nullable(name: str) -> object:
        value = field(name)
        return None if value is UNDEFINED else value

    return {
        "id": field("id"),
        "title": field("title"),
        "summary": nullable("summary"),
        "content": _preview(content),
        "categoryId": nullable("category_id"),
        "tags": nullable("tags"),
        "status": field("status"),
        "isPublic": field("is_public"),
        "viewCount": field("view_count"),
        "likeCount": field("like_count"),
        "commentCount": field("comment_count"),
        "authorId": nullable("author_id"),
        "publishTime": _date(field("publish_time"), "publishTime"),
        "createdAt": _date(field("created_at"), "createdAt"),
        "updatedAt": _date(field("updated_at"), "updatedAt"),
    }


def message_json(value: object) -> JsonValue:
    """Apply the proven BSON toJSON rules only after preview construction succeeds."""
    if value is UNDEFINED:
        return None
    if isinstance(value, dict):
        return {key: message_json(item) for key, item in value.items() if item is not UNDEFINED}
    if isinstance(value, list):
        return [message_json(item) for item in value]
    return publication_content(value)
