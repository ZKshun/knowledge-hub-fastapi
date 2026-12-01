"""Observe fixed original loader with JSON ID values without adding a schema."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
from pathlib import Path

import psycopg
from pymongo import MongoClient

from scripts.legacy_v3.publish_capture import ROOT, dump, seed_case, snapshot, source_binding
from tests.support.v3_publish_evidence import DATABASE, MONGO_URI, POSTGRES_DSN, SOURCE_SHA


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--reference-repository", required=True, type=Path)
    parser.add_argument("--build-manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    exported = args.source_export.resolve()
    binding = source_binding(exported, args.reference_repository, args.build_manifest)
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / ".local"):
        raise ValueError("Output must be a new .local directory")
    output.mkdir(exist_ok=False)
    dump(output / "source.json", binding)
    (output / "source-build.json").write_bytes(args.build_manifest.read_bytes())
    with (
        psycopg.connect(POSTGRES_DSN, autocommit=True) as pg,
        MongoClient[dict[str, object]](MONGO_URI) as mongo,
    ):
        assert pg.execute("SELECT current_database()").fetchone() == (DATABASE,)
        collection = mongo[DATABASE]["document_content"]
        recipe: dict[str, object] = {"name": "reader-safe-numeric-id", "seed": {"status": 0}}
        previous, mongo_id = seed_case(pg, collection, recipe)
        numeric = 1_000_000_000 + secrets.randbelow(1_000_000_000)
        pg.execute("UPDATE kh_document SET id=%s WHERE id=%s", (numeric, int(previous)))
        collection.update_one({"_id": mongo_id}, {"$set": {"documentId": str(numeric)}})
        before = snapshot(pg, collection, str(numeric), mongo_id)
        queries = [
            {"name": "numeric", "ids": [numeric]},
            {"name": "numeric-whole-float", "ids": [float(numeric)]},
            {"name": "numeric-fraction", "ids": [numeric + 0.5]},
            {"name": "null", "ids": [None]},
            {"name": "false", "ids": [False]},
            {"name": "true", "ids": [True]},
            {"name": "empty-object", "ids": [{}]},
            {"name": "object-id", "ids": [{"id": str(numeric)}]},
            {"name": "empty-list", "ids": [[]]},
            {"name": "numeric-list", "ids": [[numeric]]},
        ]
        dump(output / "queries.json", queries)
        result = subprocess.run(
            ["node", str(ROOT / "scripts/legacy_v3/publish_reader.cjs"), str(exported)],
            input=json.dumps(
                {"postgres": POSTGRES_DSN, "mongo": MONGO_URI, "queries": queries}
            ).encode(),
            capture_output=True,
            check=False,
            timeout=90,
            env={**os.environ, "TZ": "UTC"},
        )
        (output / "reader.stdout.bin").write_bytes(result.stdout)
        (output / "reader.stderr.bin").write_bytes(result.stderr)
        if result.returncode:
            raise RuntimeError("Original reader probe failed; see raw stderr")
        observed = json.loads(result.stdout)
        ids = dict.fromkeys(
            doc["id"] for item in observed["results"] if item["ok"] for doc in item["value"]
        )
        records = []
        for identifier in ids:
            row = pg.execute(
                "SELECT content_id FROM kh_document WHERE id=%s", (int(identifier),)
            ).fetchone()
            assert row is not None
            from bson import ObjectId

            records.append(
                {
                    "document_id": identifier,
                    "mongo_id": ObjectId(row[0]),
                    "recipe": {"seed": {}},
                    "before": snapshot(pg, collection, identifier, ObjectId(row[0])),
                }
            )
        dump(output / "records.json", records)
        dump(
            output / "seed.json",
            {"before": before, "after": snapshot(pg, collection, str(numeric), mongo_id)},
        )
    dump(
        output / "manifest.json",
        {
            "source_sha": SOURCE_SHA,
            "kind": "observed-original-reader-json-id-values",
            "environment": {"TZ": "UTC"},
            "database": DATABASE,
            "recipes": {
                name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                for name in (
                    "scripts/legacy_v3/publish_reader.cjs",
                    "scripts/legacy_v3/publish_reader_ids_capture.py",
                    "scripts/legacy_v3/publish_capture.py",
                    "tests/support/v3_publish_evidence.py",
                )
            },
            "files": {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(output.iterdir())
            },
        },
    )
    print("Captured 10 original JSON ID queries")


if __name__ == "__main__":
    main()
