"""The original eager connection, pending queue and bounded per-request retry behavior."""

import asyncio
import logging
import math
import re
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast

from redis._parsers.resp2 import _AsyncRESP2Parser
from redis.asyncio.connection import Connection
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import RedisError, ResponseError

from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.security import js_truthy
from knowledge_hub.core.text import javascript_trim, node_utf8_string
from knowledge_hub.integrations.redis.models import RedisConfig


class ReplyError(ResponseError):
    """Preserve the original Redis error prefix instead of redis-py's ERR stripping."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.command: dict[str, object] = {}
        self.fatal_auth = False


class MaxRetriesPerRequestError(Exception):
    def __init__(self) -> None:
        super().__init__(
            "Reached the max retries per request limit (which is 3). "
            'Refer to "maxRetriesPerRequest" option for details.'
        )


class _SourceParser(_AsyncRESP2Parser):
    @classmethod
    def parse_error(cls, response: str) -> ReplyError:
        return ReplyError(response)


class _SourceConnection(Connection):
    def __init__(self, config: RedisConfig) -> None:
        self.config = config
        port = config.port
        if (
            isinstance(port, bool)
            or not isinstance(port, int | float)
            or not math.isfinite(port)
            or int(port) != port
            or not 0 <= port < 65536
        ):
            raise ValueError("Invalid Redis socket port")
        super().__init__(
            host=cast(str, config.host),
            port=int(port),
            db=0,
            password=None,
            lib_name=None,
            lib_version=None,
            decode_responses=True,
            encoding_errors="replace",
            protocol=2,
            parser_class=_SourceParser,
            retry=Retry(NoBackoff(), 0),
            socket_connect_timeout=10,
        )

    async def on_connect_check_health(self, check_health: bool = True) -> None:
        await super().on_connect_check_health(check_health=check_health)
        startup: list[tuple[str, list[str]]] = []
        if js_truthy(self.config.password):
            startup.append(("auth", [_argument(self.config.password)]))
        if js_truthy(self.config.database):
            startup.append(("select", [_argument(self.config.database)]))
        startup.extend(
            ("client", ["SETINFO", key, value])
            for key, value in [("LIB-NAME", "ioredis"), ("LIB-VER", "5.11.1")]
        )
        for name, args in startup:
            await self.send_command(name, *args, check_health=False)
        fatal = None
        for name, args in startup:
            try:
                await self.read_response()
            except ReplyError as error:
                failure = _startup_error(name, args, error)
                fatal = failure or fatal
        if fatal is not None:
            raise fatal
        await self._ready_check()

    async def _ready_check(self) -> None:
        while True:
            await self.send_command("info", check_health=False)
            try:
                info = cast(str, await self.read_response())
            except ReplyError as error:
                if "NOPERM" not in str(error):
                    raise
                logging.getLogger(__name__).warning(
                    'Skipping the ready check because INFO command fails: "%s". '
                    'You can disable ready check with "enableReadyCheck". '
                    "More: https://github.com/luin/ioredis/wiki/Disable-ready-check.",
                    error,
                )
                break
            values = dict(line.split(":", 1) for line in info.splitlines() if ":" in line)
            if values.get("loading", "0") == "0":
                break
            await asyncio.sleep(min(float(values.get("loading_eta_seconds", "1")), 10))


def _startup_error(name: str, args: list[str], error: ReplyError) -> ReplyError | None:
    if name == "auth":
        if "no password is set" in str(
            error
        ) or "without any password configured for the default user" in str(error):
            logging.getLogger(__name__).warning("Redis server does not require a password")
            return None
        error.command = {"name": name, "args": args}
        error.fatal_auth = True
        return error
    if name == "select":
        logging.getLogger(__name__).warning("Redis SELECT failed: %s", error)
    # Unsupported SETINFO is explicitly ignored by the source.
    return None


def _sdk_integer(value: object, default: int) -> object:
    if value is UNDEFINED:
        return default
    if not isinstance(value, str):
        return value
    match = re.match(r"[+-]?[0-9]+", javascript_trim(value))
    return int(match[0]) if match else math.nan


def _effective_config(config: RedisConfig) -> RedisConfig:
    return RedisConfig(
        host="localhost" if config.host is UNDEFINED else config.host,
        port=_sdk_integer(config.port, 6379),
        database=_sdk_integer(config.database, 0),
        password=None if config.password is UNDEFINED else config.password,
    )


def _argument(value: object) -> str:
    text = "" if value is None or value is UNDEFINED else js_string(value)
    return node_utf8_string(text)


def _arguments(values: tuple[object, ...]) -> list[str]:
    # ioredis Command flattens each top-level argument array exactly once before String conversion.
    flattened = [
        item for value in values for item in (value if isinstance(value, list) else [value])
    ]
    return [_argument(value) for value in flattened]


@dataclass(slots=True)
class _Pending:
    name: str
    args: list[str]
    future: asyncio.Future[object]


class RedisClient:
    def __init__(self, config: RedisConfig) -> None:
        self.config = _effective_config(config)
        self.connection: _SourceConnection | None = None
        self.pending: deque[_Pending] = deque()
        self.sent: deque[_Pending] = deque()
        self.wake_writer = asyncio.Event()
        self.ready = False
        self._ready_event = asyncio.Event()
        self.stopped = False
        self.closing = False
        self.runner = asyncio.create_task(self._run(), name="knowledge-hub-redis")

    async def get(self, key: object) -> str | None:
        return cast(str | None, await self._request("get", key))

    async def set(self, key: object, value: object, ttl_seconds: object = UNDEFINED) -> None:
        values = (key, value) if ttl_seconds is UNDEFINED else (key, value, "EX", ttl_seconds)
        await self._request("set", *values)

    async def delete(self, key: object) -> None:
        await self._request("del", key)

    async def ttl(self, key: object) -> int:
        return cast(int, await self._request("ttl", key))

    async def _request(self, name: str, *args: object) -> object:
        if self.stopped or (self.closing and name != "quit"):
            raise RedisConnectionError("Connection is closed.")
        future = asyncio.get_running_loop().create_future()
        self.pending.append(_Pending(name, _arguments(args), future))
        self.wake_writer.set()
        return await future

    async def _write(self) -> None:
        assert self.connection is not None
        while True:
            await self.wake_writer.wait()
            while self.pending:
                item = self.pending.popleft()
                self.sent.append(item)
                await self.connection.send_command(item.name, *item.args, check_health=False)
            self.wake_writer.clear()

    async def _read(self) -> None:
        assert self.connection is not None
        while True:
            try:
                value = await self.connection.read_response()
            except ReplyError as error:
                item = self.sent.popleft()
                error.command = {"name": item.name, "args": item.args}
                if not item.future.done():
                    item.future.set_exception(error)
            else:
                item = self.sent.popleft()
                if not item.future.done():
                    item.future.set_result(value)

    async def _serve(self) -> None:
        reader = asyncio.create_task(self._read())
        writer = asyncio.create_task(self._write())
        try:
            done, _ = await asyncio.wait([reader, writer], return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                await task
        finally:
            reader.cancel()
            writer.cancel()
            await asyncio.gather(reader, writer, return_exceptions=True)

    def _flush(self, error: Exception) -> None:
        while self.pending:
            item = self.pending.popleft()
            if not item.future.done():
                item.future.set_exception(error)

    async def _run(self) -> None:
        attempts = 0
        try:
            while not self.stopped:
                try:
                    if self.connection is None:
                        self.connection = _SourceConnection(self.config)
                    connect = cast(Callable[[], Awaitable[None]], self.connection.connect)
                    await connect()
                    self.ready, attempts = True, 0
                    self._ready_event.set()
                    self.wake_writer.set()
                    await self._serve()
                except (RedisError, OSError) as error:
                    self.ready = False
                    self._ready_event.clear()
                    if self.connection is not None:
                        await self.connection.disconnect()
                    self.pending.extendleft(reversed(self.sent))
                    self.sent.clear()
                    attempts += 1
                    if isinstance(error, ReplyError) and error.fatal_auth:
                        self._flush(error)
                    if attempts % 4 == 0:
                        self._flush(MaxRetriesPerRequestError())
                    await asyncio.sleep(min(attempts * 0.05, 2))
                except (ValueError, TypeError, OverflowError) as error:
                    # Native socket-option rejection occurs asynchronously, after source construction.
                    self._flush(error)
                    self.stopped = True
        finally:
            if self.connection is not None:
                await self.connection.disconnect()

    async def close(self) -> None:
        if self.stopped:
            return
        self.closing = True
        try:
            # Original QUIT resolves immediately while not ready; it must not await a new connection.
            if self.ready:
                await self._request("quit")
        finally:
            self.stopped = True
            self.runner.cancel()
            await asyncio.gather(self.runner, return_exceptions=True)
            self.pending.extend(self.sent)
            self.sent.clear()
            self._flush(RedisConnectionError("Connection is closed."))
