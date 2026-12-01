"""Recapture stored synthetic recipes against the isolated fixed original; no deletes."""

import argparse
import hashlib
import json
import subprocess
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import httpx
import psycopg
from pymongo import MongoClient

from tests.support.v2_evidence import (
    HTTP_ROOT,
    SOURCE_SHA,
    build_request_body,
    integer,
    load_http_cases,
    load_json,
    object_dict,
    object_list,
    string,
)

ROOT = Path(__file__).resolve().parents[2]
DATABASE = "knowledge_hub_legacy_v2"
BASE_URL = "http://127.0.0.1:3102"
POSTGRES_DSN = f"postgresql://kh_test:local-contract-only@127.0.0.1:55432/{DATABASE}"
MONGO_URI = f"mongodb://127.0.0.1:57017/{DATABASE}"


def validate_targets(base_url: str, postgres_dsn: str, mongo_uri: str) -> None:
    """Restrict recapture writes to dedicated loopback resources, never production."""
    if base_url != BASE_URL:
        raise ValueError("HTTP target must be the dedicated loopback port 3102")
    for address, scheme, port in (
        (postgres_dsn, "postgresql", 55432),
        (mongo_uri, "mongodb", 57017),
    ):
        target = urlsplit(address)
        if (
            target.scheme,
            target.hostname,
            target.port,
            target.path,
            target.query,
            target.fragment,
        ) != (scheme, "127.0.0.1", port, "/" + DATABASE, "", ""):
            raise ValueError("Database target must be the dedicated loopback v2 database")


