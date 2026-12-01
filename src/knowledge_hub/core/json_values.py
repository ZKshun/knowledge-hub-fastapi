"""The original JSON.stringify/Buffer and JSON.parse message boundaries."""

import json
import math
from decimal import Decimal
from typing import cast

type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]

UNDEFINED = object()


def encode_json(value: JsonValue) -> bytes:
    return _encode(value, set()).encode("utf-8", errors="backslashreplace")


def number_text(value: int | float) -> str:
    number = float(value)
    if math.isnan(number):
        return "NaN"
    if math.isinf(number):
        return "Infinity" if number > 0 else "-Infinity"
    if number == 0:
        return "0"
    text = repr(number).lower()
    if 1e-6 <= abs(number) < 1e21:
        return format(Decimal(text), "f").removesuffix(".0")
    mantissa, exponent = text.split("e") if "e" in text else (text, "0")
    sign = "+" if int(exponent) >= 0 else "-"
    return f"{mantissa.removesuffix('.0')}e{sign}{abs(int(exponent))}"


def _string(value: str) -> str:
    # Pair adjacent UTF-16 surrogates, retain lone ones for JSON's \uXXXX escape.
    text = value.encode("utf-16-le", errors="surrogatepass").decode(
        "utf-16-le", errors="surrogatepass"
    )
    return json.dumps(text, ensure_ascii=False, separators=(",", ":"))


def _keys(value: dict[str, JsonValue]) -> list[str]:
    indices = [
        key
        for key in value
        if key.isascii()
        and key.isdigit()
        and len(key) <= 10
        and str(int(key)) == key
        and int(key) < 4294967295
    ]
    return sorted(indices, key=int) + [key for key in value if key not in indices]


def _encode(value: JsonValue, ancestors: set[int]) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return _string(value)
    if isinstance(value, int | float):
        return number_text(value) if math.isfinite(value) else "null"
    return _collection(value, ancestors)


def _collection(value: list[JsonValue] | dict[str, JsonValue], ancestors: set[int]) -> str:
    if id(value) in ancestors:
        raise ValueError("Converting circular structure to JSON")
    ancestors.add(id(value))
    try:
        if isinstance(value, list):
            return "[" + ",".join(_encode(item, ancestors) for item in value) + "]"
        return (
            "{"
            + ",".join(_string(key) + ":" + _encode(value[key], ancestors) for key in _keys(value))
            + "}"
        )
    finally:
        ancestors.remove(id(value))


def _invalid_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def decode_json(data: bytes) -> JsonValue:
    return cast(
        JsonValue,
        json.loads(
            data.decode("utf-8", errors="replace"),
            parse_int=float,
            parse_float=float,
            parse_constant=_invalid_constant,
        ),
    )
