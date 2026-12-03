"""Fixed loopback model fixtures with actual request and response byte evidence."""

import argparse
import base64
import hashlib
import json
import os
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from scripts.legacy_v3.embedding_server import synthetic_vector
from scripts.legacy_v5.chat_server import synthetic_response
from scripts.legacy_v9.http_evidence import file_binding, write_json

PORTS = {"embedding": 58113, "chat": 58114}


def result(kind: str, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    if kind == "chat":
        return (
            synthetic_response(body)
            if path == "/v1/chat/completions"
            else (404, {"error": {"message": "synthetic route missing"}})
        )
    texts = body["input"]
    if isinstance(texts, str):
        texts = [texts]
    if any("__KH_SYNTHETIC_EMBEDDING_ERROR__" in text for text in texts):
        return 400, {"error": {"message": "synthetic embedding failure", "type": "fixture_error"}}
    dimensions = body.get("dimensions", 4)
    data = []
    for index, text in enumerate(texts):
        values = synthetic_vector(text, dimensions)
        encoded: str | list[float] = values
        if body.get("encoding_format") == "base64":
            encoded = base64.b64encode(struct.pack(f"<{len(values)}f", *values)).decode("ascii")
        data.append({"object": "embedding", "index": index, "embedding": encoded})
    return 200, {
        "object": "list",
        "data": data,
        "model": body["model"],
        "usage": {"prompt_tokens": 1, "total_tokens": 1},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=PORTS, required=True)
    parser.add_argument("--port", type=int)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--ready", type=Path, required=True)
    args = parser.parse_args()
    port = PORTS[args.kind] if args.port is None else args.port
    if not 0 <= port <= 65535:
        raise ValueError("Expected a loopback TCP port; zero requests an ephemeral port")
    if args.log.exists() or args.ready.exists():
        raise ValueError("Synthetic provider output must be new")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    args.ready.parent.mkdir(parents=True, exist_ok=True)
    args.log.touch(exist_ok=False)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            self.reply(
                200, {"synthetic": True, "ready": True, "kind": args.kind, "pid": os.getpid()}
            )

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            body = json.loads(raw)
            status, response = result(args.kind, self.path, body)
            response_raw = json.dumps(
                response, ensure_ascii=args.kind == "embedding", separators=(",", ":")
            ).encode()
            record = {
                "path": self.path,
                "headers": dict(self.headers),
                "body": body,
                "bodyBase64": base64.b64encode(raw).decode(),
                "bodySha256": hashlib.sha256(raw).hexdigest(),
                "responseStatus": status,
                "response": response,
                "responseBase64": base64.b64encode(response_raw).decode(),
                "responseSha256": hashlib.sha256(response_raw).hexdigest(),
            }
            with lock, args.log.open("a", encoding="utf-8", newline="\n") as output:
                output.write(json.dumps(record, ensure_ascii=True) + "\n")
                output.flush()
            self.reply_raw(status, response_raw)

        def reply(self, status: int, body: dict[str, Any]) -> None:
            self.reply_raw(status, json.dumps(body, separators=(",", ":")).encode())

        def reply_raw(self, status: int, raw: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    root = Path(__file__).resolve().parents[2]
    write_json(
        args.ready,
        {
            "host": "127.0.0.1",
            "port": server.server_port,
            "kind": args.kind,
            "pid": os.getpid(),
            "log": str(args.log.resolve()),
            "recipes": {
                name: file_binding(root / name)
                for name in (
                    "scripts/legacy_v9/pipeline_model_server.py",
                    "scripts/legacy_v9/http_evidence.py",
                    "scripts/legacy_v3/embedding_server.py",
                    "scripts/legacy_v5/chat_server.py",
                )
            },
        },
    )
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
