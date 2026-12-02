"""Bind the two independent-review source findings to fixed recipes and private endpoints."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from scripts.legacy_v8.smtp_sink import Sink

ROOT = Path(__file__).resolve().parents[2]


async def read_command(reader: asyncio.StreamReader) -> list[str]:
    line = await reader.readline()
    if not line:
        raise EOFError
    if not line.startswith(b"*"):
        raise ValueError("Expected RESP command array")
    values = []
    for _ in range(int(line[1:])):
        size = await reader.readline()
        if not size.startswith(b"$"):
            raise ValueError("Expected RESP argument")
        values.append((await reader.readexactly(int(size[1:]))).decode("utf-8"))
        if await reader.readexactly(2) != b"\r\n":
            raise ValueError("Expected RESP argument terminator")
    return values


class ReadyEndpoint:
    def __init__(self) -> None:
        self.trace: list[dict[str, object]] = []
        self.connections = 0

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections += 1
        connection = self.connections
        try:
            while True:
                args = await read_command(reader)
                self.trace.append({"connection": connection, "args": args})
                if args[0] == "info":
                    writer.write(
                        b"-NOPERM this user has no permissions to run the 'info' command\r\n"
                    )
                elif args[0] == "get":
                    writer.write(b"$9\r\nsynthetic\r\n")
                else:
                    writer.write(b"+OK\r\n")
                await writer.drain()
                if args[0] == "quit":
                    break
        except (EOFError, asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            await writer.wait_closed()


async def run(output: Path, node: str) -> None:
    sink = Sink(output / "smtp", "accept")
    endpoint = ReadyEndpoint()
    smtp = await asyncio.start_server(sink.handle, "127.0.0.1", 0)
    redis = await asyncio.start_server(endpoint.handle, "127.0.0.1", 0)
    environment = os.environ.copy()
    for name in list(environment):
        if name.startswith(("MAIL_", "REDIS_", "OPENAI_", "LLM_", "DASHSCOPE_", "NEO4J_")):
            del environment[name]
    environment.update(TZ="UTC", NO_PROXY="127.0.0.1,localhost,::1")
    try:
        with (output / "original.stdout").open("wb") as stdout:
            with (output / "original.stderr").open("wb") as stderr:
                process = await asyncio.create_subprocess_exec(
                    node,
                    str(Path(__file__).with_suffix(".cjs")),
                    str(ROOT / ".local/legacy-v8"),
                    str(ROOT / ".local/v8-source-build-manifest.json"),
                    str(output / "capture"),
                    str(smtp.sockets[0].getsockname()[1]),
                    str(redis.sockets[0].getsockname()[1]),
                    cwd=ROOT,
                    env=environment,
                    stdout=stdout,
                    stderr=stderr,
                )
                try:
                    code = await asyncio.wait_for(process.wait(), timeout=30)
                finally:
                    if process.returncode is None:
                        process.terminate()
                        await process.wait()
                if code:
                    raise RuntimeError(f"Original review capture failed with exit {code}")
        (output / "redis-endpoint.json").write_text(
            json.dumps({"trace": endpoint.trace, "connections": endpoint.connections}, indent=2)
            + "\n",
            encoding="utf-8",
        )
    finally:
        smtp.close()
        redis.close()
        await smtp.wait_closed()
        await redis.wait_closed()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--node", default="D:/lxs-software/nodejs/node.exe")
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output.exists():
        raise ValueError("Use a new evidence destination inside this worktree")
    output.mkdir()
    (output / "smtp").mkdir()
    asyncio.run(run(output, args.node))


if __name__ == "__main__":
    main()
