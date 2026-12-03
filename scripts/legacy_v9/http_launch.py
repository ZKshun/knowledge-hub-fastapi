"""Run the fixed original v9 only against explicitly owned synthetic HTTP databases."""

import argparse
import hashlib
import json
import os
import socket
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from psycopg import sql
from pymongo import MongoClient

from scripts.legacy_v9.http_evidence import node_environment

SOURCE_COMMIT = "64dedb2f442aed9d54b15da9877f34f38a256081"
ROOT = Path(__file__).resolve().parents[2]
BUILD_MANIFEST_SHA256 = "f64ee27dc2d3afbd9fa9cfb910d346a35e92702fc13cb005240a5343e49260d0"
DATABASES = {
    "default": (43124, "knowledge_hub_legacy_v9_http", None, 61),
    "email-verify": (43125, "knowledge_hub_legacy_v9_http_verify", None, 62),
    "no-review": (43126, "knowledge_hub_legacy_v9_http_no_review", "false", 63),
}
REDIS_DATABASES = {"default": 1, "email-verify": 2, "no-review": 3}
SECRET = "synthetic-v9-http-secret-local-only"
OWNER = "knowledge-hub v9 HTTP synthetic evidence only"
PG_ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"
MONGO_ADMIN = "mongodb://127.0.0.1:57017/?appName=kh-v9-http-preparation"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_source(exported: Path, manifest_path: Path, expected_sha256: str) -> None:
    if expected_sha256 != BUILD_MANIFEST_SHA256 or digest(manifest_path) != expected_sha256:
        raise ValueError("Expected the independently built fixed v9 manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if len(manifest["source_files"]) != 100 or len(manifest["compiled_files"]) != 277:
        raise ValueError("Unexpected independently built v9 source/build tree size")
    if manifest["source_commit"] != SOURCE_COMMIT or (exported / ".env").exists():
        raise ValueError("Expected fixed original v9 without an implicit .env")
    for item in manifest["source_files"] + manifest["compiled_files"]:
        if digest(exported / item["path"]) != item["sha256"]:
            raise ValueError(f"Changed original evidence file: {item['path']}")
    listed = {item["path"] for item in manifest["compiled_files"] if item["path"].endswith(".js")}
    actual = {p.relative_to(exported).as_posix() for p in (exported / "dist").rglob("*.js")}
    required = {
        "dist/auth/auth.controller.js",
        "dist/user/user.controller.js",
        "dist/user/role.controller.js",
        "dist/user/permission.controller.js",
        "dist/team/team.controller.js",
        "dist/auth/permissions.guard.js",
    }
    if listed != actual or not required.issubset(actual):
        raise ValueError("Unexpected original compiled JavaScript tree")


def check_port(mode: str) -> None:
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", DATABASES[mode][0])) == 0:
            raise ValueError("HTTP port is already occupied; existing processes are not modified")
    with socket.socket() as probe:
        probe.bind(("0.0.0.0", DATABASES[mode][0]))


def verify_runtime(startup: Path, exported: Path, mode: str) -> dict[str, str]:
    """Bind this capture to the independently launched process and its loaded SDK bytes."""
    record = json.loads((startup / "startup.json").read_text(encoding="utf-8"))
    if (
        record["source"] != SOURCE_COMMIT
        or record["buildManifestSha256"] != BUILD_MANIFEST_SHA256
        or record["mode"] != mode
        or record["port"] != DATABASES[mode][0]
        or record["database"] != DATABASES[mode][1]
    ):
        raise ValueError("HTTP process startup does not match the assigned fixed original scope")
    runtime = startup / "runtime-start.json"
    bindings = json.loads(runtime.read_text(encoding="utf-8"))
    if bindings["node"] != "v22.23.2" or not bindings["files"]:
        raise ValueError("Expected actual original process SDK bindings")
    for relative, expected in bindings["files"].items():
        file = exported / relative
        if not file.resolve().is_relative_to(exported.resolve()):
            raise ValueError("Unexpected runtime binding outside the source export")
        if digest(file) != expected["sha256"] or file.stat().st_size != expected["bytes"]:
            raise ValueError(f"Original runtime dependency changed: {relative}")
    return {
        "startupSha256": digest(startup / "startup.json"),
        "runtimeStartSha256": digest(runtime),
    }


def prepare_databases(exported: Path, mode: str, *, initialize: bool) -> None:
    database = DATABASES[mode][1]
    subprocess.run(
        [
            "node",
            str(Path(__file__).with_name("http_redis_owner.cjs")),
            str(exported),
            str(REDIS_DATABASES[mode]),
            database,
            "initialize" if initialize else "verify",
        ],
        check=True,
        timeout=15,
        env=node_environment(),
    )
    with (
        psycopg.connect(PG_ADMIN, autocommit=True) as pg,
        MongoClient[dict[str, object]](MONGO_ADMIN, serverSelectionTimeoutMS=5000) as mongo,
    ):
        row = pg.execute(
            "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=%s",
            (database,),
        ).fetchone()
        existing = database in mongo.list_database_names()
        if not initialize:
            marker = mongo[database]["_v9_http_owner"].find_one({"_id": OWNER})
            if row != (OWNER,) or marker is None:
                raise ValueError("Both HTTP databases must have their explicit ownership marker")
            return
        if row is not None or existing:
            raise ValueError("An HTTP database already exists; refusing to overwrite or claim it")
        pg.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        pg.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(database), sql.Literal(OWNER)
            )
        )
        with psycopg.connect(PG_ADMIN.rsplit("/", 1)[0] + "/" + database, autocommit=True) as db:
            db.execute((exported / "init-scripts/postgresql/init.sql").read_text(encoding="utf-8"))
        mongo[database]["_v9_http_owner"].insert_one({"_id": OWNER, "source": SOURCE_COMMIT})


