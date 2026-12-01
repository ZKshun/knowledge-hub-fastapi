"""Original BSON7.3.1 lean values at the publish JSON.stringify boundary.

Only the publish response uses this adapter. Pipeline readers keep raw BSON types.
See the source observations and third-party BSON Apache-2.0 notice.
"""

import base64
import math
from datetime import UTC, datetime, timedelta

from bson import Code, DBRef, Decimal128, Int64, MaxKey, MinKey, ObjectId, Regex, Timestamp
from bson.datetime_ms import DatetimeMS

from knowledge_hub.core.json_values import JsonValue


def publication_content(value: object) -> JsonValue:
    if isinstance(value, dict):
        return {str(key): publication_content(item) for key, item in value.items()}
    if isinstance(value, list):
        return [publication_content(item) for item in value]
    if isinstance(value, Code):
        result: dict[str, JsonValue] = {"code": str(value)}
        if value.scope is not None:
            result["scope"] = publication_content(value.scope)
        return result
    if isinstance(value, Int64):
        return _long(value)
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    return _bson_scalar(value)


def _long(value: Int64) -> JsonValue:
    # The fixed driver's promotion boundary is inclusive 2**53, not MAX_SAFE_INTEGER.
    if -(2**53) <= value <= 2**53:
        return int(value)
    low = value & 0xFFFFFFFF
    return {"high": value >> 32, "low": low if low < 2**31 else low - 2**32, "unsigned": False}


def _bson_scalar(value: object) -> JsonValue:
    if isinstance(value, DatetimeMS):
        return _datetime_ms(int(value))
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, Decimal128):
        return {"$numberDecimal": str(value)}
    if isinstance(value, bytes):
        return base64.b64encode(value).decode("ascii")
    if isinstance(value, Timestamp):
        return {"$timestamp": str((value.time << 32) | value.inc)}
    if isinstance(value, Regex | MinKey | MaxKey):
        return {}
    if isinstance(value, DBRef):
        return publication_content(value.as_doc())
    raise TypeError(f"Unsupported BSON publication value: {type(value).__name__}")


def _datetime_ms(milliseconds: int) -> str | None:
    # BSON7.3.1 creates a JS Date; TimeClip outside this inclusive range yields
    # invalid Date, whose JSON output is null. Valid dates can exceed Python years.
    if abs(milliseconds) > 8640000000000000:
        return None
    days, remainder = divmod(milliseconds, 86400000)
    # Gregorian dates repeat every 400 years. Anchor at 2000-01-01 (epoch day
    # 10957), keeping datetime arithmetic safely within years 2000..2399.
    cycles, cycle_days = divmod(days - 10957, 146097)
    within = datetime(2000, 1, 1, tzinfo=UTC) + timedelta(days=cycle_days, milliseconds=remainder)
    year = within.year + 400 * cycles
    prefix = f"{year:04d}" if 0 <= year <= 9999 else f"{year:+07d}"
    return prefix + within.isoformat(timespec="milliseconds")[4:].replace("+00:00", "Z")
