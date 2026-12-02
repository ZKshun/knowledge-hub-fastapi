"""Collect original v8 HTTP with PG/Mongo/Redis states, never overwrite evidence."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from pymongo import MongoClient

from scripts.legacy_v8.http_cases import cases
from scripts.legacy_v8.http_support import RedisReader, run_sql, send, snapshot, update_bindings
from scripts.legacy_v8.launch import (
    DATABASES,
    PG_ADMIN,
    REDIS_DATABASES,
    ROOT,
    SOURCE_COMMIT,
    digest,
    prepare_databases,
    verify_source,
)


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=True, indent=2) + "\n")


def capture(mode: str, output: Path) -> None:
    exported, source_manifest = (
        ROOT / ".local/legacy-v8",
        ROOT / ".local/v8-source-build-manifest.json",
    )
    verify_source(exported, source_manifest)
    if output.exists():
        raise ValueError("Capture destination exists; use a new directory")
    prepare_databases(exported, mode, initialize=False)
    port, database, _, _ = DATABASES[mode]
    redis = RedisReader(56379, REDIS_DATABASES[mode], database)
    redis.command("GET", "_v8_http_owner")
    plan = cases(mode)
    if len({case.name for case in plan}) != len(plan):
        raise ValueError("Duplicate case names")
    output.mkdir(parents=True)
    (output / "states").mkdir()
    recipes = sorted(Path(__file__).parent.glob("http*.py")) + [
        Path(__file__).with_name("launch.py"),
        Path(__file__).with_name("redis_owner.cjs"),
    ]
    provenance = {
        "sourceCommit": SOURCE_COMMIT,
        "mode": mode,
        "database": database,
        "redisDatabase": REDIS_DATABASES[mode],
        "httpPort": port,
        "sourceManifestSha256": digest(source_manifest),
        "recipes": {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes},
    }
    write_json(output / "provenance.json", provenance)
    write_json(output / "inputs.json", [case.record() for case in plan])
    bindings: dict[str, str] = {}
    observations: list[dict[str, object]] = []
    states: dict[str, dict[str, object]] = {}

    def save_state(value: dict[str, object]) -> str:
        raw = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode()
        key = hashlib.sha256(raw).hexdigest()
        if key not in states:
            (output / "states" / (key + ".json")).write_bytes(raw)
            states[key] = value
        return key

    try:
        with (
            psycopg.connect(PG_ADMIN.rsplit("/", 1)[0] + "/" + database, autocommit=True) as pg,
            MongoClient[dict[str, object]](
                f"mongodb://127.0.0.1:57017/{database}?appName=kh-v8-http-capture",
                serverSelectionTimeoutMS=5000,
            ) as mongo,
            (output / "raw.jsonl").open("x", encoding="utf-8", newline="\n") as stream,
        ):
            for case in plan:
                prior = save_state(snapshot(pg, mongo[database], redis))
                setup = run_sql(pg, case.before_sql, bindings)
                before = save_state(snapshot(pg, mongo[database], redis))
                started = datetime.now(UTC).isoformat()
                actual, response = send(port, case, bindings)
                finished = datetime.now(UTC).isoformat()
                after = save_state(snapshot(pg, mongo[database], redis))
                row: dict[str, object] = {
                    "case": case.record(),
                    "request": actual,
                    "response": response,
                    "setup": setup,
                    "started": started,
                    "finished": finished,
                    "priorState": prior,
                    "beforeState": before,
                    "afterState": after,
                }
                stream.write(json.dumps(row, ensure_ascii=True) + "\n")
                stream.flush()
                observations.append(row)
                updates = update_bindings(case, response, bindings, redis)
                if updates:
                    with (output / "bindings.jsonl").open(
                        "a", encoding="utf-8", newline="\n"
                    ) as binding_stream:
                        binding_stream.write(
                            json.dumps({"case": case.name, "values": updates}, ensure_ascii=True)
                            + "\n"
                        )
        verify_source(exported, source_manifest)
    except BaseException as error:
        write_json(
            output / "failure.json",
            {
                "type": type(error).__name__,
                "message": str(error),
                "completed": len(observations),
                "bindings": bindings,
            },
        )
        raise
    record = provenance | {
        "kind": "original-v8-real-http-pg-mongo-redis-synthetic-smtp",
        "bindings": bindings,
        "snapshots": states,
        "observations": observations,
    }
    write_json(output / "observed.json", record)
    write_json(
        output / "manifest.json",
        {
            "files": {
                p.relative_to(output).as_posix(): digest(p)
                for p in sorted(output.rglob("*"))
                if p.is_file()
            }
        },
    )
    print(json.dumps({"mode": mode, "observations": len(observations), "states": len(states)}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("default", "email-verify", "no-review"), default="default"
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    capture(args.mode, args.output)


if __name__ == "__main__":
    main()
