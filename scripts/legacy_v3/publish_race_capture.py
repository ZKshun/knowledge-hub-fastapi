"""Record original publish with a complete concurrent original PATCH/DELETE after its first read."""

import argparse
import hashlib
import json
import os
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
        for action in ("patch", "delete"):
            recipe: dict[str, object] = {"name": "publish-race-" + action, "seed": {"status": 0}}
            identifier, mongo_id = seed_case(pg, collection, recipe)
            before = snapshot(pg, collection, identifier, mongo_id)
            result = subprocess.run(
                ["node", str(ROOT / "scripts/legacy_v3/publish_race.cjs"), str(exported)],
                input=json.dumps(
                    {
                        "postgres": POSTGRES_DSN,
                        "mongo": MONGO_URI,
                        "id": identifier,
                        "action": action,
                    }
                ).encode(),
                capture_output=True,
                check=False,
                timeout=90,
                env={**os.environ, "TZ": "UTC"},
            )
            (output / f"{action}.stdout.bin").write_bytes(result.stdout)
            (output / f"{action}.stderr.bin").write_bytes(result.stderr)
            if result.returncode:
                raise RuntimeError("Original race probe failed; see raw stderr")
            dump(
                output / f"{action}.json",
                {
                    "recipe": recipe,
                    "document_id": identifier,
                    "mongo_id": mongo_id,
                    "before": before,
                    "after": snapshot(pg, collection, identifier, mongo_id),
                },
            )
    dump(
        output / "manifest.json",
        {
            "source_sha": SOURCE_SHA,
            "kind": "observed-original-service-interleaving",
            "environment": {"TZ": "UTC"},
            "database": DATABASE,
            "recipes": {
                name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                for name in (
                    "scripts/legacy_v3/publish_race.cjs",
                    "scripts/legacy_v3/publish_race_capture.py",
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
    print("Captured 2 original interleavings")


if __name__ == "__main__":
    main()
