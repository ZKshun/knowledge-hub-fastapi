"""Collect original v9 HTTP with PG/Mongo/Redis states, never overwrite evidence."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from pymongo import MongoClient

from scripts.legacy_v9.http_cases import HttpCase, cases
from scripts.legacy_v9.http_evidence import evidence_run
from scripts.legacy_v9.http_launch import (
    BUILD_MANIFEST_SHA256,
    DATABASES,
    PG_ADMIN,
    REDIS_DATABASES,
    ROOT,
    SOURCE_COMMIT,
    digest,
    prepare_databases,
    verify_runtime,
    verify_source,
)
from scripts.legacy_v9.http_support import RedisReader, run_sql, send, snapshot, update_bindings


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=True, indent=2) + "\n")


def capture_plan(mode: str) -> tuple[list[HttpCase], dict[str, object]]:
    plan = cases(mode)
    old_input_path = ROOT / "tests/fixtures/contracts/v8/http" / mode / "inputs.json"
    old_inputs = json.loads(old_input_path.read_text(encoding="utf-8"))
    if json.loads(json.dumps([case.record() for case in plan[: len(old_inputs)]])) != old_inputs:
        raise ValueError("The original v8 HTTP input prefix must remain exactly unchanged")
    if len({case.name for case in plan}) != len(plan):
        raise ValueError("Duplicate case names")
    return plan, {
        "path": old_input_path.relative_to(ROOT).as_posix(),
        "sha256": digest(old_input_path),
        "count": len(old_inputs),
    }


def _capture(mode: str, output: Path, manifest_sha256: str, startup: Path) -> None:
    exported, source_manifest = (
        ROOT / ".local/legacy-v9",
        ROOT / ".local/v9-source-build-manifest.json",
    )
    verify_source(exported, source_manifest, manifest_sha256)
    runtime = verify_runtime(startup, exported, mode)
    prepare_databases(exported, mode, initialize=False)
    port, database, _, _ = DATABASES[mode]
    redis = RedisReader(56380, REDIS_DATABASES[mode], database)
    redis.command("GET", "_v9_http_owner")
    plan, old_input_record = capture_plan(mode)
    (output / "states").mkdir()
    (output / "runtime-start.json").write_bytes((startup / "runtime-start.json").read_bytes())
    (output / "process-startup.json").write_bytes((startup / "startup.json").read_bytes())
    recipes = sorted(Path(__file__).parent.glob("http_*")) + [
        ROOT / "scripts/legacy_v8/http_cases.py",
        ROOT / "scripts/legacy_v8/http_dto_cases.py",
    ]
    recipe_hashes = {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes if p.is_file()}
    provenance = {
        "sourceCommit": SOURCE_COMMIT,
        "mode": mode,
        "database": database,
        "redisDatabase": REDIS_DATABASES[mode],
        "httpPort": port,
        "sourceManifestSha256": digest(source_manifest),
        "recipes": recipe_hashes,
        "runtime": runtime,
        "oldInputs": old_input_record,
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
                f"mongodb://127.0.0.1:57017/{database}?appName=kh-v9-http-capture",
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
        verify_source(exported, source_manifest, manifest_sha256)
        if verify_runtime(startup, exported, mode) != runtime:
            raise ValueError("Original HTTP process bindings changed during capture")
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
    current_recipes = {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes if p.is_file()}
    if current_recipes != recipe_hashes:
        write_json(
            output / "recipe-changed.json", {"before": recipe_hashes, "after": current_recipes}
        )
        raise ValueError("HTTP recipes changed during capture; evidence is not valid R")
    record = provenance | {
        "kind": "original-v9-real-http-pg-mongo-redis-synthetic-smtp",
        "bindings": bindings,
        "snapshots": states,
        "observations": observations,
    }
    write_json(output / "observed.json", record)
    print(json.dumps({"mode": mode, "observations": len(observations), "states": len(states)}))


def capture(mode: str, output: Path, manifest_sha256: str, startup: Path) -> None:
    recipes = [p for p in sorted(Path(__file__).parent.glob("http_*")) if p.is_file()] + [
        ROOT / "scripts/legacy_v8/http_cases.py",
        ROOT / "scripts/legacy_v8/http_dto_cases.py",
    ]
    with evidence_run(
        output, recipes, ROOT / ".local/legacy-v9", ROOT / ".local/v9-source-build-manifest.json"
    ):
        _capture(mode, output, manifest_sha256, startup)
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=("default", "email-verify", "no-review"), default="default"
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True, choices=(BUILD_MANIFEST_SHA256,))
    parser.add_argument("--startup", required=True, type=Path)
    args = parser.parse_args()
    capture(args.mode, args.output, args.manifest_sha256, args.startup)


if __name__ == "__main__":
    main()
