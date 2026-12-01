"""URL heartbeat coercion/negotiation from fixed amqplib 2.0.1.

The local aio-pika underlay hook retains its connection/close callback lifecycle;
it never replaces the SDK's global connection factory.
"""

import asyncio
import re
from typing import Any

from aio_pika.abc import TimeoutType, UnderlayConnection
from aio_pika.connection import Connection
from aiormq.abc import AbstractConnection
from aiormq.connection import Connection as AmqpConnection
from aiormq.connection import FrameReceiver
from pamqp import commands
from pamqp.base import Frame
from pamqp.frame import FrameTypes
from yarl import URL

from knowledge_hub.core.text import javascript_trim


def connection_url(value: str) -> URL:
    url = URL(value)
    heartbeat = url.query.get("heartbeat") or "5"
    match = re.match(r"^[+-]?[0-9]+", javascript_trim(heartbeat))
    if match is None:
        raise ValueError("Invalid heartbeat integer")
    parsed = int(match[0])
    if parsed < 0:
        raise ValueError("Invalid unsigned heartbeat")
    return url.update_query(heartbeat=str(parsed))


class _NegotiatingConnection(AmqpConnection):
    # 6.8.1 declares this static but its three callers all use self._rpc. A bound
    # override is necessary to update only this connection after receiving Tune.
    async def _rpc(  # type: ignore[override]
        self,
        request: Frame,
        writer: asyncio.StreamWriter,
        frame_receiver: FrameReceiver,
        wait_response: bool = True,
    ) -> FrameTypes | None:
        response = await super()._rpc(request, writer, frame_receiver, wait_response)
        if isinstance(response, commands.Connection.Tune):
            desired = int(self.url.query["heartbeat"])
            server = response.heartbeat
            self.heartbeat_timeout = (
                0 if desired == 0 else max(server, desired) if server == 0 else min(server, desired)
            )
            # aiormq 6.8.1 computes this once before negotiation; keep its local
            # heartbeat machinery consistent with the value actually sent on wire.
            self._Connection__heartbeat_grace_timeout = (
                self.heartbeat_timeout + 1
            ) * self.HEARTBEAT_GRACE_MULTIPLIER
        return response


class _NegotiatingUnderlay(UnderlayConnection):
    @classmethod
    async def make_connection(
        cls,
        url: URL,
        timeout: TimeoutType = None,  # noqa: ASYNC109
        **kwargs: Any,
    ) -> AbstractConnection:
        connection = _NegotiatingConnection(url, **kwargs)
        await asyncio.wait_for(connection.connect(), timeout=timeout)
        await connection.ready()
        return connection


class OriginalHeartbeatConnection(Connection):
    # Both timeout parameter names above/below are fixed SDK override signatures.
    async def connect(self, timeout: TimeoutType = None) -> None:  # noqa: ASYNC109
        self.transport = await _NegotiatingUnderlay.connect(
            self.url, self._on_connection_close, timeout=timeout, **self.kwargs
        )
        await self._on_connected()
