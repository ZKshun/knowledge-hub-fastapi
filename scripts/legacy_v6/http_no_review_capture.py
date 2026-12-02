"""Original HTTP evidence with DOCUMENT_REQUIRE_APPROVAL exactly 'false'."""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import httpx

from scripts.legacy_v6.http_capture import SOURCE, verify_source
from scripts.legacy_v6.http_cases import request


async def capture() -> dict[str, object]:
    manifest = verify_source()
    doc = "/documents/{doc}"
    cases = [
        request("count-before", "GET", "/documents/reviews/tasks/pending-count"),
        request(
            "create-published",
            "POST",
            "/documents",
            {"title": "v6-http-no-review", "content": "synthetic", "status": 1},
            bind=(("doc", "id"), ("content", "contentId")),
        ),
        request("detail-published", "GET", doc),
        request("publish-published", "PUT", doc + "/publish"),
        request("current-after-publish", "GET", doc + "/reviews/current"),
        request("patch-published", "PATCH", doc, {"content": "changed"}),
        request("explicit-submit", "POST", doc + "/reviews/submit"),
        request("publish-pending", "PUT", doc + "/publish"),
        request("current", "GET", doc + "/reviews/current", bind=(("review", "id"),)),
        request(
            "approve",
            "POST",
            "/documents/reviews/tasks/{review}/approve",
            {"reviewerId": "000001", "reviewerName": "", "reviewComment": None},
        ),
        request("history", "GET", doc + "/reviews/history"),
        request("archive", "PUT", doc + "/archive"),
        request("publish-archived", "PUT", doc + "/publish"),
        request("save-draft", "PUT", doc + "/save-draft"),
        request("publish-draft", "PUT", doc + "/publish"),
        request("delete-published", "DELETE", doc),
        request("deleted-history", "GET", doc + "/reviews/history"),
        request("count-after", "GET", "/documents/reviews/tasks/pending-count"),
    ]
    bindings: dict[str, str] = {}
    observations = []
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:3108", trust_env=False, timeout=20
    ) as client:
        for case in cases:
            path = case.path.format_map(bindings)
            response = await client.request(
                case.method,
                path,
                content=bytes.fromhex(case.body_hex),
                headers={"content-type": case.content_type} if case.content_type else {},
            )
            if case.bind and response.status_code < 300:
                for name, key in case.bind:
                    bindings[name] = response.json()[key]
            observations.append(
                {
                    "case": case.record(),
                    "path": path,
                    "response": {
                        "status": response.status_code,
                        "headers": dict(response.headers),
                        "bodyHex": response.content.hex(),
                        "sha256": hashlib.sha256(response.content).hexdigest(),
                    },
                }
            )
    return {
        "sourceCommit": SOURCE,
        "sourceManifest": manifest,
        "requireApproval": "false",
        "bindings": bindings,
        "observations": observations,
        "recipeSha256": hashlib.sha256(
            await asyncio.to_thread(Path(__file__).read_bytes)
        ).hexdigest(),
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
