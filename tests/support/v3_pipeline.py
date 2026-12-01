"""Dedicated real v3 dependencies and a controlled loopback embedding provider."""

import asyncio
import base64
import json
import logging
import struct
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx

from scripts.legacy_v3.embedding_server import synthetic_vector


@asynccontextmanager
async def embedding_http():
    calls = []

    async def handle(reader, writer):
        headers = await reader.readuntil(b"\r\n\r\n")
        values = dict(line.split(b":", 1) for line in headers.split(b"\r\n")[1:] if b":" in line)
        length = next(
            int(value) for name, value in values.items() if name.lower() == b"content-length"
        )
        request = json.loads(await reader.readexactly(length))
        calls.append(request)
        inputs = request["input"]
        failed = any("__KH_SYNTHETIC_EMBEDDING_ERROR__" in item for item in inputs)
        if failed:
            status, result = (
                "400 Bad Request",
                {"error": {"message": "synthetic embedding failure", "type": "fixture_error"}},
            )
        else:
            data = []
            for index, text in enumerate(inputs):
                vector = synthetic_vector(text, request.get("dimensions", 4))
                encoded = base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode()
                data.append({"object": "embedding", "index": index, "embedding": encoded})
            status, result = "200 OK", {"object": "list", "data": data, "model": request["model"]}
        body = json.dumps(result).encode()
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}/v1", calls
    finally:
        server.close()
        await server.wait_closed()


@asynccontextmanager
async def isolated_vhost():
    name = "kh-v3-e2e-" + uuid4().hex
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:55673", auth=("kh_pipeline", "local-pipeline-contract-only")
    ) as client:
        (await client.put("/api/vhosts/" + name, json={})).raise_for_status()
        (
            await client.put(
                "/api/permissions/" + name + "/kh_pipeline",
                json={"configure": ".*", "read": ".*", "write": ".*"},
            )
        ).raise_for_status()
        try:
            yield f"amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/{name}"
        finally:
            (await client.delete("/api/vhosts/" + name)).raise_for_status()


async def search_chunks(client, document_id):
    response = await client.post(
        "http://127.0.0.1:59201/kh_chunk/_search",
        json={"query": {"term": {"document_id": document_id}}, "size": 100},
    )
    response.raise_for_status()
    return sorted(response.json()["hits"]["hits"], key=lambda item: item["_source"]["chunk_index"])


async def wait_for_chunks(client, document_id, heading):
    async with asyncio.timeout(30):
        while True:
            values = await search_chunks(client, document_id)
            if values and all(heading in item["_source"]["content"] for item in values):
                return values
            await asyncio.sleep(0.03)


async def wait_for_event(caplog, document_id, message):
    ready = asyncio.Event()
    loop = asyncio.get_running_loop()

    class Completion(logging.Handler):
        def emit(self, record):
            if document_id in record.getMessage() and message in record.getMessage():
                loop.call_soon_threadsafe(ready.set)

    logger = logging.getLogger("knowledge_hub.modules.pipeline.orchestrator")
    handler = Completion()
    logger.addHandler(handler)
    try:
        for record in caplog.records:
            handler.emit(record)
        await asyncio.wait_for(ready.wait(), 30)
    finally:
        logger.removeHandler(handler)
