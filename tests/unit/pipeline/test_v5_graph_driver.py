"""Actual Python 6.2 driver on the six original synthetic Bolt scenarios."""

import asyncio
import json
import logging
import struct
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from neo4j.exceptions import IncompleteCommit, ServiceUnavailable, SessionExpired

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.neo4j.client import GraphSession, bolt_value, create_driver

ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v5/graph"
SOURCE = json.loads((ARCHIVE / "driver-bolt.json").read_text(encoding="utf-8"))
URI_SOURCE = [
    item
    for name in ("uri", "uri-query")
    for item in json.loads((ARCHIVE / f"{name}.json").read_text(encoding="utf-8"))["observations"]
]


def pack(value: Any) -> bytes:
    if value is None:
        return b"\xc0"
    if isinstance(value, bool):
        return b"\xc3" if value else b"\xc2"
    if isinstance(value, int):
        return bytes([value])
    if isinstance(value, str):
        data = value.encode()
        size = len(data)
        prefix = (
            bytes([0x80 + size])
            if size < 16
            else bytes([0xD0, size])
            if size < 256
            else b"\xd1" + struct.pack(">H", size)
        )
        return prefix + data
    if isinstance(value, list):
        return bytes([0x90 + len(value)]) + b"".join(map(pack, value))
    return bytes([0xA0 + len(value)]) + b"".join(
        pack(key) + pack(item) for key, item in value.items()
    )


def message(signature: int, value: object) -> bytes:
    body = bytes([0xB1, signature]) + pack(value)
    return struct.pack(">H", len(body)) + body + b"\0\0"


