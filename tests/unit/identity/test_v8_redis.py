"""Replay the original controlled RESP transport observations with redis-py's parser."""

import asyncio
import json
from pathlib import Path
from typing import cast

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.redis.client import RedisClient
from knowledge_hub.integrations.redis.models import RedisConfig

FIXTURE = Path(__file__).parents[2] / "fixtures/contracts/v8/infra/retry/observed.json"
ROWS = json.loads(FIXTURE.read_bytes())["observations"]
SUPPLEMENT = FIXTURE.parent.parent / "supplement/observed.json"
ROWS += json.loads(SUPPLEMENT.read_bytes())["observations"][:5]


async def command(reader: asyncio.StreamReader) -> list[str]:
    line = await reader.readline()
    if not line:
        raise EOFError
    assert line.startswith(b"*")
    result = []
    for _ in range(int(line[1:])):
        length = await reader.readline()
        assert length.startswith(b"$")
        result.append((await reader.readexactly(int(length[1:]))).decode())
        assert await reader.readexactly(2) == b"\r\n"
    return result


def response(name: str, mode: object, dropped: bool) -> tuple[bytes, bool, bool]:
    if name == "select" and mode == "select-rejected":
        return b"-ERR DB index is out of range\r\n", False, dropped
    if name == "auth":
        reply = (
            b"-WRONGPASS invalid username-password pair or user is disabled.\r\n"
            if mode == "auth-wrong-password"
            else b"-ERR AUTH <password> called without any password configured for the default user. Are you sure your configuration is correct?\r\n"
        )
        return reply, False, dropped
    if name == "info":
        return b"$9\r\nloading:0\r\n", False, dropped
    if name == "get":
        if mode == "drop-first-get" and not dropped:
            return b"", True, True
        reply = (
            b"-ERR synthetic get rejected\r\n" if mode == "server-error" else b"$9\r\nsynthetic\r\n"
        )
        return reply, False, dropped
    return b"+OK\r\n", name == "quit", dropped


async def check_result(client: RedisClient, row: dict[str, object]) -> None:
    expected = cast(dict[str, object], row["result"])
    if expected["ok"]:
        if row["name"] == "pipeline":
            result = await asyncio.gather(client.get("pipeline-a"), client.get("pipeline-b"))
        else:
            result = await client.get("synthetic-key")
        assert result == expected["value"]
    else:
        error = cast(dict[str, str], expected["error"])
        with pytest.raises(Exception) as actual:
            await client.get("synthetic-key")
        assert type(actual.value).__name__ == error["name"]
        assert str(actual.value) == error["message"]


async def exchange(
    writer: asyncio.StreamWriter,
    args: list[str],
    mode: object,
    dropped: bool,
    gets: int,
    connection: int,
    reconnected: asyncio.Event,
) -> tuple[bool, int, bool]:
    reply, terminate, dropped = response(args[0].lower(), mode, dropped)
    if mode == "pipeline" and args[0] == "get":
        gets += 1
        reply = b"" if gets == 1 else b"$9\r\nsynthetic\r\n$9\r\nsynthetic\r\n"
    writer.write(reply)
    await writer.drain()
    if connection == 2 and args[0] == "info":
        reconnected.set()
    if mode == "idle-close" and connection == 1 and args[0] == "get":
        await asyncio.sleep(0.02)
        terminate = True
    return dropped, gets, terminate


@pytest.mark.parametrize("row", ROWS, ids=lambda row: row["name"])
async def test_original_retry_and_queue(row: dict[str, object]) -> None:
    mode = row["name"]
    connections = 0
    trace: list[dict[str, object]] = []
    sockets: set[asyncio.StreamWriter] = set()
    tasks: set[asyncio.Task[None]] = set()
    dropped = False
    gets = 0
    reconnected = asyncio.Event()

    async def endpoint(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal connections, dropped, gets
        connections += 1
        connection = connections
        sockets.add(writer)
        task = cast(asyncio.Task[None], asyncio.current_task())
        tasks.add(task)
        try:
            if mode == "always-disconnect":
                return
            while True:
                args = await command(reader)
                trace.append({"connection": connection, "args": args})
                dropped, gets, terminate = await exchange(
                    writer, args, mode, dropped, gets, connection, reconnected
                )
                if terminate:
                    return
        except (EOFError, asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            await writer.wait_closed()
            sockets.discard(writer)
            tasks.discard(task)

    server = await asyncio.start_server(endpoint, "127.0.0.1", 0)
    client = RedisClient(
        RedisConfig(
            host="127.0.0.1",
            port=server.sockets[0].getsockname()[1],
            password="synthetic-password" if str(mode).startswith("auth-") else UNDEFINED,
            database=5,
        )
    )
    try:
        async with asyncio.timeout(3):
            await check_result(client, row)
            if mode == "idle-close":
                await reconnected.wait()
                # Source's captured second QUIT occurs after the replacement connection is ready.
                await client._ready_event.wait()
            await client.close()
        assert trace == row["trace"]
        assert connections == row["connections"]
    finally:
        await client.close()
        for writer in list(sockets):
            writer.close()
        server.close()
        await server.wait_closed()
        if tasks:
            await asyncio.gather(*tasks)
