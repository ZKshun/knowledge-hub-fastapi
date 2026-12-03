"""Capture fixed v9 permission services only after the coordinator releases the R gate."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]
SOURCE_COMMIT = "64dedb2f442aed9d54b15da9877f34f38a256081"
MAPPING_COMMIT = "94c793a8e4e2cb69279fb86804ac7bdea11c4d8c"
BUILD_SHA256 = "f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0"
DATABASE = "knowledge_hub_legacy_v9_permissions"
OWNER = "knowledge-hub v9 permissions synthetic evidence only"
PG_ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_build(exported: Path, manifest_path: Path) -> dict[str, object]:
    if digest(manifest_path) != BUILD_SHA256:
        raise ValueError("Expected the independently built fixed v9 manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["source_commit"] != SOURCE_COMMIT or (exported / ".env").exists():
        raise ValueError("Expected the fixed v9 export without an implicit .env")
    source, compiled = manifest["source_files"], manifest["compiled_files"]
    if len(source) != 100 or len(compiled) != 277:
        raise ValueError("Expected independently measured v9 source/build counts 100/277")
    for item in source + compiled:
        target = (exported / item["path"]).resolve()
        if not target.is_relative_to(exported) or digest(target) != item["sha256"]:
            raise ValueError(f"Changed original source/build: {item['path']}")
    if any(item["git_blob_sha256"] != item["sha256"] for item in source):
        raise ValueError("Source export must be byte-identical to the fixed Git blobs")
    listed = {item["path"] for item in compiled}
    actual = {
        p.relative_to(exported).as_posix() for p in (exported / "dist").rglob("*") if p.is_file()
    }
    if actual != listed:
        raise ValueError("Compiled tree has unbound or missing files")
    required = {
        "dist/user/permission.service.js",
        "dist/user/user.service.js",
        "dist/user/role.service.js",
        "dist/user/entities/permission.entity.js",
        "dist/user/entities/role-permission.entity.js",
        "dist/user/entities/user-permission.entity.js",
    }
    if not required.issubset(actual):
        raise ValueError("Required v9 permission files are absent")
    return cast(dict[str, object], manifest)


def recipe_hashes() -> dict[str, str]:
    paths = tuple(sorted(Path(__file__).parent.glob("permission_*.cjs"))) + (Path(__file__),)
    expected = {"permission_capture.py", "permission_capture.cjs", "permission_cases.cjs"}
    if {p.name for p in paths} != expected:
        raise ValueError("Unexpected permission recipe set; explicitly review new recipe files")
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def create_database(database: str) -> None:
    if not re.fullmatch(r"knowledge_hub_legacy_v9_permissions(?:_[0-9]{3})?", database):
        raise ValueError("Use only the assigned permission database prefix")
    with psycopg.connect(PG_ADMIN, autocommit=True) as pg:
        if pg.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database,)).fetchone():
            raise ValueError("Database already exists; preserve it and use a new numbered capture")
        pg.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        pg.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(database), sql.Literal(OWNER)
            )
        )


def environment() -> dict[str, str]:
    result = os.environ.copy()
    prefixes = (
        "JWT_",
        "POSTGRES_",
        "PG",
        "SNOWFLAKE_",
        "MAIL_",
        "REDIS_",
        "OPENAI_",
        "LLM_",
        "DASHSCOPE_",
    )
    names = {"NODE_OPTIONS", "NODE_PATH", "REQUIRE_EMAIL_VERIFICATION", "APP_PUBLIC_URL"}
    for key in tuple(result):
        if key.startswith(prefixes) or key in names:
            del result[key]
    result.update(
        {"TZ": "UTC", "SNOWFLAKE_WORKER_ID": "27", "KH_V9_PERMISSION_CAPTURE": SOURCE_COMMIT}
    )
    return result


def save_manifest(output: Path, manifest: dict[str, object]) -> None:
    manifest["finished_at"] = datetime.now(UTC).isoformat()
    manifest["outputs"] = {p.name: digest(p) for p in sorted(output.iterdir()) if p.is_file()}
    with (output / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, ensure_ascii=True, indent=2)
        stream.write("\n")


def complete_capture(
    exported: Path,
    build_manifest: Path,
    output: Path,
    manifest: dict[str, object],
    recipes: dict[str, str],
    errors: list[BaseException],
) -> None:
    try:
        verify_build(exported, build_manifest)
        manifest["source_build_unchanged_at_end"] = True
    except BaseException as error:
        errors.append(error)
        manifest["source_build_unchanged_at_end"] = False
        manifest["source_build_end_error"] = f"{type(error).__name__}: {error}"
    try:
        final_recipes = recipe_hashes()
        manifest["recipe_hashes_at_end"] = final_recipes
        if final_recipes != recipes:
            raise ValueError("Permission recipes changed at final capture verification")
    except BaseException as error:
        errors.append(error)
        manifest["recipe_end_verification_error"] = f"{type(error).__name__}: {error}"
    manifest["completion_errors"] = [f"{type(error).__name__}: {error}" for error in errors]
    manifest["capture_succeeded"] = not errors
    if errors:
        manifest["failure"] = f"{type(errors[0]).__name__}: {errors[0]}"
    try:
        save_manifest(output, manifest)
    except BaseException as error:
        errors.append(error)
    if len(errors) == 1:
        raise errors[0]
    if errors:
        raise BaseExceptionGroup("Permission capture and completion failures", errors)


def capture(args: argparse.Namespace) -> None:
    exported = args.source_export.resolve()
    build = verify_build(exported, args.build_manifest)
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / ".local") or output.exists():
        raise ValueError("Use a new .local destination; never overwrite raw evidence")
    if args.release_gate != MAPPING_COMMIT:
        raise ValueError("Pass the mapped commit only after coordinator static/build release")
    version = subprocess.check_output([args.node, "--version"], text=True).strip()
    if version != "v22.23.2":
        raise ValueError("Expected locked Node v22.23.2")
    recipes = recipe_hashes()
    output.mkdir(parents=True)
    manifest: dict[str, object] = {
        "source_commit": SOURCE_COMMIT,
        "mapping_commit": MAPPING_COMMIT,
        "build_manifest_sha256": BUILD_SHA256,
        "build": build,
        "recipes": recipes,
        "node": version,
        "database": args.database,
        "ownership_marker": OWNER,
        "started_at": datetime.now(UTC).isoformat(),
        "exit_code": None,
        "failure": None,
        "scope": (
            "Original compiled PermissionService 13 methods, UserService authentication reads, "
            "AuthService login/refresh/getMe, Controller prechecks and old RoleService FK path; "
            "real PostgreSQL/TypeORM with explicit faults/interleavings. No HTTP/DTO pipe, "
            "Redis/SMTP, Mongo, object store, model, RabbitMQ, Elasticsearch or graph."
        ),
    }
    errors: list[BaseException] = []
    try:
        create_database(args.database)
        with (
            (output / "stdout.log").open("xb") as stdout,
            (output / "stderr.log").open("xb") as stderr,
        ):
            result = subprocess.run(
                [
                    args.node,
                    str(Path(__file__).with_suffix(".cjs")),
                    str(exported),
                    str(output),
                    args.database,
                ],
                cwd=ROOT,
                env=environment(),
                stdout=stdout,
                stderr=stderr,
                timeout=1200,
                check=False,
            )
        manifest["exit_code"] = result.returncode
        verify_build(exported, args.build_manifest)
        if recipe_hashes() != recipes:
            raise ValueError("Permission recipes changed during the original run")
        if result.returncode:
            raise RuntimeError(f"Original collector failed with exit {result.returncode}; retained")
        summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
        if not summary["sdk_unchanged"] or not summary["all_inputs_recorded"]:
            raise ValueError("Original capture did not complete its binding checks")
        manifest["summary"] = summary
    except BaseException as error:
        errors.append(error)
    finally:
        complete_capture(exported, args.build_manifest, output, manifest, recipes, errors)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--build-manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--release-gate", required=True)
    parser.add_argument("--database", default=DATABASE)
    parser.add_argument("--node", default="D:/lxs-software/nodejs/node.exe")
    capture(parser.parse_args())


if __name__ == "__main__":
    main()
