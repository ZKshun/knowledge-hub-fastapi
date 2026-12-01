"""Fixed v3 ChannelWrapper behavior over an ordinary aio-pika connection/channel."""

import asyncio
import contextlib
import logging
import math
import re
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractConnection, AbstractIncomingMessage

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.rabbitmq.connection import (
    OriginalHeartbeatConnection,
    connection_url,
)
from knowledge_hub.integrations.rabbitmq.json_codec import encode_json, number_text
from knowledge_hub.integrations.rabbitmq.models import MessageHandler, RabbitTopology
from knowledge_hub.integrations.rabbitmq.wire import OriginalJsonMessage
from knowledge_hub.modules.documents.models import JsonValue

_LOGGER = logging.getLogger(__name__)


class RabbitInitializationError(RuntimeError):
    pass


@dataclass(slots=True)
class _Publication:
    exchange: str
    routing_key: str
    body: bytes
    result: asyncio.Future[bool]


def _timer_seconds(milliseconds: float) -> float:
    # Node setTimeout coerces values outside the signed 32-bit timer range to 1ms.
    if not math.isfinite(milliseconds) or milliseconds < 1 or milliseconds > 2147483647:
        return 0.001
    return math.floor(milliseconds) / 1000


class RabbitMqClient:
    def __init__(self, config: Settings, topology: tuple[RabbitTopology, ...]) -> None:
        self._config = config
        self._topology = topology
        self._handlers: dict[str, MessageHandler] = {}
        self._connection: AbstractConnection | None = None
        self._channel: AbstractChannel | None = None
        self._runner: asyncio.Task[None] | None = None
        self._ready = asyncio.Event()
        self._lost = asyncio.Event()
        self._has_wrapper = False
        self._stopping = False
        self._setting_up = False
        self._pending: deque[_Publication] = deque()
        self._publishing: dict[asyncio.Task[None], _Publication] = {}

    @property
    def is_enabled(self) -> bool:
        return self._config.rabbitmq_enabled

    def register_handler(self, queue: str, handler: MessageHandler) -> None:
        self._handlers[queue] = handler

    async def initialize(self) -> None:
        if not self.is_enabled:
            return
        self._has_wrapper = True
        self._runner = asyncio.create_task(self._connection_loop())
        try:
            await asyncio.wait_for(
                self._ready.wait(), _timer_seconds(self._config.rabbitmq_connect_timeout_ms)
            )
        except TimeoutError:
            with contextlib.suppress(Exception):
                await self.close()
            self._has_wrapper = False
            safe_url = re.sub(
                r"//([^:/@]+):([^@]+)@",
                r"//\1:***@",
                self._config.rabbitmq_url.get_secret_value(),
            )
            raise RabbitInitializationError(
                f"RabbitMQ 连接超时（{number_text(self._config.rabbitmq_connect_timeout_ms)}ms）："
                f"{safe_url}。请检查服务是否启动、5672 是否被其他容器占用、账号密码是否正确"
            ) from None
        except asyncio.CancelledError:
            await self.close()
            self._has_wrapper = False
            raise

    async def close(self) -> None:
        self._stopping = True
        if self._runner is not None:
            self._runner.cancel()
        for publication in [*self._pending, *self._publishing.values()]:
            if not publication.result.done():
                publication.result.set_result(False)
        self._pending.clear()
        if self._channel is not None:
            await self._channel.close()
            self._channel = None
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
        if self._runner is not None:
            await asyncio.gather(self._runner, return_exceptions=True)
        await asyncio.gather(*self._publishing, return_exceptions=True)

    async def publish(self, exchange: str, routing_key: str, payload: JsonValue) -> bool:
        if not self.is_enabled or not self._has_wrapper:
            return False
        try:
            body = encode_json(payload)
        except (ValueError, TypeError, OverflowError, RecursionError):
            _LOGGER.warning("rabbitmq_encode_failed")
            return False
        result = asyncio.get_running_loop().create_future()
        self._pending.append(_Publication(exchange, routing_key, body, result))
        self._flush()
        # Cancelling an HTTP waiter must not cancel a message already queued in the
        # original Promise-based ChannelWrapper. Shutdown separately resolves pending.
        return await asyncio.shield(result)

    async def _connection_loop(self) -> None:
        while not self._stopping:
            try:
                await self._connected_cycle()
            except asyncio.CancelledError:
                return
            except Exception as error:
                _LOGGER.warning("rabbitmq_connection_failed: %s", type(error).__name__)
            if not self._stopping:
                await asyncio.sleep(5)

    async def _connected_cycle(self) -> None:
        connection = await aio_pika.connect(
            connection_url(self._config.rabbitmq_url.get_secret_value()),
            timeout=None,
            connection_class=OriginalHeartbeatConnection,
        )
        self._connection = connection
        self._setting_up = True
        self._lost.clear()
        connection.close_callbacks.add(self._connection_closed)
        try:
            channel = await connection.channel(publisher_confirms=True, on_return_raises=False)
            self._channel = channel
            channel.close_callbacks.add(self._channel_closed)
            await self._setup(channel)
            self._setting_up = False
            self._ready.set()
            self._flush()
        except Exception as error:
            # A channel-only setup failure waits for a connection reconnection; it
            # does not silently create a replacement channel on the same connection.
            _LOGGER.warning("rabbitmq_setup_failed: %s", type(error).__name__)
        await self._lost.wait()
        await connection.close()
        if self._connection is connection:
            self._connection = None

    def _connection_closed(
        self, connection: AbstractConnection | None, error: BaseException | None = None
    ) -> None:
        if connection is self._connection:
            self._channel = None
            self._lost.set()

    def _channel_closed(
        self, channel: AbstractChannel | None, error: BaseException | None = None
    ) -> None:
        if channel is self._channel:
            self._channel = None

    async def _setup(self, channel: AbstractChannel) -> None:
        for topology in self._topology:
            exchange = await channel.declare_exchange(topology.exchange, "topic", durable=True)
            queue = await channel.declare_queue(topology.queue, durable=True)
            for routing_key in topology.routing_keys:
                await queue.bind(exchange, routing_key)
        index = 0
        # JS Map iteration sees handlers appended while an earlier consume awaits.
        while index < len(self._handlers):
            queue_name = tuple(self._handlers)[index]
            handler = self._handlers[queue_name]
            index += 1
            target = await channel.get_queue(queue_name, ensure=False)
            await target.consume(self._consumer(handler), no_ack=False)

    @staticmethod
    def _consumer(
        handler: MessageHandler,
    ) -> Callable[[AbstractIncomingMessage], Awaitable[None]]:
        async def consume(message: AbstractIncomingMessage) -> None:
            try:
                await handler(message.body)
                await message.ack(multiple=False)
            except Exception as error:
                _LOGGER.warning("rabbitmq_consumer_failed: %s", type(error).__name__)
                await message.nack(multiple=False, requeue=False)

        return consume

    def _flush(self) -> None:
        channel = self._channel
        if channel is None or channel.is_closed or self._stopping or self._setting_up:
            return
        while self._pending:
            publication = self._pending.popleft()
            task = asyncio.create_task(self._send(channel, publication))
            self._publishing[task] = publication
            task.add_done_callback(self._publishing.pop)

    @staticmethod
    async def _send(channel: AbstractChannel, publication: _Publication) -> None:
        try:
            exchange = await channel.get_exchange(publication.exchange, ensure=False)
            await exchange.publish(
                OriginalJsonMessage(
                    publication.body,
                    content_type="application/json",
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                ),
                routing_key=publication.routing_key,
                mandatory=False,
                timeout=None,
            )
            succeeded = True
        except asyncio.CancelledError:
            succeeded = False
        except Exception as error:
            _LOGGER.warning("rabbitmq_publish_failed: %s", type(error).__name__)
            succeeded = False
        if not publication.result.done():
            publication.result.set_result(succeeded)
