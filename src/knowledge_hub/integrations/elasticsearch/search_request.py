"""Narrow v4 Search request shapes and the pinned Node ResponseError message.

ResponseError.message ported from @elastic/transport 8.10.2 lib/errors.js,
Apache-2.0, Elasticsearch B.V.; see THIRD_PARTY_NOTICES.md. Modified 2026-12-01.
The v3 transport still owns retries, deadlines, product checks and resource cleanup.
"""

from typing import cast

from elasticsearch import ApiError, AsyncElasticsearch, UnsupportedProductError
from yarl import URL

from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json
from knowledge_hub.integrations.elasticsearch.http_node import OriginalHttpNode
from knowledge_hub.integrations.elasticsearch.search_values import property_value, string_value


class SearchHttpNode(OriginalHttpNode):
    _allow_redirects = False

    def _request_url(self, target: str) -> URL:
        # Preserve Node encodeURIComponent bytes (YARL otherwise decodes %2C).
        return URL(self.base_url + target, encoded=True)


class SearchResponseError(RuntimeError):
    name = "ResponseError"

    def __init__(self, message: object) -> None:
        self.message = message
        super().__init__(message)

    def __str__(self) -> str:
        return string_value(self.message)


class SearchProductError(RuntimeError):
    name = "ProductNotSupportedError"

    def __init__(self) -> None:
        super().__init__(
            "The client noticed that the server is not Elasticsearch "
            "and we do not support this unknown product."
        )


def _response_message(body: object) -> object:
    error = body.get("error") if isinstance(body, dict) else None
    kind = property_value(error, "type") if error is not None else UNDEFINED
    if kind is not None and kind is not UNDEFINED:
        message: object = kind
        caused_by = property_value(error, "caused_by")
        if isinstance(caused_by, dict | list):
            message = string_value(message) + "\n\tCaused by:\n\t\t" + _cause(caused_by)
        causes = property_value(error, "root_cause")
        if isinstance(causes, list) and causes:
            message = (
                string_value(message)
                + "\n\tRoot causes:\n"
                + "\n".join("\t\t" + _cause(item) for item in causes)
            )
        return message
    if isinstance(body, dict | list):
        return encode_json(cast(JsonValue, body)).decode("utf-8")
    return body if body is not None else "Response Error"


def _cause(value: object) -> str:
    return (
        string_value(property_value(value, "type"))
        + ": "
        + string_value(property_value(value, "reason"))
    )


async def search_request(
    client: AsyncElasticsearch,
    method: str,
    path: str,
    body: bytes | None = None,
) -> object:
    headers = {"accept": "application/json" if body is not None else "application/json,text/plain"}
    if body is not None:
        headers["content-type"] = "application/json"
    # Node checks every 2xx product header and only rejects status >=400.
    # options shares the transport; the original client remains unverified so
    # each new request view performs the SDK's product check again.
    request_client = client.options(ignore_status=tuple(range(299, 400)))
    try:
        response = await request_client.perform_request(method, path, body=body, headers=headers)
    except UnsupportedProductError as error:
        raise SearchProductError() from error
    except ApiError as error:
        response_body: object = error.body
        if method == "HEAD" or error.meta.headers.get("content-length") == "0":
            response_body = ""
        raise SearchResponseError(_response_message(response_body)) from error
    # Node HEAD returns true for every non-error status, including 3xx.
    return response.meta.status < 400 if method == "HEAD" else response.body
