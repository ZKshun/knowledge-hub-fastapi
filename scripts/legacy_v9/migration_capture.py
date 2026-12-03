"""Capture the fixed original v9 PostgreSQL catalog and seeds in a new owned database."""

import argparse
import hashlib
import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "64dedb2f442aed9d54b15da9877f34f38a256081"
BUILD_SHA256 = "f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0"
DATABASE = "knowledge_hub_legacy_v9_migration"
ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"
SQL_PATH = "init-scripts/postgresql/init.sql"

COLUMNS = """
SELECT table_name,column_name,ordinal_position,data_type,udt_name,is_nullable,
       column_default,character_maximum_length,numeric_precision,numeric_scale,
       datetime_precision,is_identity
FROM information_schema.columns
WHERE table_schema='public' AND table_name LIKE 'kh_%'
ORDER BY table_name,ordinal_position
"""
CONSTRAINTS = """
SELECT c.relname AS table_name,con.conname AS name,con.contype AS kind,
       pg_get_constraintdef(con.oid) AS definition,
       con.condeferrable AS deferrable,con.condeferred AS deferred,
       con.confupdtype AS update_action,con.confdeltype AS delete_action
FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid
JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relname LIKE 'kh_%'
ORDER BY c.relname,con.conname
"""
INDEXES = """
SELECT tablename AS table_name,indexname AS name,indexdef AS definition
FROM pg_indexes WHERE schemaname='public' AND tablename LIKE 'kh_%'
ORDER BY tablename,indexname
"""


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: object) -> None:
    def encode(item: object) -> str:
        if isinstance(item, datetime):
            return item.isoformat(timespec="microseconds")
        raise TypeError(f"Unsupported catalog value: {type(item).__name__}")

    path.write_bytes(
        (json.dumps(value, ensure_ascii=True, indent=2, default=encode) + "\n").encode()
    )


def verify_export(exported: Path, manifest: Path) -> dict[str, object]:
    if digest(manifest) != BUILD_SHA256:
        raise ValueError("Unexpected fixed v9 build manifest")
    value = json.loads(manifest.read_bytes())
    if value["source_commit"] != SOURCE or (exported / ".env").exists():
        raise ValueError("Expected a fixed v9 export without implicit configuration")
    if len(value["source_files"]) != 100 or len(value["compiled_files"]) != 277:
        raise ValueError("Unexpected fixed original file counts")
    for item in value["source_files"] + value["compiled_files"]:
        path = (exported / item["path"]).resolve()
        if not path.is_relative_to(exported) or digest(path) != item["sha256"]:
            raise ValueError("Changed fixed source/build file: " + item["path"])
    return cast(dict[str, object], value)


def collect(exported: Path, output: Path) -> None:
    original_sql = (exported / SQL_PATH).read_bytes()
    # This fixed init.sql has no semicolons in SQL literals; preserve individual
    # initializer statements and their own commits, rather than wrapping the file.
    statements = [statement.strip() for statement in original_sql.decode().split(";")]
    statements = [statement for statement in statements if statement]
    if len(statements) != 26:
        raise ValueError("Unexpected original initializer statement boundaries")
    (output / "original-init.sql").write_bytes(original_sql)
    with psycopg.connect(ADMIN, autocommit=True) as admin:
        if admin.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone():
            raise ValueError("Evidence database already exists; refusing to overwrite")
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
        admin.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(DATABASE), sql.Literal("knowledge-hub v9 migration synthetic only")
            )
        )
    with psycopg.connect(
        ADMIN.rsplit("/", 1)[0] + "/" + DATABASE, autocommit=True, row_factory=dict_row
    ) as connection:
        connection.execute("SET TIME ZONE 'UTC'")
        for index, statement in enumerate(statements):
            connection.execute(statement)
            with (output / "statements.jsonl").open("ab") as log:
                log.write(
                    (
                        json.dumps(
                            {
                                "index": index,
                                "sha256": hashlib.sha256(statement.encode()).hexdigest(),
                                "completedAtUtc": datetime.now(UTC).isoformat(),
                            }
                        )
                        + "\n"
                    ).encode()
                )
        columns = connection.execute(COLUMNS).fetchall()
        constraints = connection.execute(CONSTRAINTS).fetchall()
        indexes = connection.execute(INDEXES).fetchall()
        seeds: dict[str, object] = {}
        tables = sorted({str(row["table_name"]) for row in columns})
        for table in tables:
            fields = [row for row in columns if row["table_name"] == table]
            select = sql.SQL(",").join(
                sql.SQL("{}::text AS {}").format(
                    sql.Identifier(str(row["column_name"])),
                    sql.Identifier(str(row["column_name"])),
                )
                if row["data_type"] == "bigint"
                else sql.Identifier(str(row["column_name"]))
                for row in fields
            )
            seeds[table] = connection.execute(
                sql.SQL("SELECT {} FROM {} ORDER BY id").format(select, sql.Identifier(table))
            ).fetchall()
        server = connection.execute("SELECT version() AS version,now() AS observed_at").fetchone()
        write_json(
            output / "observed.json",
            {
                "server": server,
                "columns": columns,
                "constraints": constraints,
                "indexes": indexes,
                "seeds": seeds,
            },
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", type=Path, required=True)
    parser.add_argument("--build-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    exported = args.source_export.resolve()
    output = args.output.resolve()
    if output.exists() or not output.is_relative_to(ROOT):
        raise ValueError("Use a new output directory inside the worktree")
    source_before = verify_export(exported, args.build_manifest)
    recipe_before = digest(Path(__file__))
    output.mkdir(parents=True)
    started = datetime.now(UTC).isoformat()
    failures: list[str] = []
    collect_error: BaseException | None = None
    try:
        collect(exported, output)
    except BaseException as error:
        collect_error = error
        failures.append(f"{type(error).__name__}: {error}")
    finally:
        source_after: dict[str, object] | None = None
        recipe_after: str | None = None
        try:
            source_after = verify_export(exported, args.build_manifest)
            if source_before != source_after:
                failures.append("Source manifest changed during capture")
        except Exception as error:
            failures.append(
                f"Source postflight verification failed: {type(error).__name__}: {error}"
            )
        try:
            recipe_after = digest(Path(__file__))
            if recipe_before != recipe_after:
                failures.append("Collector recipe changed during capture")
        except Exception as error:
            failures.append(
                f"Recipe postflight verification failed: {type(error).__name__}: {error}"
            )
        write_json(
            output / "capture-run.json",
            {
                "sourceCommit": SOURCE,
                "buildManifestSha256": BUILD_SHA256,
                "sourceBefore": source_before,
                "sourceAfter": source_after,
                "recipeBefore": recipe_before,
                "recipeAfter": recipe_after,
                "database": DATABASE,
                "python": platform.python_version(),
                "psycopg": psycopg.__version__,
                "startedAtUtc": started,
                "endedAtUtc": datetime.now(UTC).isoformat(),
                "failure": "; ".join(failures) if failures else None,
                "failures": failures,
                "exitCode": 1 if failures else 0,
            },
        )
    if collect_error is not None:
        raise collect_error
    if failures:
        raise ValueError("; ".join(failures))


if __name__ == "__main__":
    main()
