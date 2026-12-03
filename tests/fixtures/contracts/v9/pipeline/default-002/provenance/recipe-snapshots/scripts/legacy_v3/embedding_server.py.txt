"""Loopback synthetic embedding HTTP provider, never a production model fallback."""

import argparse
import base64
import hashlib
import json
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


def synthetic_vector(text: str, dimensions: int) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return [(digest[index % len(digest)] + 1) / 256 for index in range(dimensions)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=58103)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    args.log.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            self._reply({"synthetic": True, "ready": True})

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            body = json.loads(raw)
            with lock, args.log.open("a", encoding="utf-8") as output:
                output.write(
                    json.dumps(
                        {"path": self.path, "headers": dict(self.headers), "body": body},
                        ensure_ascii=True,
                    )
                    + "\n"
                )
            texts = body["input"]
            if isinstance(texts, str):
                texts = [texts]
            if any("__KH_SYNTHETIC_EMBEDDING_ERROR__" in text for text in texts):
                self._reply(
                    {"error": {"message": "synthetic embedding failure", "type": "fixture_error"}},
                    status=400,
                )
                return
            dimensions = body.get("dimensions", 4)
            data = []
            for index, text in enumerate(texts):
                values = synthetic_vector(text, dimensions)
                encoded: str | list[float] = values
                if body.get("encoding_format") == "base64":
                    encoded = base64.b64encode(struct.pack(f"<{len(values)}f", *values)).decode(
                        "ascii"
                    )
                data.append({"object": "embedding", "index": index, "embedding": encoded})
            self._reply(
                {
                    "object": "list",
                    "data": data,
                    "model": body["model"],
                    "usage": {"prompt_tokens": 1, "total_tokens": 1},
                }
            )

        def _reply(self, body: object, *, status: int = 200) -> None:
            raw = json.dumps(body, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
