"""The locked SDK's structured-output parse stages, independent of KG fields."""

# Derived from @langchain/core 1.2.5 output_parsers/{structured,openai_tools/*}.js
# and @langchain/openai 1.5.6 utils/output.js (MIT, LangChain).
# JSON parse stages also follow openai 6.49.0 lib/{parser,ResponsesParser}.mjs.
# Exact sources/licenses are recorded in THIRD_PARTY_NOTICES.md and v5 fixtures.

import re
from collections.abc import Callable
from typing import cast

from knowledge_hub.core.js_values import js_property, js_string
from knowledge_hub.core.json_errors import NodeJSONError, parse_json
from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json
from knowledge_hub.core.text import javascript_trim

PARSING_URL = (
    "\n\nTroubleshooting URL: https://docs.langchain.com/oss/javascript/langchain/errors/"
    "OUTPUT_PARSING_FAILURE/\n"
)


class StructuredChatError(Exception):
    def __init__(self, message: str, *, name: str = "Error") -> None:
        super().__init__(message)
        self.name = name


def parse_text(text: object) -> object:
    try:
        return parse_json(js_string(text))
    except NodeJSONError as error:
        raise StructuredChatError(str(error), name="SyntaxError") from error


def _error_string(error: Exception) -> str:
    name = getattr(error, "name", "TypeError" if isinstance(error, TypeError) else "Error")
    return str(error) if name == "$ZodError" else f"{name}: {error}"


def content_parser(text: object, validate: Callable[[object], object]) -> object:
    try:
        if not isinstance(text, str):
            if text is UNDEFINED or text is None:
                js_property(text, "trim")
            raise TypeError("text.trim is not a function")
        trimmed = javascript_trim(text)
        fenced = re.match(r"^```(?:json)?\s*([\s\S]*?)```", trimmed)
        if not fenced or not fenced[1]:
            fenced = re.search(r"```json\s*([\s\S]*?)```", trimmed)
        selected = fenced[1] if fenced and fenced[1] else trimmed
        escaped = re.sub(
            r'"([^"\\]*(\\.[^"\\]*)*)"',
            lambda match: '"' + match[1].replace("\n", "\\n") + '"',
            selected,
        ).replace("\n", "")
        return validate(parse_text(escaped))
    except Exception as error:
        raise StructuredChatError(
            f'Failed to parse. Text: "{js_string(text)}". Error: {_error_string(error)}'
            + PARSING_URL
        ) from error


def function_parser(message: object, name: str, validate: Callable[[object], object]) -> object:
    raw = js_property(message, "tool_calls")
    if not isinstance(raw, list):
        return UNDEFINED
    valid: list[tuple[object, object]] = []
    failures: list[tuple[object, object, Exception]] = []
    for call in raw:
        function = js_property(call, "function")
        if function is UNDEFINED:
            continue
        function_name = js_property(function, "name")
        arguments = js_property(function, "arguments")
        try:
            valid.append((function_name, parse_text(arguments)))
        except StructuredChatError as error:
            failures.append((function_name, arguments, error))
    if not valid and failures:
        function_name, arguments, parse_failure = failures[0]
        raise StructuredChatError(
            f'Function "{js_string(function_name)}" arguments:\n\n{js_string(arguments)}'
            f"\n\nare not valid JSON.\nError: {parse_failure}" + PARSING_URL
        ) from parse_failure
    for function_name, value in valid:
        if function_name == name:
            return _validate_function(value, validate)
    return UNDEFINED


def _validate_function(value: object, validate: Callable[[object], object]) -> object:
    try:
        return validate(value)
    except Exception as error:
        pretty = _pretty_json(cast(JsonValue, value))
        issues = encode_json(cast(JsonValue, getattr(error, "issues", None))).decode()
        raise StructuredChatError(
            f'Failed to parse. Text: "{pretty}". Error: {issues}' + PARSING_URL
        ) from error


def _pretty_json(value: JsonValue) -> str:
    # Format the existing JS encoder's tokens without re-encoding numbers or keys.
    compact = encode_json(value).decode()
    tokens = re.findall(r'"(?:\\.|[^"\\])*"|[{}\[\],:]|[^{}\[\],:\s]+', compact)
    parts: list[str] = []
    depth = 0
    for index, token in enumerate(tokens):
        if token in ("{", "["):
            parts.append(token)
            if tokens[index + 1] not in ("}", "]"):
                depth += 1
                parts.append("\n" + "  " * depth)
        elif token in ("}", "]"):
            if tokens[index - 1] not in ("{", "["):
                depth -= 1
                parts.append("\n" + "  " * depth)
            parts.append(token)
        elif token == ",":
            parts.append(",\n" + "  " * depth)
        elif token == ":":
            parts.append(": ")
        else:
            parts.append(token)
    return "".join(parts)


def titled_schema(schema: dict[str, JsonValue], title: str) -> dict[str, JsonValue]:
    """Zod4's name override visits schema nodes, not property-name containers."""
    result = dict(schema)
    properties = result.get("properties")
    if isinstance(properties, dict):
        result["properties"] = {
            key: titled_schema(value, title) if isinstance(value, dict) else value
            for key, value in properties.items()
        }
    items = result.get("items")
    if isinstance(items, dict):
        result["items"] = titled_schema(items, title)
    result["title"] = title
    return result
