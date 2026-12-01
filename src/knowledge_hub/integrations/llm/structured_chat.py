"""Fixed ChatOpenAI request routing and structured parsing; no KG business rules."""

# Port of the invoked @langchain/openai 1.5.6 chat_models/converters/utils paths
# (MIT, LangChain) and openai 6.49.0 client/ResponsesParser (Apache-2.0, OpenAI).
# See THIRD_PARTY_NOTICES.md and tests/fixtures/contracts/v5/extraction/dependencies.json.

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast
from urllib.parse import parse_qsl, quote, urlencode

import httpx

from knowledge_hub.core.js_values import js_property, js_string
from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json
from knowledge_hub.core.text import javascript_trim
from knowledge_hub.integrations.llm.embedding_errors import error_response, retry_delay, truthy
from knowledge_hub.integrations.llm.embedding_response import parse_response
from knowledge_hub.integrations.llm.structured_chat_schema import (
    StructuredChatError,
    content_parser,
    function_parser,
    parse_text,
    titled_schema,
)


def _truthy(value: object) -> bool:
    return value is not UNDEFINED and truthy(value)


@dataclass(frozen=True, slots=True, kw_only=True)
class StructuredChatConfig:
    api_key: str
    base_url: str
    model: str
    timeout_ms: float
    organization: str | None = None
    org_id: str = ""
    project_id: str = ""
    custom_headers: str = ""


class StructuredChat:
    def __init__(
        self,
        config: StructuredChatConfig,
        *,
        name: str,
        schema: dict[str, JsonValue],
        validate: Callable[[object], object],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.config = config
        self._name, self._schema, self._validate = name, schema, validate
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._function = config.model.startswith(("gpt-3", "gpt-4-")) or config.model == "gpt-4"
        self._responses = any(
            marker in config.model
            for marker in ("gpt-5.2-pro", "gpt-5.4-pro", "gpt-5.5-pro", "codex")
        )

    async def invoke(self, system: str, user: str) -> object:
        body = self._body(system, user)
        data = await self._request(body)
        return self._parse_responses(data) if self._responses else self._parse_completions(data)

    def _body(self, system: str, user: str) -> dict[str, JsonValue]:
        model = self.config.model
        reasoning = bool(re.match(r"^o\d", model)) or (
            model.startswith("gpt-5") and not model.startswith("gpt-5-chat")
        )
        role = "developer" if reasoning else "system"
        messages: list[JsonValue] = [
            {"role": role, "content": system},
            {"role": "user", "content": user},
        ]
        base: dict[str, JsonValue] = {"model": model, "temperature": 0.1, "stream": False}
        description = self._schema.get("description", "")
        if self._responses:
            base = {
                "input": [
                    {"type": "message", **cast(dict[str, JsonValue], item)} for item in messages
                ],
                **base,
            }
        if self._function:
            function: dict[str, JsonValue] = {
                "name": self._name,
                "description": description,
                "parameters": self._schema,
            }
            if self._responses:
                base["tools"] = [
                    {
                        "type": "function",
                        "name": self._name,
                        "parameters": self._schema,
                        "description": description,
                        "strict": None,
                    }
                ]
                base["tool_choice"] = {"type": "function", "name": self._name}
                base["text"] = {}
            else:
                base["tools"] = [{"type": "function", "function": function}]
                base["tool_choice"] = {"type": "function", "function": {"name": self._name}}
        elif self._responses:
            base["text"] = {
                "format": {
                    "type": "json_schema",
                    "schema": titled_schema(self._schema, self._name),
                    "description": description,
                    "name": self._name,
                    "strict": True,
                }
            }
        else:
            base["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "description": description,
                    "name": self._name,
                    "strict": True,
                    "schema": titled_schema(self._schema, self._name),
                },
            }
        if not self._responses:
            base["messages"] = messages
        return base

    def _headers(self) -> dict[str, str]:
        config = self.config
        headers = {"authorization": f"Bearer {config.api_key}"}
        organization = config.organization
        if organization is None:
            organization = javascript_trim(config.org_id) or None
        if organization is not None:
            headers["openai-organization"] = organization.strip(" \t\r\n")
        project = javascript_trim(config.project_id)
        if project:
            headers["openai-project"] = project
        for line in javascript_trim(config.custom_headers).split("\n"):
            name, separator, value = line.partition(":")
            name = javascript_trim(name).lower()
            if separator and name != "user-agent":
                headers[name] = javascript_trim(value)
        headers["content-type"] = "application/json"
        if not self._responses and not self._function:
            headers["x-stainless-helper-method"] = "chat.completions.parse"
        return headers

    async def _request(self, body: dict[str, JsonValue]) -> object:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(None, connect=10, read=300),
                transport=self._transport,
                follow_redirects=True,
                max_redirects=20,
            )
        base = self.config.base_url
        path = "responses" if self._responses else "chat/completions"
        url = httpx.URL(base + ("" if base.endswith("/") else "/") + path)
        if url.query:
            # OpenAI buildURL round-trips searchParams through qs.stringify.
            query = urlencode(
                dict(parse_qsl(url.query.decode(), keep_blank_values=True)), quote_via=quote
            )
            url = url.copy_with(query=query.encode())
        request = self._client.build_request(
            "POST", url, headers=self._headers(), content=encode_json(body)
        )
        try:
            async with asyncio.timeout(self.config.timeout_ms / 1000):
                response = await self._client.send(request, stream=True)
        except (TimeoutError, httpx.TimeoutException) as error:
            raise StructuredChatError("Request timed out.", name="TimeoutError") from error
        except httpx.HTTPError as error:
            raise StructuredChatError("Connection error.") from error
        try:
            try:
                await response.aread()
            except httpx.HTTPError as error:
                raise StructuredChatError("terminated", name="TypeError") from error
            if not response.is_success:
                failure = error_response(response)
                retry_delay(
                    failure
                )  # The same fixed AsyncCaller classifier runs with maxRetries=0.
                raise failure
            return parse_response(response)
        finally:
            await response.aclose()

    def _parse_completions(self, data: object) -> object:
        choices = js_property(data, "choices")
        if not isinstance(choices, list):
            raise TypeError("Cannot read properties of undefined (reading 'map')")
        if not self._function:
            for choice in choices:
                self._parse_choice(choice)
        message = js_property(choices[0] if choices else UNDEFINED, "message")
        if self._function:
            return function_parser(message, self._name, self._validate)
        content = js_property(message, "content")
        return content_parser(content if _truthy(content) else "", self._validate)

    def _parse_choice(self, choice: object) -> None:
        finish = js_property(choice, "finish_reason")
        if finish == "length":
            raise StructuredChatError(
                "Could not parse response content as the length limit was reached"
            )
        if finish == "content_filter":
            raise StructuredChatError(
                "Could not parse response content as the request was rejected by the content filter"
            )
        message = js_property(choice, "message")
        _assert_tool_calls(js_property(message, "tool_calls"))
        content = js_property(message, "content")
        if _truthy(content) and not _truthy(js_property(message, "refusal")):
            self._validate(parse_text(content))

    def _parse_responses(self, data: object) -> object:
        output = js_property(data, "output")
        if not isinstance(output, list):
            raise TypeError("Cannot read properties of undefined (reading 'map')")
        parsed = UNDEFINED if self._function else _response_parsed(output)
        error = js_property(data, "error")
        if _truthy(error):
            raise StructuredChatError(
                js_string(js_property(error, "message")), name=js_string(js_property(error, "code"))
            )
        _convert_response_content(output)
        if self._function:
            return self._parse_response_tools(output)
        if parsed is not UNDEFINED:
            return parsed
        return content_parser(UNDEFINED, self._validate)

    def _parse_response_tools(self, output: list[object]) -> object:
        valid: list[object] = []
        for item in output:
            if js_property(item, "type") != "function_call":
                continue
            arguments = js_property(item, "arguments")
            try:
                parse_text(arguments)
            except StructuredChatError:
                continue  # Responses converter records invalid_tool_calls, not raw tool_calls.
            valid.append({"function": {"name": js_property(item, "name"), "arguments": arguments}})
        return function_parser({"tool_calls": valid}, self._name, self._validate)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()


