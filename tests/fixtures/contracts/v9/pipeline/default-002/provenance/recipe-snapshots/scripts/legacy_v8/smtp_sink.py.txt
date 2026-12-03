"""Loopback-only synthetic SMTP capture; never relays or delivers messages."""

import argparse
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
USER = "kh-v8-synthetic"
PASSWORD = "local-mail-contract-only"


class Sink:
    def __init__(self, output: Path, mode: str) -> None:
        self.output = output
        self.mode = mode
        self.connections = 0
        self.messages = 0

    def event(self, connection: int, kind: str, **values: object) -> None:
        with (self.output / "events.jsonl").open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps({"connection": connection, "kind": kind, **values}) + "\n")

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.connections += 1
        connection = self.connections
        self.event(connection, "connect")
        session = Session(self, connection, reader, writer)
        try:
            await session.run()
        except (ConnectionError, asyncio.IncompleteReadError, TimeoutError) as error:
            self.event(connection, "connection-error", error=type(error).__name__)
        finally:
            writer.close()
            await writer.wait_closed()
            self.event(connection, "close")


class Session:
    def __init__(
        self,
        sink: Sink,
        connection: int,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        self.sink, self.connection, self.reader, self.writer = sink, connection, reader, writer
        self.authenticated = False
        self.sender = ""
        self.recipients: list[str] = []

    async def reply(self, value: str) -> None:
        self.sink.event(self.connection, "reply", value=value)
        self.writer.write(value.encode("ascii") + b"\r\n")
        await self.writer.drain()

    async def line(self) -> bytes:
        return await asyncio.wait_for(self.reader.readline(), timeout=60)

    async def authenticate(self, argument: str) -> None:
        method, _, initial = argument.partition(" ")
        if method.upper() == "PLAIN":
            if not initial:
                await self.reply("334 ")
                initial = (await self.line()).decode("ascii").strip()
            parts = base64.b64decode(initial).split(b"\0")
            valid = parts[-2:] == [USER.encode(), PASSWORD.encode()]
        elif method.upper() == "LOGIN":
            if not initial:
                await self.reply("334 VXNlcm5hbWU6")
                initial = (await self.line()).decode("ascii").strip()
            username = base64.b64decode(initial)
            await self.reply("334 UGFzc3dvcmQ6")
            password = base64.b64decode((await self.line()).strip())
            valid = username == USER.encode() and password == PASSWORD.encode()
        else:
            await self.reply("504 unsupported synthetic auth")
            return
        self.authenticated = valid
        self.sink.event(self.connection, "authentication", valid=valid, method=method.upper())
        await self.reply("235 synthetic authenticated" if valid else "535 synthetic rejected")

    async def data(self) -> bool:
        await self.reply("354 end with dot")
        lines = []
        while True:
            line = await self.line()
            if not line:
                return False
            if line == b".\r\n":
                break
            lines.append(line[1:] if line.startswith(b"..") else line)
        self.sink.messages += 1
        raw = b"".join(lines)
        name = f"message-{self.sink.messages:04d}.eml"
        (self.sink.output / name).write_bytes(raw)
        self.sink.event(
            self.connection,
            "message",
            path=name,
            sender=self.sender,
            recipients=self.recipients,
            bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            mode=self.sink.mode,
        )
        if self.sink.mode == "disconnect-data":
            return False
        await self.reply(
            "550 synthetic DATA rejected" if self.sink.mode == "reject-data" else "250 captured"
        )
        self.sender, self.recipients = "", []
        return True

    async def command(self, verb: str, argument: str) -> bool:
        if verb in {"EHLO", "HELO"}:
            await self.reply("250-synthetic.invalid\r\n250-AUTH PLAIN LOGIN\r\n250 8BITMIME")
        elif verb == "AUTH":
            await self.authenticate(argument)
        elif verb in {"MAIL", "RCPT"}:
            await self.envelope(verb, argument)
        elif verb == "DATA":
            return await self.data()
        elif verb in {"RSET", "NOOP"}:
            if verb == "RSET":
                self.sender, self.recipients = "", []
            await self.reply("250 OK")
        elif verb == "QUIT":
            await self.reply("221 synthetic goodbye")
            return False
        else:
            await self.reply("502 unsupported synthetic command")
        return True

    async def envelope(self, verb: str, argument: str) -> None:
        if not self.authenticated:
            await self.reply("530 authenticate first")
        elif verb == "MAIL" and self.sink.mode == "reject-mail":
            await self.reply("550 synthetic MAIL rejected")
        elif verb == "RCPT" and self.sink.mode == "reject-recipient":
            await self.reply("550 synthetic recipient rejected")
        else:
            if verb == "MAIL":
                self.sender, self.recipients = argument, []
            else:
                self.recipients.append(argument)
            await self.reply("250 envelope accepted")

    async def run(self) -> None:
        await self.reply("220 synthetic.invalid capture only")
        while line := await self.line():
            verb, _, argument = line.decode("utf-8", errors="replace").strip().partition(" ")
            # Keep synthetic credentials out of command events; AUTH outcomes are recorded separately.
            self.sink.event(
                self.connection,
                "command",
                verb=verb.upper(),
                argument="" if verb == "AUTH" else argument,
            )
            if not await self.command(verb.upper(), argument):
                break


async def serve(output: Path, port: int, mode: str) -> None:
    sink = Sink(output, mode)
    server = await asyncio.start_server(sink.handle, "127.0.0.1", port, limit=4 * 1024 * 1024)
    async with server:
        actual = server.sockets[0].getsockname()[1]
        ready = {"host": "127.0.0.1", "port": actual, "mode": mode, "pid": os.getpid()}
        (output / "ready.json").write_text(json.dumps(ready) + "\n", encoding="utf-8")
        print(json.dumps(ready), flush=True)
        await server.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=58108)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--mode",
        choices=["accept", "reject-mail", "reject-recipient", "reject-data", "disconnect-data"],
        default="accept",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT) or output.exists():
        raise ValueError("Use a new evidence directory inside this worktree")
    output.mkdir(parents=True)
    try:
        asyncio.run(serve(output, args.port, args.mode))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
