"""Capture original HTTP plus real PG/Mongo state in the dedicated v7 databases."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from pymongo import MongoClient

from scripts.legacy_v7.http_cases import cases
from scripts.legacy_v7.http_support import (
    run_sql,
    send,
    snapshot,
    synthetic_tokens,
    update_bindings,
)
from scripts.legacy_v7.launch import (
    DATABASES,
    PG_ADMIN,
    ROOT,
    SOURCE_COMMIT,
    digest,
    prepare_databases,
    verify_source,
)


def capture(mode: str, output: Path) -> None:
    exported = ROOT / ".local/legacy-v7"
    manifest_path = ROOT / ".local/v7-source-build-manifest.json"
    verify_source(exported, manifest_path)
    if output.exists():
        raise ValueError("Capture destination exists; never overwrite original evidence")
    prepare_databases(exported, mode, initialize=False)
    port, database, _, _ = DATABASES[mode]
    dsn = PG_ADMIN.rsplit("/", 1)[0] + "/" + database
    bindings: dict[str, str] = {}
    snapshots: dict[str, dict[str, object]] = {}
    observations: list[dict[str, object]] = []
    input_tokens: dict[str, object] = {}
    output.mkdir(parents=True)

    def store_state(value: dict[str, object]) -> str:
        raw = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode()
        key = hashlib.sha256(raw).hexdigest()
        snapshots[key] = value
        return key

    with (
        psycopg.connect(dsn, autocommit=True) as pg,
        MongoClient[dict[str, object]](
            f"mongodb://127.0.0.1:57017/{database}?appName=kh-v7-http-capture",
            serverSelectionTimeoutMS=5000,
        ) as mongo,
        (output / "raw.jsonl").open("x", encoding="utf-8", newline="\n") as stream,
    ):
        for case in cases(mode):
            if "user_id" in bindings and not input_tokens:
                tokens, input_tokens = synthetic_tokens(bindings)
                bindings.update(tokens)
            prior = store_state(snapshot(pg, mongo[database]))
            setup = run_sql(pg, case.before_sql, bindings)
            before = store_state(snapshot(pg, mongo[database]))
            started = datetime.now(UTC).isoformat()
            actual, response = send(port, case, bindings)
            finished = datetime.now(UTC).isoformat()
            after = store_state(snapshot(pg, mongo[database]))
            row: dict[str, object] = {
                "case": case.record(),
                "request": actual,
                "started": started,
                "finished": finished,
                "setup": setup,
                "priorState": prior,
                "beforeState": before,
                "afterState": after,
                "response": response,
            }
            stream.write(json.dumps(row, ensure_ascii=True) + "\n")
            stream.flush()
            observations.append(row)
            update_bindings(case, response, bindings)
    record = {
        "sourceCommit": SOURCE_COMMIT,
        "kind": "original-v7-real-http-pg-mongo-disabled-index-services",
        "mode": mode,
        "database": database,
        "sourceManifest": {"path": manifest_path.name, "sha256": digest(manifest_path)},
        "recipes": {
            p.relative_to(ROOT).as_posix(): digest(p)
            for p in sorted(Path(__file__).parent.glob("http*.py"))
            + [Path(__file__).with_name("launch.py")]
        },
        "bindings": bindings,
        "syntheticTokenInputs": input_tokens,
        "snapshots": snapshots,
        "observations": observations,
    }
    (output / "observed.json").write_text(
        json.dumps(record, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps({"mode": mode, "observations": len(observations), "snapshots": len(snapshots)})
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("default", "no-review"), default="default")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    capture(args.mode, args.output)


if __name__ == "__main__":
    main()
