"""Record fixed-original publish HTTP and real PG/Mongo outcomes; never normalize raw data."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg
from bson import ObjectId, json_util
from psycopg import sql
from pymongo import MongoClient

from tests.support.v2_evidence import integer, load_json, object_dict, object_list, string
from tests.support.v3_publish_evidence import (
    BASE_URL,
    DATABASE,
    MONGO_URI,
    POSTGRES_DSN,
    SOURCE_SHA,
    validate_targets,
    verify_original_build,
)

ROOT = Path(__file__).resolve().parents[2]
RECIPES = ROOT / "tests/fixtures/contracts/v3/publish/cases.json"
FIXED_TIME = datetime(2024, 1, 2, 3, 4, 5, 678000, tzinfo=UTC)


def dump(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json_util.dumps(value, indent=2, ensure_ascii=True))
        stream.write("\n")


def source_binding(exported: Path, reference: Path, build_manifest: Path) -> dict[str, object]:
    if (exported / ".env").exists():
        raise ValueError("Original export must not contain .env")
    manifest = load_json(build_manifest)
    verify_original_build(exported, manifest)
    git = ["git", "-c", f"safe.directory={reference.resolve().as_posix()}", "-C", str(reference)]
    names = subprocess.check_output(
        [*git, "ls-tree", "-r", "--name-only", SOURCE_SHA], text=True
    ).splitlines()
    selected = [
        name
        for name in names
        if name.endswith(".ts")
        and name.startswith("src/")
        or name
        in {
            "package.json",
            "pnpm-lock.yaml",
            "tsconfig.json",
            "tsconfig.build.json",
            "nest-cli.json",
        }
    ]
    source_files = {}
    for name in selected:
        fixed = subprocess.check_output([*git, "show", f"{SOURCE_SHA}:{name}"])
        actual = (exported / name).read_bytes()
        if actual.replace(b"\r\n", b"\n") != fixed:
            raise ValueError(f"Fixed original source mismatch: {name}")
        source_files[name] = {
            "exported_sha256": hashlib.sha256(actual).hexdigest(),
            "git_blob_sha256": hashlib.sha256(fixed).hexdigest(),
            "derivation": "identity"
            if actual == fixed
            else "git archive CRLF; CRLF-to-LF equals Git blob",
        }
    compiled = {
        file.relative_to(exported).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted((exported / "dist").rglob("*.js"))
    }
    if "dist/main.js" not in compiled or "dist/pipeline/pipeline.orchestrator.js" not in compiled:
        raise ValueError("Original dist tree is incomplete")
    node = subprocess.check_output(["node", "--version"], text=True).strip()
    if node != "v" + string(manifest["node"]):
        raise ValueError("Original Node version differs from recorded build")
    return {
        "source_sha": SOURCE_SHA,
        "node_version": node,
        "source_files": source_files,
        "compiled_files": compiled,
    }


def seed_case(pg: Any, collection: Any, case: dict[str, object]) -> tuple[str, ObjectId]:
    seed = object_dict(case["seed"])
    document_id = str(8_000_000_000_000_000_000 + secrets.randbelow(100_000_000_000_000_000))
    mongo_id = ObjectId()
    content = seed.get("content", "# Synthetic publish\n\nOnly anonymous fixture text.")
    mongo: dict[str, object] = {
        "_id": mongo_id,
        "documentId": document_id,
        "content": content,
        "deleted": seed.get("mongo_deleted", False),
    }
    if not seed.get("minimal_mongo"):
        mongo.update(
            contentLength=51,
            contentSummary="synthetic summary",
            version=7,
            createdAt=FIXED_TIME,
            updatedAt=FIXED_TIME,
        )
    if seed.get("omit_content"):
        mongo.pop("content")
    if not seed.get("mongo_absent"):
        collection.insert_one(mongo)
    if not seed.get("postgres_absent"):
        pg.execute(
            """INSERT INTO kh_document
            (id,title,content_id,summary,category_id,team_id,author_id,cover_image,tags,status,
             remark,view_count,like_count,comment_count,favourite_count,word_count,publish_time,
             is_public,created_at,updated_at,create_by,update_by,deleted)
            VALUES (%s,%s,%s,%s,101,202,303,%s,%s,%s,%s,11,12,13,14,15,%s,true,%s,%s,404,505,%s)""",
            (
                int(document_id),
                "Synthetic " + string(case["name"]),
                f"{seed['content_id']}-{document_id}" if "content_id" in seed else str(mongo_id),
                "synthetic summary",
                "https://example.invalid/cover",
                "synthetic,v3",
                seed.get("status", 0),
                "synthetic-only",
                FIXED_TIME,
                FIXED_TIME,
                FIXED_TIME,
                seed.get("deleted", False),
            ),
        )
    return document_id, mongo_id


def snapshot(pg: Any, collection: Any, document_id: str, mongo_id: ObjectId) -> dict[str, object]:
    row = pg.execute(
        "SELECT to_jsonb(d)::text FROM kh_document d WHERE id=%s", (int(document_id),)
    ).fetchone()
    return {
        "postgres": json.loads(row[0]) if row else None,
        "mongo": collection.find_one({"_id": mongo_id}),
    }


def reject_update(pg: Any, document_id: str, name: str, *, remove: bool) -> None:
    identifier = sql.Identifier(name)
    if remove:
        pg.execute(sql.SQL("DROP TRIGGER {} ON kh_document").format(identifier))
        pg.execute(sql.SQL("DROP FUNCTION {}()").format(identifier))
    else:
        pg.execute(
            sql.SQL("""CREATE FUNCTION {}() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'synthetic-publish-update-failure'; END $$""").format(identifier)
        )
        pg.execute(
            sql.SQL("""CREATE TRIGGER {} BEFORE UPDATE ON kh_document FOR EACH ROW
        WHEN (OLD.id = {}) EXECUTE FUNCTION {}()""").format(
                identifier, sql.Literal(int(document_id)), identifier
            )
        )


def capture(output: Path, exported: Path, reference: Path, build_manifest: Path, mode: str) -> int:
    validate_targets(BASE_URL, POSTGRES_DSN, MONGO_URI)
    provenance = source_binding(exported, reference, build_manifest)
    recipes = load_json(RECIPES)
    if recipes.get("source_sha") != SOURCE_SHA:
        raise ValueError("Wrong recipe source")
    output = output.resolve()
    if not output.is_relative_to(ROOT / ".local"):
        raise ValueError("Raw capture output must be a new .local directory")
    output.mkdir(exist_ok=False)
    dump(output / "source.json", provenance)
    (output / "source-build.json").write_bytes(build_manifest.read_bytes())
    cases = [object_dict(value) for value in object_list(recipes["cases"])]
    with (
        psycopg.connect(POSTGRES_DSN, autocommit=True) as pg,
        MongoClient[dict[str, object]](MONGO_URI, serverSelectionTimeoutMS=5000) as mongo,
        httpx.Client(base_url=BASE_URL, trust_env=False, timeout=25) as http,
    ):
        if pg.execute("SELECT current_database()").fetchone() != (DATABASE,):
            raise ValueError("Unexpected SQL database")
        response = http.get("/")
        if response.status_code != 200 or response.text != "Hello World!":
            raise ValueError("Original HTTP is not ready")
        collection = mongo[DATABASE]["document_content"]
        seeded = [(case, *seed_case(pg, collection, case)) for case in cases]
        queries = [{"name": case["name"], "ids": [document_id]} for case, document_id, _ in seeded]
        queries.append(
            {"name": "duplicates-and-missing", "ids": [seeded[0][1], seeded[6][1], seeded[0][1]]}
        )
        queries.append({"name": "invalid-id-after-valid", "ids": [seeded[0][1], "not-a-number"]})
        reader = subprocess.run(
            ["node", str(ROOT / "scripts/legacy_v3/publish_reader.cjs"), str(exported)],
            input=json.dumps(
                {"postgres": POSTGRES_DSN, "mongo": MONGO_URI, "queries": queries}
            ).encode(),
            capture_output=True,
            check=False,
            timeout=90,
            env={**os.environ, "TZ": "UTC"},
        )
        (output / "reader.stdout.bin").write_bytes(reader.stdout)
        (output / "reader.stderr.bin").write_bytes(reader.stderr)
        if reader.returncode:
            raise RuntimeError("Original reader failed; inspect unmodified stderr artifact")
        entries = []
        for case, document_id, mongo_id in seeded:
            name = string(case["name"])
            trigger = "kh_v3_publish_probe_" + uuid4().hex
            rejecting = bool(object_dict(case["seed"]).get("reject_update"))
            if rejecting:
                reject_update(pg, document_id, trigger, remove=False)
            try:
                for attempt in range(integer(case.get("repeat", 1))):
                    label = f"{name}-{attempt + 1}"
                    path = string(case.get("path", "/documents/{id}/publish")).replace(
                        "{id}", document_id
                    )
                    body = string(case.get("body_utf8", "")).encode("utf-8")
                    headers = {
                        key: string(value)
                        for key, value in object_dict(case.get("headers", {})).items()
                    }
                    before = snapshot(pg, collection, document_id, mongo_id)
                    started = datetime.now(UTC).isoformat()
                    response = http.request(
                        string(case.get("method", "PUT")), path, content=body, headers=headers
                    )
                    ended = datetime.now(UTC).isoformat()
                    (output / f"{label}.request.bin").write_bytes(body)
                    (output / f"{label}.response.bin").write_bytes(response.content)
                    record = {
                        "kind": "observed-original-publish",
                        "name": name,
                        "attempt": attempt + 1,
                        "document_id": document_id,
                        "mongo_id": mongo_id,
                        "recipe": case,
                        "request": {
                            "method": response.request.method,
                            "path": path,
                            "headers": list(response.request.headers.multi_items()),
                        },
                        "started_at": started,
                        "ended_at": ended,
                        "response": {
                            "status": response.status_code,
                            "headers": list(response.headers.multi_items()),
                        },
                        "before": before,
                        "after": snapshot(pg, collection, document_id, mongo_id),
                    }
                    dump(output / f"{label}.json", record)
                    entries.append(label)
            finally:
                if rejecting:
                    reject_update(pg, document_id, trigger, remove=True)
    files = {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(output.iterdir())
        if file.is_file()
    }
    dump(
        output / "manifest.json",
        {
            "source_sha": SOURCE_SHA,
            "kind": "observed-original-http-and-storage",
            "mode": mode,
            "base_url": BASE_URL,
            "database": DATABASE,
            "reader_environment": {"TZ": "UTC"},
            "cases": entries,
            "recipe_sha256": hashlib.sha256(RECIPES.read_bytes()).hexdigest(),
            "recorder_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "reader_sha256": hashlib.sha256(
                (ROOT / "scripts/legacy_v3/publish_reader.cjs").read_bytes()
            ).hexdigest(),
            "files": files,
        },
    )
    return len(entries)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--reference-repository", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--build-manifest", required=True, type=Path)
    parser.add_argument(
        "--mode", required=True, help="Verified original launch mode, e.g. mq-disabled"
    )
    args = parser.parse_args()
    print(
        f"Captured {capture(args.output, args.source_export.resolve(), args.reference_repository, args.build_manifest, args.mode)} observations"
    )


if __name__ == "__main__":
    main()