def _response_parsed(output: list[object]) -> object:
    parsed: object = UNDEFINED
    for item in output:
        if js_property(item, "type") != "message":
            continue
        content = js_property(item, "content")
        if isinstance(content, list):
            for part in content:
                if js_property(part, "type") == "output_text":
                    value = parse_text(js_property(part, "text"))
                    if value is not None:
                        parsed = value
    return parsed


def _assert_tool_calls(tool_calls: object) -> None:
    # OpenAI parseChatCompletion validates tool kinds before parsing content.
    if not _truthy(tool_calls):
        return
    if not isinstance(tool_calls, list | str):
        raise TypeError("(toolCalls || []) is not iterable")
    for call in tool_calls:
        kind = js_property(call, "type")
        if kind != "function":
            raise StructuredChatError(
                f"Currently only `function` tool calls are supported; Received `{js_string(kind)}`"
            )


def _convert_response_content(output: list[object]) -> None:
    # The converter still reads annotations after the SDK has produced parsed JSON.
    # Annotation metadata is not returned by this binding, but its failures are.
    for item in output:
        if js_property(item, "type") != "message":
            continue
        content = js_property(item, "content")
        if not isinstance(content, list):
            js_property(content, "flatMap")
            raise TypeError("item.content.flatMap is not a function")
        for part in content:
            if js_property(part, "type") != "output_text":
                continue
            annotations = js_property(part, "annotations")
            if not isinstance(annotations, list):
                js_property(annotations, "map")
                raise TypeError("part.annotations.map is not a function")
            for annotation in annotations:
                js_property(annotation, "type")
