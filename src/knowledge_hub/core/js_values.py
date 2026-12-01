"""Unvalidated JSON message property/String semantics shared by v4 MQ and Search."""

from knowledge_hub.core.json_values import UNDEFINED, number_text


def js_property(value: object, key: str) -> object:
    if value is None or value is UNDEFINED:
        kind = "null" if value is None else "undefined"
        raise TypeError(f"Cannot read properties of {kind} (reading '{key}')")
    return value.get(key, UNDEFINED) if isinstance(value, dict) else UNDEFINED


def js_string(value: object) -> str:
    if value is UNDEFINED:
        return "undefined"
    if value is None:
        return "null"
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return number_text(value)
    if isinstance(value, list):
        return ",".join(
            "" if item is None or item is UNDEFINED else js_string(item) for item in value
        )
    if isinstance(value, dict) and "toString" not in value:
        return "[object Object]"
    raise TypeError("Cannot convert object to primitive value")
