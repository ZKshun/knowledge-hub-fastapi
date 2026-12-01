"""Loopback-only synthetic broker support; never stops a broker or unrelated connection."""

import asyncio
import contextlib
import os
import time
from collections.abc import Callable
from urllib.parse import quote, urlsplit

import httpx


async def prepare_vhost(name: str = "mq-probe-python") -> str:
    if name not in {"mq-probe-python", "mq-probe-original"}:
        raise ValueError("Only dedicated mq-probe vhosts are allowed")
    management = os.getenv("KH_MQ_MANAGEMENT_URL", "http://127.0.0.1:55673")
    if urlsplit(management).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Only the loopback synthetic broker is allowed")
    user = os.environ["KH_MQ_MANAGEMENT_USER"]
    password = os.environ["KH_MQ_MANAGEMENT_PASSWORD"]
    async with httpx.AsyncClient(base_url=management, auth=(user, password)) as client:
        response = await client.put(f"/api/vhosts/{name}", json={})
        response.raise_for_status()
        response = await client.put(
            f"/api/permissions/{name}/{quote(user, safe='')}",
            json={"configure": ".*", "write": ".*", "read": ".*"},
        )
        response.raise_for_status()
    port = int(os.getenv("KH_MQ_PORT", "55672"))
    return f"amqp://{quote(user, safe='')}:{quote(password, safe='')}@127.0.0.1:{port}/{name}"


async def wait_until(predicate: Callable[[], bool], deadline_seconds: float = 9) -> None:
    async with asyncio.timeout(deadline_seconds):
        # The observed broker/proxy state exposes no single awaitable notification.
        while not predicate():  # noqa: ASYNC110
            await asyncio.sleep(0.01)


class AmqpProbeProxy:
    def __init__(self, backend_port: int) -> None:
        self.backend_port = backend_port
        self.methods: list[dict[str, int | str]] = []
        self.hold_confirms = False
        self.reject_connections: int | None = 0
        self.connection_attempts: list[float] = []
        self.held: list[tuple[asyncio.StreamWriter, bytes]] = []
        self._writers: set[asyncio.StreamWriter] = set()
        self._sessions: set[asyncio.Task[None]] = set()
        self._server: asyncio.Server | None = None
        self._started = time.monotonic()

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._accepted, "127.0.0.1", 0)
        return int(self._server.sockets[0].getsockname()[1])

    def _accepted(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connection_attempts.append(time.monotonic())
        if (
            self.reject_connections is None
            or len(self.connection_attempts) <= self.reject_connections
        ):
            writer.close()
            return
        task = asyncio.create_task(self._session(reader, writer))
        self._sessions.add(task)
        task.add_done_callback(self._sessions.discard)

    async def _session(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        upstream: asyncio.StreamWriter | None = None
        self._writers.add(writer)
        try:
            backend, upstream = await asyncio.open_connection("127.0.0.1", self.backend_port)
            self._writers.add(upstream)
            async with asyncio.TaskGroup() as tasks:
                tasks.create_task(self._pipe(reader, upstream, "client"))
                tasks.create_task(self._pipe(backend, writer, "broker"))
        except (ExceptionGroup, ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            for connection in (writer, upstream):
                if connection is not None:
                    connection.close()
                    with contextlib.suppress(ConnectionError):
                        await connection.wait_closed()
                    self._writers.discard(connection)

    async def _pipe(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, direction: str
    ) -> None:
        if direction == "client":
            writer.write(await reader.readexactly(8))
        while True:
            header = await reader.readexactly(7)
            payload = await reader.readexactly(int.from_bytes(header[3:7], "big") + 1)
            frame = header + payload
            confirm = self._record(payload[:-1], direction) if header[0] == 1 else False
            if confirm and self.hold_confirms:
                self.held.append((writer, frame))
            else:
                writer.write(frame)
                await writer.drain()

    def _record(self, payload: bytes, direction: str) -> bool:
        class_id, method_id = int.from_bytes(payload[:2]), int.from_bytes(payload[2:4])
        if class_id in {20, 40, 50, 60, 85} or (class_id, method_id) == (10, 31):
            record: dict[str, int | str] = {
                "direction": direction,
                "classId": class_id,
                "methodId": method_id,
                "atMs": round((time.monotonic() - self._started) * 1000),
            }
            if class_id == 60 and method_id in {80, 120}:
                record["flags"] = payload[12]
            if (class_id, method_id) == (10, 31):
                record["heartbeat"] = int.from_bytes(payload[10:12])
            self.methods.append(record)
        return direction == "broker" and class_id == 60 and method_id in {80, 120}

    async def release_confirms(self) -> None:
        self.hold_confirms = False
        for writer, frame in self.held:
            if not writer.is_closing():
                writer.write(frame)
                await writer.drain()
        self.held.clear()

    async def disconnect(self) -> None:
        self.held.clear()
        for writer in tuple(self._writers):
            writer.close()
        await asyncio.sleep(0)

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
        await self.disconnect()
        for task in tuple(self._sessions):
            task.cancel()
        await asyncio.gather(*self._sessions, return_exceptions=True)