def synthetic_environment(mode: str) -> dict[str, str]:
    port, database, approval, worker = DATABASES[mode]
    environment = node_environment()
    prefixes = (
        "MAIL_",
        "REDIS_",
        "JWT_",
        "POSTGRES_",
        "MONGO_",
        "RUSTFS_",
        "RABBITMQ_",
        "ELASTICSEARCH_",
        "OPENAI_",
        "LLM_",
        "DASHSCOPE_",
        "KG_",
        "NEO4J_",
        "EMBEDDING_",
    )
    for key in list(environment):
        if key.startswith(prefixes):
            del environment[key]
    for name in ("DOCUMENT_REQUIRE_APPROVAL", "REQUIRE_EMAIL_VERIFICATION", "APP_PUBLIC_URL"):
        environment.pop(name, None)
    environment.update(
        {
            "PORT": str(port),
            "POSTGRES_HOST": "127.0.0.1",
            "POSTGRES_PORT": "55432",
            "POSTGRES_USER": "kh_test",
            "POSTGRES_PASSWORD": "local-contract-only",
            "POSTGRES_DB": database,
            "MONGO_URI": f"mongodb://127.0.0.1:57017/{database}?appName=kh-v9-http-{mode}",
            "RUSTFS_ENABLED": "false",
            "RABBITMQ_ENABLED": "false",
            "RABBITMQ_URL": (
                "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v9-http"
            ),
            "ELASTICSEARCH_ENABLED": "false",
            "ELASTICSEARCH_NODE": "http://127.0.0.1:59200",
            "EMBEDDING_API_KEY": "synthetic-v9-local-only",
            "EMBEDDING_BASE_URL": "http://127.0.0.1:58113/v1",
            "EMBEDDING_MODEL": "synthetic-v9",
            "EMBEDDING_DIMENSION": "4",
            "OPENAI_API_KEY": "synthetic-v9-chat-local-only",
            "OPENAI_BASE_URL": "http://127.0.0.1:58114/v1",
            "MODEL_NAME": "qwen-plus",
            "NEO4J_ENABLED": "false",
            "NEO4J_URI": "bolt://127.0.0.1:57687",
            "NEO4J_USER": "neo4j",
            "NEO4J_PASSWORD": "local-graph-contract-only",
            "REQUIRE_EMAIL_VERIFICATION": "true" if mode == "email-verify" else "false",
            "APP_PUBLIC_URL": f"http://127.0.0.1:{port}",
            "REDIS_HOST": "127.0.0.1",
            "REDIS_PORT": "56380",
            "REDIS_PASSWORD": "",
            "REDIS_DB": str(REDIS_DATABASES[mode]),
            "MAIL_HOST": "127.0.0.1",
            "MAIL_PORT": "58118",
            "MAIL_SECURE": "false",
            "MAIL_USER": "kh-v8-synthetic",
            "MAIL_PASS": "local-mail-contract-only",
            "MAIL_FROM": "Knowledge Hub <noreply@synthetic.invalid>",
            "JWT_SECRET": SECRET,
            "JWT_ACCESS_EXPIRES": "2h",
            "JWT_REFRESH_EXPIRES": "7d",
            "TZ": "UTC",
            "SNOWFLAKE_WORKER_ID": str(worker),
            "SNOWFLAKE_OFFSET": "1704067200000",
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
        }
    )
    if approval is not None:
        environment["DOCUMENT_REQUIRE_APPROVAL"] = approval
    return environment


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-export", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--node", default="node")
    parser.add_argument("--mode", choices=DATABASES, default="default")
    parser.add_argument("--initialize-databases", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    exported = args.source_export.resolve()
    verify_source(exported, args.manifest, args.manifest_sha256)
    if args.output.exists():
        raise ValueError("Startup records must use a new directory")
    node_version = subprocess.check_output(
        [args.node, "--version"], text=True, env=node_environment()
    ).strip()
    if node_version != "v22.23.2":
        raise ValueError("Expected Node v22.23.2")
    check_port(args.mode)
    prepare_databases(exported, args.mode, initialize=args.initialize_databases)
    args.output.mkdir(parents=True)
    record: dict[str, object] = {
        "source": SOURCE_COMMIT,
        "buildManifestSha256": digest(args.manifest),
        "recipeSha256": digest(Path(__file__)),
        "environmentRecipeSha256": digest(Path(__file__).with_name("http_evidence.py")),
        "entryRecipeSha256": digest(Path(__file__).with_name("http_start_original.mjs")),
        "redisOwnerRecipeSha256": digest(Path(__file__).with_name("http_redis_owner.cjs")),
        "redisSdkSha256": digest(exported / "node_modules/ioredis/built/Redis.js"),
        "redisDatabase": REDIS_DATABASES[args.mode],
        "node": node_version,
        "mode": args.mode,
        "port": DATABASES[args.mode][0],
        "database": DATABASES[args.mode][1],
        "worker": DATABASES[args.mode][3],
        "launcherPid": os.getpid(),
        "started": datetime.now(UTC).isoformat(),
        "initialized": args.initialize_databases,
    }
    node_command = [
        args.node,
        str(Path(__file__).with_name("http_start_original.mjs")),
        str(exported),
        str(args.output.resolve()),
    ]
    exit_code: int | None = None
    try:
        if not args.prepare_only:
            with (
                (args.output / "stdout.log").open("wb") as out,
                (args.output / "stderr.log").open("wb") as err,
            ):
                process = subprocess.Popen(
                    node_command,
                    cwd=exported,
                    env=synthetic_environment(args.mode),
                    stdout=out,
                    stderr=err,
                )
                record["nodePid"] = process.pid
                (args.output / "startup.json").write_text(json.dumps(record, indent=2) + "\n")
                exit_code = process.wait()
                record["exitCode"] = exit_code
        verify_source(exported, args.manifest, args.manifest_sha256)
    except BaseException as error:
        record["error"] = {"type": type(error).__name__, "message": str(error)}
        raise
    finally:
        record["finished"] = datetime.now(UTC).isoformat()
        (args.output / "completed.json").write_text(
            json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    if exit_code:
        raise subprocess.CalledProcessError(exit_code, node_command)


if __name__ == "__main__":
    main()