class BoltPeer:
    def __init__(self, scenario: str) -> None:
        self.scenario = scenario
        self.trace: list[str] = []
        self.state = {"runs": 0, "pulls": 0}
        self.writers: set[asyncio.StreamWriter] = set()
        self.tasks: set[asyncio.Task[Any]] = set()

    def failed_message(self):
        return 0x7F, {
            "code": "Neo.TransientError.General.DatabaseUnavailable",
            "message": "synthetic graph unavailable",
            "gql_status": "50N42",
            "description": "error: general processing exception",
            "diagnostic_record": {"_idempotent": self.scenario != "run_not_idempotent"},
        }

    async def respond(self, signature: int, failed: bool):
        if signature == 0x01:
            return 0x70, {"server": "Neo4j/2025.01", "connection_id": "synthetic-graph"}, False
        if signature == 0x0F:
            self.trace.append("RESET")
            return 0x70, {}, False
        if signature == 0x02:
            return None, {}, failed
        if failed:
            return 0x7E, {}, failed
        if signature == 0x10:
            return self.on_run()
        if signature in (0x3F, 0x2F):
            return await self.on_pull()
        return 0x70, {}, False

    def on_run(self):
        self.state["runs"] += 1
        self.trace.append(f"RUN:{self.state['runs']}")
        if self.scenario == "drop_run":
            return None, {}, False
        if self.scenario.startswith("run_") and (
            self.state["runs"] == 1 or self.scenario == "run_idempotent_twice"
        ):
            return *self.failed_message(), True
        return 0x70, {"fields": [], "t_first": 0}, False

    async def on_pull(self):
        self.state["pulls"] += 1
        self.trace.append(f"PULL:{self.state['pulls']}")
        if self.scenario == "pull_idempotent":
            return *self.failed_message(), True
        await asyncio.sleep(0.02)
        self.trace.append("SUMMARY")
        return 0x70, {"type": "w", "t_last": 0, "db": "neo4j", "bookmark": "synthetic:1"}, False

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.writers.add(writer)
        failed = False
        try:
            await reader.readexactly(20)
            writer.write(bytes([0, 0, 7, 5]))
            await writer.drain()
            parts: list[bytes] = []
            while True:
                size = int.from_bytes(await reader.readexactly(2), "big")
                if size:
                    parts.append(await reader.readexactly(size))
                    continue
                if not parts:
                    continue
                data = b"".join(parts)
                parts.clear()
                code, payload, failed = await self.respond(data[1], failed)
                if code is None:
                    return
                writer.write(message(code, payload))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.writers.discard(writer)
            writer.close()
            await writer.wait_closed()

    def connected(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.create_task(self.handle(reader, writer))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


@asynccontextmanager
async def bolt_peer(scenario: str):
    peer = BoltPeer(scenario)
    server = await asyncio.start_server(peer.connected, "127.0.0.1", 0)
    try:
        yield f"bolt://127.0.0.1:{server.sockets[0].getsockname()[1]}", peer.state, peer.trace
    finally:
        server.close()
        await server.wait_closed()
        for writer in list(peer.writers):
            writer.close()
        if peer.tasks:
            await asyncio.gather(*peer.tasks)


@pytest.mark.parametrize("original", SOURCE["observations"], ids=lambda item: item["scenario"])
async def test_python_driver_matches_original_bolt_retry_and_completion(
    original: dict[str, Any],
) -> None:
    async with bolt_peer(original["scenario"]) as (uri, state, trace):
        driver = create_driver(uri, "neo4j", "synthetic")
        session = driver.session()
        try:
            try:
                await asyncio.wait_for(
                    session.run("CREATE (:SyntheticGraphProbe {id: $id})", {"id": "synthetic"}),
                    timeout=5,
                )
            except Exception as error:
                assert original["outcome"]["kind"] == "error"
                assert error.message == original["outcome"]["message"]
            else:
                assert original["outcome"]["kind"] == "success"
                assert trace[-1] == "SUMMARY"
            assert state["runs"] == original["runs"]
            # The dropped peer can close before reading an already pipelined PULL.
            if original["scenario"] != "drop_run":
                assert state["pulls"] == original["pulls"]
        finally:
            await session.close()
            await driver.close()


async def test_original_batch_log_after_server_eof(caplog: pytest.LogCaptureFixture) -> None:
    from knowledge_hub.modules.pipeline.graph_build import GraphBuildService
    from knowledge_hub.modules.pipeline.models import PipelineDocument

    original = json.loads((ARCHIVE / "drop-batch.json").read_text(encoding="utf-8"))
    caplog.set_level(logging.INFO, logger="knowledge_hub.modules.pipeline.graph_build")
    async with bolt_peer("drop_run") as (uri, state, trace):
        service = GraphBuildService(
            enabled=True, uri=uri, user="neo4j", password="synthetic", chunker=None, extractor=None
        )
        service._driver = create_driver(uri, "neo4j", "synthetic")
        try:
            result = await service.build_batch(
                [PipelineDocument(id="synthetic-drop", title="Synthetic", content="body", status=1)]
            )
            assert result is None and original["outcome"] == "resolved"
            assert state["runs"] == 1 and trace == ["RUN:1"]
            assert [
                [record.levelname.lower(), record.getMessage()]
                for record in caplog.records
                if record.name == "knowledge_hub.modules.pipeline.graph_build"
            ] == original["logs"]
        finally:
            await service.close()


@pytest.mark.parametrize(
    "error_type,message,cause",
    [
        (
            ServiceUnavailable,
            "Failed to read from defunct connection synthetic",
            OSError("lookup failed"),
        ),
        (ServiceUnavailable, "Failed to write to defunct connection synthetic", OSError("No data")),
        (ServiceUnavailable, "Failed to read from defunct connection synthetic", None),
        (SessionExpired, "Failed to read from defunct connection synthetic", OSError("No data")),
        (IncompleteCommit, "Failed to read from defunct connection synthetic", OSError("No data")),
    ],
)
async def test_other_driver_errors_keep_original_exception(error_type, message, cause) -> None:
    failure = error_type(message)
    failure.__cause__ = cause

    class FailingSession:
        async def run(self, *args):
            raise failure

    with pytest.raises(error_type) as caught:
        await GraphSession(FailingSession()).run("RETURN 1")
    assert caught.value is failure


def test_node_number_and_undefined_packstream_boundary() -> None:
    values = bolt_value(
        {
            "zero": 0,
            "bool": False,
            "nested": [1, UNDEFINED, {"drop": UNDEFINED, "keep": 2}],
            "omit": UNDEFINED,
        }
    )
    assert values == {"zero": 0.0, "bool": False, "nested": [1.0, None, {"keep": 2.0}]}
    assert type(values["zero"]) is float


@pytest.mark.parametrize("original", URI_SOURCE, ids=lambda item: item["uri"])
async def test_original_uri_construction(
    original: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from knowledge_hub.integrations.neo4j import client

    actual_factory = client.AsyncGraphDatabase.driver
    uris = []

    def factory(uri, *args, **kwargs):
        uris.append(uri)
        return actual_factory(uri, *args, **kwargs)

    monkeypatch.setattr(client.AsyncGraphDatabase, "driver", factory)
    try:
        driver = create_driver(original["uri"], "neo4j", "synthetic")
    except Exception as error:
        assert str(error) == original["error"]["message"]
        assert type(error).__name__ == original["error"]["name"]
    else:
        try:
            assert original.get("result") == "created"
            parsed = urlsplit(uris[0])
            assert (parsed.hostname, parsed.port or 7687) == (
                original["parsed"]["host"],
                original["parsed"]["port"],
            )
            assert {key: value[0] for key, value in parse_qs(parsed.query).items()} == original[
                "parsed"
            ]["query"]
        finally:
            await driver.close()
