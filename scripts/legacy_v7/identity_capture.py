"""Capture fixed v7 identity services in one explicitly owned, new PostgreSQL database."""

import argparse
import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
SOURCE_COMMIT = "84bc6b1054354b3b5bdff9a24e11f82fdbf07160"
DATABASE = "knowledge_hub_legacy_v7_identity"
OWNER = "knowledge-hub v7 identity synthetic evidence only"
PG_ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"
DEPENDENCIES = (
    "typeorm/package.json",
    "typeorm/entity-manager/EntityManager.js",
    "typeorm/query-builder/SelectQueryBuilder.js",
    "typeorm/query-builder/UpdateQueryBuilder.js",
    "typeorm/persistence/EntityPersistExecutor.js",
    "typeorm/persistence/SubjectDatabaseEntityLoader.js",
    "typeorm/persistence/SubjectChangedColumnsComputer.js",
    "typeorm/persistence/SubjectExecutor.js",
    "typeorm/driver/postgres/PostgresDriver.js",
    "pg/package.json",
    "pg/lib/utils.js",
    "pg/lib/query.js",
    "@nestjs/jwt/package.json",
    "@nestjs/jwt/dist/jwt.service.js",
    "bcryptjs/package.json",
    "bcryptjs/umd/index.js",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(exported: Path, manifest_path: Path) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["source_commit"] != SOURCE_COMMIT or (exported / ".env").exists():
        raise ValueError("Expected fixed v7 export without an implicit .env")
    for item in manifest["source_files"] + manifest["compiled_files"]:
        if digest(exported / item["path"]) != item["sha256"]:
            raise ValueError(f"Changed original source/build: {item['path']}")
    listed = {item["path"] for item in manifest["compiled_files"] if item["path"].endswith(".js")}
    actual = {p.relative_to(exported).as_posix() for p in (exported / "dist").rglob("*.js")}
    if listed != actual or "dist/user/user.service.js" not in actual:
        raise ValueError("Unexpected compiled JavaScript tree")
    for item in manifest["source_files"]:
        raw = (exported / item["path"]).read_bytes()
        if hashlib.sha256(raw.replace(b"\r\n", b"\n")).hexdigest() != item["git_blob_sha256"]:
            raise ValueError(f"Export is not the recorded Git blob plus CRLF: {item['path']}")
    return cast(dict[str, object], manifest)


def create_database() -> None:
    with psycopg.connect(PG_ADMIN, autocommit=True) as pg:
        if pg.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone():
            raise ValueError("Identity evidence database already exists; refusing to overwrite it")
        pg.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
        pg.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(DATABASE), sql.Literal(OWNER)
            )
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--build-manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    exported = args.source_export.resolve()
    build = verify(exported, args.build_manifest)
    if args.output.exists():
        raise ValueError("Output exists; raw evidence must not be overwritten")
    version = subprocess.check_output([args.node, "--version"], text=True).strip()
    if version != "v22.23.2":
        raise ValueError("Expected locked Node v22.23.2")
    collector = Path(__file__).with_suffix(".cjs")
    cases = Path(__file__).with_name("identity_cases.cjs")
    dependencies = {name: digest(exported / "node_modules" / name) for name in DEPENDENCIES}
    args.output.mkdir(parents=True)
    environment = os.environ.copy()
    for key in tuple(environment):
        if key.startswith(("JWT_", "POSTGRES_", "SNOWFLAKE_")) or key == "NODE_OPTIONS":
            del environment[key]
    environment.update({"TZ": "UTC", "SNOWFLAKE_WORKER_ID": "17"})
    started = datetime.now(UTC).isoformat()
    exit_code: int | None = None
    failure: str | None = None
    try:
        create_database()
        with (
            (args.output / "stdout.log").open("xb") as stdout,
            (args.output / "stderr.log").open("xb") as stderr,
        ):
            result = subprocess.run(
                [args.node, str(collector), str(exported), str(args.output.resolve())],
                cwd=ROOT,
                env=environment,
                stdout=stdout,
                stderr=stderr,
                timeout=300,
                check=False,
            )
            exit_code = result.returncode
        verify(exported, args.build_manifest)
        if exit_code != 0:
            raise RuntimeError(
                f"Original collector failed with exit {exit_code}; raw logs retained"
            )
    except BaseException as error:
        failure = f"{type(error).__name__}: {error}"
        raise
    finally:
        manifest = {
            "source_commit": SOURCE_COMMIT,
            "node": version,
            "started_at": started,
            "finished_at": datetime.now(UTC).isoformat(),
            "database": DATABASE,
            "ownership_marker": OWNER,
            "postgres_timezone": "UTC",
            "node_timezone": "UTC",
            "snowflake_worker": 17,
            "exit_code": exit_code,
            "failure": failure,
            "build_manifest_sha256": digest(args.build_manifest),
            "build": build,
            "source_conversion": "Git LF -> exported CRLF; normalized bytes checked against git_blob_sha256",
            "recipes": {
                p.relative_to(ROOT).as_posix(): digest(p)
                for p in (Path(__file__), collector, cases)
            },
            "dependencies": dependencies,
            "outputs": {p.name: digest(p) for p in sorted(args.output.iterdir()) if p.is_file()},
            "scope": "Original compiled UserService/AuthService; real TypeORM/PG, bcryptjs and JwtService; explicitly recorded boundary faults and race barriers; no HTTP, Mongo, model provider, graph or ES.",
        }
        with (args.output / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, ensure_ascii=True, indent=2)
            stream.write("\n")


if __name__ == "__main__":
    main()
