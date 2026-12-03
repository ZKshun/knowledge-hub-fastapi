"""Deterministic loopback chat responses for source comparison, never a model fallback."""

import argparse
import base64
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

FAILURE_MARKER = "__KH_SYNTHETIC_KG_ERROR__"


def synthetic_response(request: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    content = request["messages"][-1]["content"]
    if FAILURE_MARKER in content:
        return 400, {"error": {"message": "synthetic KG failure", "type": "fixture_error"}}
    extracted = {
        "entities": [
            {
                "name": "合成制度",
                "type": "POLICY",
                "description": "固定测试制度",
                "aliases": ["Fixture Policy"],
            },
            {"name": "合成流程", "type": "PROCESS", "description": "固定测试流程", "aliases": []},
        ],
        "relations": [
            {"source": "合成制度", "target": "合成流程", "relation": "REQUIRES", "weight": 0.75}
        ],
    }
    return 200, {
        "id": "chatcmpl-synthetic-v5",
        "object": "chat.completion",
        "created": 1700000000,
        "model": request["model"],
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": json.dumps(extracted, ensure_ascii=False),
                    "refusal": None,
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=58104)
    parser.add_argument("--log", type=Path, required=True)
    args = parser.parse_args()
    args.log.parent.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            self._reply(200, {"synthetic": True, "ready": True})

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            body = json.loads(raw)
            status, result = (
                synthetic_response(body)
                if self.path == "/v1/chat/completions"
                else (404, {"error": {"message": "synthetic route missing"}})
            )
            with lock, args.log.open("a", encoding="utf-8") as output:
                output.write(
                    json.dumps(
                        {
                            "path": self.path,
                            "headers": dict(self.headers),
                            "body": body,
                            "bodyBase64": base64.b64encode(raw).decode(),
                            "bodySha256": hashlib.sha256(raw).hexdigest(),
                            "responseStatus": status,
                            "response": result,
                        },
                        ensure_ascii=True,
                    )
                    + "\n"
                )
            self._reply(status, result)

        def _reply(self, status: int, body: object) -> None:
            raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
