"""Append-only real original BSON Date/Code boundaries after independent review."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import httpx
from bson import Code, ObjectId, json_util
from bson.datetime_ms import DatetimeMS
from pymongo import MongoClient

from scripts.legacy_v3.launch import SOURCE_COMMIT, verify_source


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    exported = Path(".local/legacy-v3")
    build = Path(".local/v3-source-build-manifest.json")
    verify_source(exported, build)
    if args.output.exists():
        raise ValueError("Use a fresh append-only evidence directory")
    args.output.mkdir(parents=True)
    cases = [
        ("code", Code("review synthetic code")),
        ("empty-code", Code("")),
        ("date-year10000", DatetimeMS(253402300800000)),
        ("date-year0", DatetimeMS(-62167219200000)),
        ("date-year-minus1", DatetimeMS(-62198755200000)),
        ("date-js-max", DatetimeMS(8640000000000000)),
        ("date-js-min", DatetimeMS(-8640000000000000)),
        ("date-invalid-js", DatetimeMS(8640000000000001)),
        ("date-invalid-negative-js", DatetimeMS(-8640000000000001)),
    ]
    observations = []
    script = Path(__file__).with_suffix("").with_name("publish_bson_boundaries.cjs")
    with (
        MongoClient[dict[str, object]](
            "mongodb://127.0.0.1:57017/knowledge_hub_legacy_v3"
        ) as mongo,
        httpx.Client(base_url="http://127.0.0.1:3104", timeout=15) as http,
    ):
        for name, value in cases:
            created = http.post(
                "/documents", json={"title": "Isolated BSON review " + name, "content": "synthetic"}
            ).json()
            mongo.knowledge_hub_legacy_v3.document_content.update_one(
                {"_id": ObjectId(created["contentId"])}, {"$set": {"content": value}}
            )
            response = http.put(f"/documents/{created['id']}/publish")
            (args.output / f"{name}.response.bin").write_bytes(response.content)
            pipeline = subprocess.run(
                ["node", str(script), str(exported)],
                input=json.dumps({"id": created["id"]}).encode(),
                capture_output=True,
                check=True,
            )
            (args.output / f"{name}.reader.stdout.bin").write_bytes(pipeline.stdout)
            observations.append(
                {
                    "name": name,
                    "id": created["id"],
                    "inputEjson": json_util.dumps(
                        value, json_options=json_util.CANONICAL_JSON_OPTIONS
                    ),
                    "status": response.status_code,
                    "responseFile": f"{name}.response.bin",
                    "readerFile": f"{name}.reader.stdout.bin",
                }
            )
    (args.output / "cases.json").write_text(json.dumps(observations, indent=2) + "\n", "utf-8")
    files = {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(args.output.iterdir())
    }
    manifest = {
        "sourceCommit": SOURCE_COMMIT,
        "files": files,
        "scripts": {
            file.name: hashlib.sha256(file.read_bytes()).hexdigest()
            for file in (Path(__file__), script)
        },
        "buildManifestSha256": hashlib.sha256(build.read_bytes()).hexdigest(),
        "compiled": {
            name: hashlib.sha256((exported / name).read_bytes()).hexdigest()
            for name in (
                "dist/document/document.service.js",
                "dist/pipeline/pipeline.orchestrator.js",
            )
        },
        "boundary": "Real original HTTP and Mongo/PG loader/reindexOne; downstream adapters only record whether delete/chunk was reached. No original source or driver edits.",
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", "utf-8")
    print(json.dumps({"observations": len(observations), "output": str(args.output)}))


if __name__ == "__main__":
    main()
