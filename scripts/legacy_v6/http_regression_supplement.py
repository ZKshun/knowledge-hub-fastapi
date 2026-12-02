"""Original v6 outcomes for handwritten historical DTO/transport assertions."""

import argparse
import hashlib
import json
from pathlib import Path

import httpx

from scripts.legacy_v6.http_capture import SOURCE, verify_source


def capture() -> dict[str, object]:
    manifest = verify_source()
    observations = []
    with httpx.Client(base_url="http://127.0.0.1:3109", trust_env=False, timeout=20) as client:
        created = client.post(
            "/documents", json={"title": "v6-http-regression-extra", "content": "synthetic"}
        )
        created.raise_for_status()
        document_id = created.json()["id"]
        cases: list[tuple[str, str, str, object]] = [
            (f"null-{field}", "PATCH", f"/documents/{document_id}", {field: None})
            for field in ("title", "content", "status", "isPublic")
        ]
        cases += [
            (
                f"create-{label}",
                "POST",
                "/documents",
                {"title": "T", "content": "B", "status": value},
            )
            for label, value in [
                ("whole-float", 1.0),
                ("boolean", True),
                ("enum-label", "Published"),
            ]
        ]
        cases += [
            (
                "patch-multi-field",
                "PATCH",
                "/documents/101",
                {
                    "updateBy": 2,
                    "title": 2,
                    "content": 2,
                    "status": 3,
                    "isPublic": 4,
                    "unexpected": 1,
                },
            )
        ]
        for name, method, path, body in cases:
            response = client.request(method, path, json=body)
            observations.append(
                {
                    "name": name,
                    "method": method,
                    "path": path,
                    "body": body,
                    "status": response.status_code,
                    "contentType": response.headers.get("content-type"),
                    "responseHex": response.content.hex(),
                }
            )
        raw = b"title=T&content=B&status=1"
        response = client.post(
            "/documents", content=raw, headers={"content-type": "application/x-www-form-urlencoded"}
        )
        observations.append(
            {
                "name": "form-status-string",
                "method": "POST",
                "path": "/documents",
                "bodyHex": raw.hex(),
                "status": response.status_code,
                "contentType": response.headers.get("content-type"),
                "responseHex": response.content.hex(),
            }
        )
    return {
        "sourceCommit": SOURCE,
        "sourceManifest": manifest,
        "recipeSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "createdResponseHex": created.content.hex(),
        "observations": observations,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    output = parser.parse_args().output
    if output.exists():
        raise ValueError("Use a new output destination")
    record = capture()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, ensure_ascii=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
