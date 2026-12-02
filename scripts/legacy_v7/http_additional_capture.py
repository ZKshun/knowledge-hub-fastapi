"""Bounded original HTTP actor/upload probes after the frozen default sequence."""

import argparse
import hashlib
import http.client
import json
from pathlib import Path
from typing import Any

import psycopg
from pymongo import MongoClient

from scripts.legacy_v7.http_cases import PASSWORD, HttpCase, request
from scripts.legacy_v7.http_support import send, snapshot, update_bindings
from scripts.legacy_v7.launch import (
    DATABASES,
    PG_ADMIN,
    ROOT,
    SOURCE_COMMIT,
    digest,
    prepare_databases,
    verify_source,
)

BOUNDARY = "synthetic-v7-upload-boundary"
CONTENT = b"Synthetic v7 actor upload.\n"


def multipart(size: int, fields: dict[str, str]) -> bytes:
    start = b""
    for name, value in fields.items():
        start += f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    start += f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="synthetic-v7.txt"\r\nContent-Type: text/plain\r\n\r\n'.encode()
    data = CONTENT if size == len(CONTENT) else b"x" * size
    return start + data + f"\r\n--{BOUNDARY}--\r\n".encode()


def cases() -> list[HttpCase]:
    result = [
        request(
            f"additional-login-{actor}",
            "POST",
            "/auth/login",
            {"username": f"v7-http-{actor}", "password": PASSWORD},
            bind=((actor + "_access", "accessToken"), (actor + "_refresh", "refreshToken")),
        )
        for actor in ("user", "reviewer")
    ]
    for name, fields in (
        ("missing", {}),
        ("null", {"authorId": None, "createBy": None}),
        ("explicit", {"authorId": "9007199254741399", "createBy": "9007199254741399"}),
        ("empty", {"authorId": "", "createBy": ""}),
    ):
        result.append(
            request(
                "additional-create-" + name,
                "POST",
                "/documents",
                {
                    "title": "Synthetic HTTP actor " + name,
                    "content": "Synthetic actor body",
                    **fields,
                },
                actor="user",
                bind=(("additional_document", "id"),) if name == "explicit" else (),
            )
        )
    for name, fields in (
        ("missing", {}),
        ("null", {"updateBy": None}),
        ("explicit", {"updateBy": "9007199254741399"}),
        ("empty", {"updateBy": ""}),
    ):
        result.append(
            request(
                "additional-patch-" + name,
                "PATCH",
                "/documents/{additional_document}",
                {"summary": "Synthetic " + name, **fields},
                actor="user",
            )
        )
    for name, fields in (
        ("missing", {}),
        ("explicit", {"authorId": "9007199254741399", "createBy": "9007199254741399"}),
    ):
        result.append(
            HttpCase(
                "additional-upload-" + name,
                "POST",
                "/documents/upload/parse",
                multipart(len(CONTENT), fields).hex(),
                "multipart/form-data; boundary=" + BOUNDARY,
                "Bearer {user_access}",
            )
        )
    for name, authorization in (("anonymous", None), ("authenticated", "Bearer {user_access}")):
        result.append(
            HttpCase(
                "additional-oversize-" + name,
                "POST",
                "/documents/upload/parse",
                "",
                "multipart/form-data; boundary=" + BOUNDARY,
                authorization,
            )
        )
    return result


def send_oversize(
    port: int, case: HttpCase, bindings: dict[str, str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    body = multipart(50 * 1024 * 1024 + 1, {})
    headers = [
        ("Content-Type", str(case.content_type)),
        ("Content-Length", str(len(body))),
        ("Connection", "close"),
    ]
    if case.authorization:
        headers.append(("Authorization", "Bearer " + bindings["user_access"]))
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        connection.putrequest(case.method, case.path, skip_accept_encoding=True)
        for name, value in headers:
            connection.putheader(name, value)
        # An anonymous incomplete multipart body must not be consumed before JWT.
        connection.endheaders(body if case.authorization else None)
        response = connection.getresponse()
        raw = response.read()
        observed = {
            "status": response.status,
            "headers": response.getheaders(),
            "bodyHex": raw.hex(),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    finally:
        connection.close()
    return {
        "method": case.method,
        "path": case.path,
        "headers": headers,
        "bodySize": len(body),
        "bodySha256": hashlib.sha256(body).hexdigest(),
        "bodySent": bool(case.authorization),
    }, observed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    exported = ROOT / ".local/legacy-v7"
    source = ROOT / ".local/v7-source-build-manifest.json"
    verify_source(exported, source)
    prepare_databases(exported, "default", initialize=False)
    if args.output.exists():
        raise ValueError("Use a new evidence destination")
    prior_path = ROOT / "tests/fixtures/contracts/v7/http/default.json"
    prior = json.loads(prior_path.read_text(encoding="utf-8"))
    bindings = dict(prior["bindings"])
    port, database, _, _ = DATABASES["default"]
    observations: list[dict[str, Any]] = []
    snapshots: dict[str, dict[str, object]] = {}

    def store(value: dict[str, object]) -> str:
        key = hashlib.sha256(
            json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode()
        ).hexdigest()
        snapshots[key] = value
        return key

    args.output.mkdir(parents=True)
    with (
        psycopg.connect(PG_ADMIN.rsplit("/", 1)[0] + "/" + database, autocommit=True) as pg,
        MongoClient[dict[str, object]](
            f"mongodb://127.0.0.1:57017/{database}?appName=kh-v7-http-capture",
            serverSelectionTimeoutMS=5000,
        ) as mongo,
        (args.output / "raw.jsonl").open("x", encoding="utf-8") as stream,
    ):
        initial = snapshot(pg, mongo[database])
        assert initial == prior["snapshots"][prior["observations"][-1]["afterState"]], (
            "Original data changed after prior capture; refuse continuation"
        )
        for case in cases():
            before = store(snapshot(pg, mongo[database]))
            record = case.record()
            if case.name.startswith("additional-oversize-"):
                actual, response = send_oversize(port, case, bindings)
                record["body_recipe"] = {
                    "fileSize": 50 * 1024 * 1024 + 1,
                    "fields": {},
                    "headersOnly": case.authorization is None,
                }
            else:
                actual, response = send(port, case, bindings)
            row = {
                "case": record,
                "request": actual,
                "response": response,
                "beforeState": before,
                "afterState": store(snapshot(pg, mongo[database])),
            }
            observations.append(row)
            stream.write(json.dumps(row, ensure_ascii=True) + "\n")
            stream.flush()
            update_bindings(case, response, bindings)
    (args.output / "observed.json").write_text(
        json.dumps(
            {
                "sourceCommit": SOURCE_COMMIT,
                "kind": "original-v7-real-http-actor-and-upload-continuation",
                "priorSha256": digest(prior_path),
                "observations": observations,
                "snapshots": snapshots,
            },
            ensure_ascii=True,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    recipes = [
        Path(__file__),
        Path(__file__).with_name("http_cases.py"),
        Path(__file__).with_name("http_support.py"),
        Path(__file__).with_name("launch.py"),
    ]
    manifest = {
        "sourceCommit": SOURCE_COMMIT,
        "sourceManifestSha256": digest(source),
        "priorSha256": digest(prior_path),
        "recipes": {path.relative_to(ROOT).as_posix(): digest(path) for path in recipes},
        "outputs": {path.name: digest(path) for path in args.output.iterdir()},
    }
    (args.output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "observations": len(observations),
                "statuses": [row["response"]["status"] for row in observations],
            }
        )
    )


if __name__ == "__main__":
    main()
