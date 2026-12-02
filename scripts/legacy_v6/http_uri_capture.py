"""Original URI-segment evidence for the new v6 routes, including error precedence."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import httpx

from scripts.legacy_v6.http_capture import SOURCE, verify_source

PATHS = [
    ("GET", "/documents/%72eviews/tasks", b""),
    ("GET", "/documents/reviews/%74asks", b""),
    ("GET", "/docu%6dents/reviews/tasks", b""),
    ("GET", "/documents/1/%72eviews/current", b""),
    ("GET", "/documents/1/reviews/%63urrent", b""),
    ("GET", "/documents/a%2Fb/reviews/current", b""),
    ("GET", "/documents/%25/reviews/current", b""),
    ("GET", "/documents/%ZZ/reviews/current", b""),
    ("GET", "/documents/%C3%28/reviews/current", b""),
    ("GET", "/documents/%2531/reviews/current", b""),
    ("POST", "/documents/reviews/tasks/%31/approve", b"{}"),
    ("POST", "/documents/reviews/tasks/a%2Fb/approve", b"{}"),
    ("POST", "/documents/reviews/tasks/%ZZ/approve", b'{"reviewComment":1}'),
    ("POST", "/documents/reviews/tasks/%ZZ/approve", b"{"),
    ("PUT", "/documents/reviews/tasks/%ZZ/approve", b"{}"),
    ("PUT", "/documents/a%2Fb/archive", b"{}"),
    ("PUT", "/documents/%ZZ/save-draft", b"{}"),
    ("PUT", "/documents/1/%61rchive", b"{}"),
]


async def capture() -> dict[str, object]:
    manifest = verify_source()
    observations = []
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:3107", trust_env=False, timeout=20
    ) as client:
        for index, (method, path, body) in enumerate(PATHS):
            response = await client.request(
                method, path, content=body, headers={"content-type": "application/json"}
            )
            observations.append(
                {
                    "name": f"uri-{index}",
                    "method": method,
                    "path": path,
                    "bodyHex": body.hex(),
                    "status": response.status_code,
                    "headers": dict(response.headers),
                    "responseHex": response.content.hex(),
                }
            )
    return {
        "sourceCommit": SOURCE,
        "sourceManifest": manifest,
        "recipeSha256": hashlib.sha256(
            await asyncio.to_thread(Path(__file__).read_bytes)
        ).hexdigest(),
        "observations": observations,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    if output.exists():
        raise ValueError("Use a new output destination")
    result = asyncio.run(capture())
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
