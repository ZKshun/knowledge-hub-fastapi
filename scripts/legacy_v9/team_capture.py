"""Capture fixed v9 TeamService only after the explicit original-run release gate."""

import argparse
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
SOURCE_COMMIT = "64dedb2f442aed9d54b15da9877f34f38a256081"
BUILD_MANIFEST_SHA256 = "f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0"
DATABASE = "knowledge_hub_legacy_v9_team"
OWNER = "knowledge-hub v9 team synthetic evidence only"
PG_ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"
DEPENDENCIES = (
    "typeorm/package.json",
    "typeorm/repository/Repository.js",
    "typeorm/entity-manager/EntityManager.js",
    "typeorm/query-builder/SelectQueryBuilder.js",
    "typeorm/query-builder/QueryBuilder.js",
    "typeorm/query-builder/UpdateQueryBuilder.js",
    "typeorm/query-builder/InsertQueryBuilder.js",
    "typeorm/query-builder/DeleteQueryBuilder.js",
    "typeorm/find-options/FindOptionsUtils.js",
    "typeorm/find-options/operator/In.js",
    "typeorm/query-builder/transformer/RawSqlResultsToEntityTransformer.js",
    "typeorm/driver/postgres/PostgresQueryRunner.js",
    "typeorm/driver/postgres/PostgresDriver.js",
    "typeorm/persistence/EntityPersistExecutor.js",
    "typeorm/persistence/SubjectDatabaseEntityLoader.js",
    "typeorm/persistence/SubjectChangedColumnsComputer.js",
    "typeorm/persistence/SubjectExecutor.js",
    "pg/package.json",
    "pg/lib/utils.js",
    "pg/lib/query.js",
    "@nestjs/common/package.json",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_entries(exported: Path, entries: list[dict[str, str]], *, source: bool) -> None:
    for entry in entries:
        path = (exported / entry["path"]).resolve()
        if not path.is_relative_to(exported.resolve()):
            raise ValueError("Build entry escaped the fixed export")
        actual = digest(path)
        if actual != entry["sha256"]:
            raise ValueError(f"Changed original source/build: {entry['path']}")
        if source and actual != entry["git_blob_sha256"]:
            raise ValueError(f"Export differs from fixed Git blob: {entry['path']}")


def verify(exported: Path, manifest_path: Path) -> dict[str, Any]:
    if digest(manifest_path) != BUILD_MANIFEST_SHA256:
        raise ValueError("Expected the separately released fixed v9 build manifest")
    manifest = cast(dict[str, Any], json.loads(manifest_path.read_bytes()))
    if manifest["source_commit"] != SOURCE_COMMIT or (exported / ".env").exists():
        raise ValueError("Expected fixed v9 export without an implicit .env")
    if len(manifest["source_files"]) != 100 or len(manifest["compiled_files"]) != 277:
        raise ValueError("Expected 100 fixed source and 277 compiled files")
    verify_entries(exported, manifest["source_files"], source=True)
    verify_entries(exported, manifest["compiled_files"], source=False)
    listed = {item["path"] for item in manifest["compiled_files"] if item["path"].endswith(".js")}
    actual = {p.relative_to(exported).as_posix() for p in (exported / "dist").rglob("*.js")}
    if listed != actual or "dist/team/team.service.js" not in actual:
        raise ValueError("Unexpected compiled JavaScript tree")
    return manifest


def check_output(output: Path) -> Path:
    resolved = output.resolve()
    scope = (ROOT / "tests/fixtures/contracts/v9/team").resolve()
    if not resolved.is_relative_to(scope) or resolved == scope or resolved.exists():
        raise ValueError("Use a new capture directory below tests/fixtures/contracts/v9/team")
    return resolved


def create_database() -> None:
    with psycopg.connect(PG_ADMIN, autocommit=True) as pg:
        if pg.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone():
            raise ValueError("Team database already exists; all prior rows must be preserved")
        pg.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
        pg.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(DATABASE), sql.Literal(OWNER)
            )
        )


def environment() -> dict[str, str]:
    values = os.environ.copy()
    prefixes = ("JWT_", "POSTGRES_", "SNOWFLAKE_", "MAIL_", "REDIS_", "OPENAI_", "LLM_")
    for key in tuple(values):
        if key.startswith(prefixes) or key in {"NODE_OPTIONS", "NODE_PATH"}:
            del values[key]
    values.update(TZ="UTC", SNOWFLAKE_WORKER_ID="19", KH_V9_TEAM_CAPTURE_RELEASED="1")
    return values


def fingerprints(exported: Path) -> dict[str, dict[str, str]]:
    recipes = sorted(Path(__file__).parent.glob("team_*.cjs")) + [Path(__file__)]
    return {
        "recipes": {p.relative_to(ROOT).as_posix(): digest(p) for p in recipes},
        "dependencies": {name: digest(exported / "node_modules" / name) for name in DEPENDENCIES},
    }


def run(args: argparse.Namespace) -> None:
    exported = args.source_export.resolve()
    build = verify(exported, args.build_manifest)
    output = check_output(args.output)
    version = subprocess.check_output([args.node, "--version"], text=True).strip()
    if version != "v22.23.2":
        raise ValueError("Expected locked Node v22.23.2")
    before = fingerprints(exported)
    command = [args.node, str(Path(__file__).with_suffix(".cjs")), str(exported), str(output)]
    output.mkdir(parents=True)
    started = datetime.now(UTC).isoformat()
    exit_code: int | None = None
    failures: list[str] = []
    try:
        create_database()
        with (
            (output / "stdout.log").open("xb") as stdout,
            (output / "stderr.log").open("xb") as stderr,
        ):
            result = subprocess.run(
                command,
                cwd=ROOT,
                env=environment(),
                stdout=stdout,
                stderr=stderr,
                timeout=900,
                check=False,
            )
            exit_code = result.returncode
        if exit_code != 0:
            failures.append(f"Original collector exit {exit_code}; raw files retained")
    except BaseException as error:
        failures.append(f"{type(error).__name__}: {error}")
    finally:
        after: dict[str, dict[str, str]] = {}
        try:
            verify(exported, args.build_manifest)
            after = fingerprints(exported)
            if before != after:
                failures.append("Original SDK or collector recipe changed during capture")
        except Exception as error:
            failures.append(f"Post-run fingerprint verification failed: {error}")
        manifest = {
            "source_commit": SOURCE_COMMIT,
            "build_manifest_sha256": BUILD_MANIFEST_SHA256,
            "build": build,
            "node": version,
            "command": command,
            "started_at": started,
            "finished_at": datetime.now(UTC).isoformat(),
            "database": DATABASE,
            "ownership_marker": OWNER,
            "timezone": "UTC",
            "snowflake_worker": 19,
            "exit_code": exit_code,
            "failures": failures,
            "fingerprints_before": before,
            "fingerprints_after": after,
            "outputs": {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()},
            "scope": "Original TeamService, real TypeORM/PostgreSQL; explicit synthetic faults and interleavings. No HTTP/DTO/guard or Python implementation claim.",
        }
        with (output / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, ensure_ascii=True, indent=2)
            stream.write("\n")
    if failures:
        raise RuntimeError("; ".join(failures))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--build-manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
