"""Original Undici header/body timeout phases over the pinned aiohttp transport.

Request adapter derives from elastic-transport-python 8.17.1
elastic_transport/_node/_http_aiohttp.py (Apache-2.0, Elasticsearch B.V.).
Timeout/error rules follow @elastic/transport 8.10.2 UndiciConnection.js.
Modified 2026-12-01; see THIRD_PARTY_NOTICES.md for upstream notices.
"""

import asyncio
import gzip
import ssl

import aiohttp
from elastic_transport import (
    AiohttpHttpNode,
    ApiResponseMeta,
    ConnectionError,
    ConnectionTimeout,
    HttpHeaders,
    TlsError,
)
from elastic_transport._node._base import BUILTIN_EXCEPTIONS, RERAISE_EXCEPTIONS, NodeApiResponse
from elastic_transport._node._http_aiohttp import RequestKwarg, aiohttp_fingerprint
from elastic_transport.client_utils import DEFAULT, DefaultType
from yarl import URL


class OriginalHttpNode(AiohttpHttpNode):
    _allow_redirects: bool = True

    def _request_url(self, target: str) -> str | URL:
        return self.base_url + target

    def _create_aiohttp_session(self) -> None:
        super()._create_aiohttp_session()
        assert self.session is not None and self.session.connector is not None
        # Pinned aiohttp retries idempotent disconnects internally. Source has
        # one retry layer, and a separate 256-connection pool for each node.
        self.session._retry_connection = False
        self.session.connector._limit = self._connections_per_node

    async def perform_request(  # type: ignore[override]
        self,
        method: str,
        target: str,
        body: bytes | None = None,
        headers: HttpHeaders | None = None,
        request_timeout: DefaultType | float | None = DEFAULT,
    ) -> NodeApiResponse:
        if self.session is None:
            self._create_aiohttp_session()
        resolved = self.config.request_timeout if request_timeout is DEFAULT else request_timeout
        request_headers = self._headers.copy()
        if headers:
            request_headers.update(headers)
        wire_body = body or None
        if wire_body and self._http_compress:
            wire_body = gzip.compress(wire_body)
            request_headers["content-encoding"] = "gzip"
        kwargs: RequestKwarg = {}
        if self._ssl_assert_fingerprint:
            kwargs["ssl"] = aiohttp_fingerprint(self._ssl_assert_fingerprint)
        try:
            response, data, duration = await self._request_phases(
                method, target, wire_body, request_headers, resolved, kwargs
            )
        except RERAISE_EXCEPTIONS:
            raise
        except Exception as error:
            failure = _connection_error(error)
            self._log_request(
                method=method, target=target, headers=request_headers, body=body, exception=failure
            )
            raise failure from None
        meta = ApiResponseMeta(
            node=self.config,
            duration=duration,
            http_version="1.1",
            status=response.status,
            headers=HttpHeaders(response.headers),
        )
        self._log_request(
            method=method,
            target=target,
            headers=request_headers,
            body=body,
            meta=meta,
            response=data,
        )
        return NodeApiResponse(meta, data)

    async def _request_phases(
        self,
        method: str,
        target: str,
        body: bytes | None,
        headers: HttpHeaders,
        header_timeout: float | None,
        kwargs: RequestKwarg,
    ) -> tuple[aiohttp.ClientResponse, bytes, float]:
        assert self.session is not None
        started = self._loop.time()
        # The per-request deadline ends at headers. Body timeout is the original
        # connection default and resets as data arrives; it isn't a total timer.
        async with asyncio.timeout(header_timeout):
            response = await self.session.request(
                method,
                self._request_url(target),
                data=body,
                headers=headers,
                allow_redirects=self._allow_redirects,
                timeout=aiohttp.ClientTimeout(total=None, sock_read=self.config.request_timeout),
                **kwargs,
            )
        try:
            async with response:
                data = await response.read()
        except RERAISE_EXCEPTIONS:
            raise
        except Exception as error:
            # Original Undici body iteration wraps failures as ConnectionError,
            # including idle timeouts. Existing transport then owns the retry.
            raise ConnectionError(str(error), errors=(error,)) from error
        return response, data, self._loop.time() - started


def _connection_error(error: Exception) -> Exception:
    if isinstance(error, ConnectionError):
        return error
    if isinstance(error, TimeoutError):
        return ConnectionTimeout("Connection timed out during request", errors=(error,))
    if isinstance(error, ssl.SSLError | aiohttp.ClientSSLError):
        return TlsError(str(error), errors=(error,))
    if isinstance(error, BUILTIN_EXCEPTIONS):
        raise error
    return ConnectionError(str(error), errors=(error,))
