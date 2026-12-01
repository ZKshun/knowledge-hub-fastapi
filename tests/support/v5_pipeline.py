"""A loopback chat endpoint using the identical source-evidence response recipe."""

import asyncio
import json
from contextlib import asynccontextmanager

from scripts.legacy_v5.chat_server import synthetic_response


@asynccontextmanager
async def chat_http():
    calls = []

    async def handle(reader, writer):
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            lines = headers.split(b"\r\n")
            assert lines[0] == b"POST /v1/chat/completions HTTP/1.1"
            fields = dict(line.split(b":", 1) for line in lines[1:] if b":" in line)
            length = next(int(v) for k, v in fields.items() if k.lower() == b"content-length")
            raw = await reader.readexactly(length)
            request = json.loads(raw)
            calls.append(request)
            status, response = synthetic_response(request)
            body = json.dumps(response, ensure_ascii=False, separators=(",", ":")).encode()
            phrase = "OK" if status == 200 else "Bad Request"
            writer.write(
                f"HTTP/1.1 {status} {phrase}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
                + body
            )
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}/v1", calls
    finally:
        server.close()
        await server.wait_closed()