def verify_source(exported: Path) -> None:
    """Check fixed source/lock, the complete executed JS tree and original Node."""
    manifest = load_json(HTTP_ROOT / "manifest.json")
    source = object_dict(manifest["source_manifest"])
    if source["source_sha"] != SOURCE_SHA:
        raise ValueError("Wrong source SHA")
    for value in object_list(source["source_files"]):
        item = object_dict(value)
        path = exported / string(item["path"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"Original source mismatch: {path}")
    compiled = hashlib.sha256((exported / "dist/main.js").read_bytes()).hexdigest()
    if compiled != manifest["compiled_entry_sha256"]:
        raise ValueError("Compiled original entry mismatch")
    compiled_manifest = load_json(HTTP_ROOT.parent / "compiled-tree.json")
    verify_compiled_tree(exported, compiled_manifest)
    if compiled_manifest["node_version"] != manifest["node_version"]:
        raise ValueError("Original compiled tree Node version binding mismatch")
    parsers = load_json(HTTP_ROOT.parent / "parser/observations/manifest.json")
    for value in object_list(parsers["originalFiles"]):
        item = object_dict(value)
        path = exported / string(item["file"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"Original compiled parser/lock mismatch: {path}")
    node = subprocess.check_output(["node", "--version"], cwd=exported, text=True).strip()
    if node != manifest["node_version"]:
        raise ValueError("Original Node version mismatch")
    if (exported / ".env").exists():
        raise ValueError("Isolated source must not contain .env; use explicit launch environment")


def verify_compiled_tree(exported: Path, manifest: Mapping[str, object]) -> None:
    """Reject missing, extra or changed JavaScript from the independently rebuilt tree."""
    if manifest.get("source_sha") != SOURCE_SHA:
        raise ValueError("Original compiled tree source SHA mismatch")
    expected: dict[str, str] = {}
    for value in object_list(manifest.get("files")):
        item = object_dict(value)
        name = string(item.get("file"))
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or len(path.parts) < 2
            or path.parts[0] != "dist"
            or ".." in path.parts
            or "\\" in name
            or path.suffix != ".js"
            or name.casefold() in {key.casefold() for key in expected}
        ):
            raise ValueError("Invalid or duplicate original compiled tree path")
        expected[name] = string(item.get("sha256"))
    actual = {
        path.relative_to(exported).as_posix()
        for path in (exported / "dist").rglob("*")
        if path.is_file() and path.suffix.casefold() == ".js"
    }
    if not expected or actual != expected.keys():
        raise ValueError("Original compiled tree has missing or extra JavaScript modules")
    for name, digest in expected.items():
        if hashlib.sha256((exported / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Original compiled tree mismatch: {name}")


def dump(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, default=str)
        stream.write("\n")


def response_data(response: httpx.Response) -> dict[str, object]:
    return {
        "status": response.status_code,
        "headers": list(response.headers.multi_items()),
        "json": response.json(),
        "body_sha256": hashlib.sha256(response.content).hexdigest(),
    }


def capture(output: Path, exported: Path, base_url: str, postgres_dsn: str, mongo_uri: str) -> int:
    validate_targets(base_url, postgres_dsn, mongo_uri)
    verify_source(exported)
    cases = load_http_cases()
    output = output.resolve()
    if not output.is_relative_to(ROOT / ".local"):
        raise ValueError("Raw output must be a new directory inside this worktree .local")
    output.mkdir(exist_ok=False)
    (output / "inputs").mkdir()
    (output / "responses").mkdir()
    mongo: MongoClient[dict[str, object]] = MongoClient(mongo_uri, serverSelectionTimeoutMS=5000)
    try:
        with (
            psycopg.connect(postgres_dsn, autocommit=True) as pg,
            httpx.Client(base_url=base_url, timeout=45, trust_env=False) as http,
        ):
            if pg.execute("SELECT current_database()").fetchone() != (DATABASE,):
                raise ValueError("Connected to an unexpected SQL database")
            collection = mongo[DATABASE]["document_content"]

            def counts() -> dict[str, object]:
                row = pg.execute("SELECT count(*) FROM kh_document").fetchone()
                if row is None:
                    raise ValueError("Missing PostgreSQL count")
                count: object = row[0]
                return {"postgres": count, "mongo": collection.count_documents({})}

            health = http.get("/")
            if health.status_code != 200 or health.text != "Hello World!":
                raise ValueError("Original server readiness check failed")
            entries: list[dict[str, object]] = []
            for case in cases:
                name = string(case["name"])
                request = object_dict(case["request"])
                headers = object_dict(request["headers"])
                body = build_request_body(case)
                (output / "inputs" / (name + ".bin")).write_bytes(body)
                before = counts()
                response = http.request(
                    string(request["method"]),
                    string(request["path"]),
                    content=body,
                    headers={key: string(value) for key, value in headers.items()},
                )
                record: dict[str, object] = {
                    "name": name,
                    "kind": "observed",
                    "request": request,
                    "before_counts": before,
                    "response": response_data(response),
                }
                (output / "responses" / (name + ".bin")).write_bytes(response.content)
                if response.status_code == 201:
                    document_id = string(object_dict(response.json())["documentId"])
                    detail = http.get("/documents/" + document_id)
                    record["detail_response"] = response_data(detail)
                    (output / "responses" / (name + "-detail.bin")).write_bytes(detail.content)
                    row = pg.execute(
                        "SELECT to_jsonb(d)::text FROM kh_document d WHERE id = %s",
                        (int(document_id),),
                    ).fetchone()
                    record["postgres_row"] = json.loads(row[0]) if row else None
                    record["mongo_row"] = collection.find_one({"documentId": document_id})
                after = counts()
                record["after_counts"] = after
                record["count_delta"] = {
                    key: integer(after[key]) - integer(before[key]) for key in before
                }
                target = output / (name + ".json")
                dump(target, record)
                entries.append(
                    {
                        "name": name,
                        "file": target.name,
                        "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                    }
                )
            dump(
                output / "manifest.json",
                {
                    "source_sha": SOURCE_SHA,
                    "kind": "recaptured-original-http-and-storage",
                    "captured_at": datetime.now(UTC).isoformat(),
                    "base_url": base_url,
                    "database": DATABASE,
                    "rustfs_enabled": False,
                    "cases": entries,
                    "recipe_manifest_sha256": hashlib.sha256(
                        (HTTP_ROOT / "manifest.json").read_bytes()
                    ).hexdigest(),
                    "compiled_tree_manifest_sha256": hashlib.sha256(
                        (HTTP_ROOT.parent / "compiled-tree.json").read_bytes()
                    ).hexdigest(),
                },
            )
    finally:
        mongo.close()
    return len(cases)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--base-url", default=BASE_URL)
    parser.add_argument("--postgres-dsn", default=POSTGRES_DSN)
    parser.add_argument("--mongo-uri", default=MONGO_URI)
    args = parser.parse_args()
    count = capture(
        args.output, args.source_export, args.base_url, args.postgres_dsn, args.mongo_uri
    )
    print(f"Captured {count} original observations in {args.output}")


if __name__ == "__main__":
    main()
