"""Capture fixed v6 review service with its real TypeORM/PG and Mongoose/Mongo adapters."""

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
SOURCE_COMMIT = "95917a30f695cb8df97e1f7f0060aeba033b50ab"
DATABASE = "knowledge_hub_legacy_v6_review"
OWNER = "knowledge-hub v6 review synthetic evidence only"
PG_ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(exported: Path, manifest_path: Path) -> dict[str, object]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["source_commit"] != SOURCE_COMMIT or (exported / ".env").exists():
        raise ValueError("Expected fixed v6 export without an implicit .env")
    for item in manifest["source_files"] + manifest["compiled_files"]:
        if digest(exported / item["path"]) != item["sha256"]:
            raise ValueError(f"Changed original source/build: {item['path']}")
    listed = {item["path"] for item in manifest["compiled_files"] if item["path"].endswith(".js")}
    actual = {p.relative_to(exported).as_posix() for p in (exported / "dist").rglob("*.js")}
    if listed != actual or "dist/document/document-review.service.js" not in actual:
        raise ValueError("Unexpected compiled JavaScript tree")
    return cast(dict[str, object], manifest)


def prepare_database(exported: Path, *, initialize: bool) -> None:
    with psycopg.connect(PG_ADMIN, autocommit=True) as pg:
        row = pg.execute(
            "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",
            (DATABASE,),
        ).fetchone()
        if initialize:
            if row is not None:
                raise ValueError("Review evidence database already exists; refusing to claim it")
            pg.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
            pg.execute(
                sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                    sql.Identifier(DATABASE), sql.Literal(OWNER)
                )
            )
        elif row != (OWNER,):
            raise ValueError("Review evidence database is missing its explicit ownership marker")
    if initialize:
        dsn = PG_ADMIN.rsplit("/", 1)[0] + "/" + DATABASE
        with psycopg.connect(dsn, autocommit=True) as pg:
            pg.execute((exported / "init-scripts/postgresql/init.sql").read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--build-manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--initialize-database", action="store_true")
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    exported = args.source_export.resolve()
    build = verify(exported, args.build_manifest)
    if args.output.exists():
        raise ValueError("Capture output already exists; raw records must not be overwritten")
    version = subprocess.check_output([args.node, "--version"], text=True).strip()
    if version != "v22.23.2":
        raise ValueError("Expected locked Node v22.23.2")
    prepare_database(exported, initialize=args.initialize_database)
    args.output.mkdir(parents=True)
    environment = os.environ.copy()
    environment.update({"TZ": "UTC", "SNOWFLAKE_WORKER_ID": "16"})
    collector = Path(__file__).with_suffix(".cjs")
    subprocess.run(
        [args.node, str(collector), str(exported), str(args.output.resolve())],
        cwd=ROOT,
        env=environment,
        check=True,
    )
    dependencies = [
        "typeorm/query-builder/SelectQueryBuilder.js",
        "typeorm/entity-manager/EntityManager.js",
        "typeorm/persistence/EntityPersistExecutor.js",
        "typeorm/persistence/SubjectChangedColumnsComputer.js",
        "pg/lib/utils.js",
    ]
    manifest = {
        "source_commit": SOURCE_COMMIT,
        "node": version,
        "captured_at": datetime.now(UTC).isoformat(),
        "database": DATABASE,
        "postgres_timezone": "UTC",
        "node_timezone": "UTC",
        "build_manifest_sha256": digest(args.build_manifest),
        "build": build,
        "recipes": {p.relative_to(ROOT).as_posix(): digest(p) for p in (Path(__file__), collector)},
        "dependencies": {name: digest(exported / "node_modules" / name) for name in dependencies},
        "outputs": {p.name: digest(p) for p in sorted(args.output.iterdir()) if p.is_file()},
        "scope": "Direct original service; real TypeORM PostgreSQL and Mongoose Mongo; controlled publisher/failure/barrier boundaries, not original HTTP.",
    }
    with (args.output / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, ensure_ascii=True, indent=2)
        stream.write("\n")
    verify(exported, args.build_manifest)


if __name__ == "__main__":
    main()
