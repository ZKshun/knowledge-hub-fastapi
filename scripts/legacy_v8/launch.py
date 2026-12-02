"""Run the fixed original v8 only against explicitly owned synthetic HTTP databases."""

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

SOURCE_COMMIT = "7c36ac86e3860f240c0dc9740177c6d505aaff52"
ROOT = Path(__file__).resolve().parents[2]
DATABASES = {
    "default": (43118, "knowledge_hub_legacy_v8_http", None, 51),
    "email-verify": (43119, "knowledge_hub_legacy_v8_verify", None, 52),
    "regression": (43120, "knowledge_hub_legacy_v8_regression", None, 53),
    "no-review": (43121, "knowledge_hub_legacy_v8_no_review", "false", 54),
}
REDIS_DATABASES = {"default": 1, "email-verify": 2, "regression": 3, "no-review": 4}
BUILD_MANIFEST_SHA256 = "6ab52365968b6d954b318773da02023281b22990bdb6606a80d09902154ced3b"
SECRET = "synthetic-v8-http-secret-local-only"
OWNER = "knowledge-hub v8 HTTP synthetic evidence only"
PG_ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"
MONGO_ADMIN = "mongodb://127.0.0.1:57017/?appName=kh-v8-http-preparation"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_source(exported: Path, manifest_path: Path) -> None:
    if digest(manifest_path) != BUILD_MANIFEST_SHA256:
        raise ValueError("Expected the independently built fixed v8 manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if len(manifest["source_files"]) != 85 or len(manifest["compiled_files"]) != 232:
        raise ValueError("Unexpected source/build tree size")
    if manifest["source_commit"] != SOURCE_COMMIT or (exported / ".env").exists():
        raise ValueError("Expected fixed original v8 without an implicit .env")
    for item in manifest["source_files"] + manifest["compiled_files"]:
        if digest(exported / item["path"]) != item["sha256"]:
            raise ValueError(f"Changed original evidence file: {item['path']}")
    listed = {item["path"] for item in manifest["compiled_files"] if item["path"].endswith(".js")}
    actual = {p.relative_to(exported).as_posix() for p in (exported / "dist").rglob("*.js")}
    required = {
        "dist/auth/auth.controller.js",
        "dist/user/user.controller.js",
        "dist/user/role.controller.js",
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


def prepare_databases(exported: Path, mode: str, *, initialize: bool) -> None:
    database = DATABASES[mode][1]
    subprocess.run(
        [
            "node",
            str(Path(__file__).with_name("redis_owner.cjs")),
            str(exported),
            str(REDIS_DATABASES[mode]),
            database,
            "initialize" if initialize else "verify",
        ],
        check=True,
        timeout=15,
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
            marker = mongo[database]["_v8_http_owner"].find_one({"_id": OWNER})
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
        mongo[database]["_v8_http_owner"].insert_one({"_id": OWNER, "source": SOURCE_COMMIT})


def synthetic_environment(mode: str) -> dict[str, str]:
    port, database, approval, worker = DATABASES[mode]
    environment = os.environ.copy()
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
            "MONGO_URI": f"mongodb://127.0.0.1:57017/{database}?appName=kh-v8-http-{mode}",
            "RUSTFS_ENABLED": "false",
            "RABBITMQ_ENABLED": "false",
            "RABBITMQ_URL": (
                "amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/legacy-v8-http"
            ),
            "ELASTICSEARCH_ENABLED": "false",
            "ELASTICSEARCH_NODE": "http://127.0.0.1:59200",
            "EMBEDDING_API_KEY": "synthetic-v8-local-only",
            "EMBEDDING_BASE_URL": "http://127.0.0.1:58103/v1",
            "EMBEDDING_MODEL": "synthetic-v8",
            "EMBEDDING_DIMENSION": "4",
            "OPENAI_API_KEY": "synthetic-v8-chat-local-only",
            "OPENAI_BASE_URL": "http://127.0.0.1:58104/v1",
            "MODEL_NAME": "qwen-plus",
            "NEO4J_ENABLED": "false",
            "NEO4J_URI": "bolt://127.0.0.1:57687",
            "NEO4J_USER": "neo4j",
            "NEO4J_PASSWORD": "local-graph-contract-only",
            "REQUIRE_EMAIL_VERIFICATION": "true" if mode == "email-verify" else "false",
            "APP_PUBLIC_URL": f"http://127.0.0.1:{port}",
            "REDIS_HOST": "127.0.0.1",
            "REDIS_PORT": "56379",
            "REDIS_PASSWORD": "",
            "REDIS_DB": str(REDIS_DATABASES[mode]),
            "MAIL_HOST": "127.0.0.1",
            "MAIL_PORT": "58108",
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
    parser.add_argument("--node", default="node")
    parser.add_argument("--mode", choices=DATABASES, default="default")
    parser.add_argument("--initialize-databases", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    exported = args.source_export.resolve()
    verify_source(exported, args.manifest)
    if args.output.exists():
        raise ValueError("Startup records must use a new directory")
    node_version = subprocess.check_output([args.node, "--version"], text=True).strip()
    if node_version != "v22.23.2":
        raise ValueError("Expected Node v22.23.2")
    check_port(args.mode)
    prepare_databases(exported, args.mode, initialize=args.initialize_databases)
    args.output.mkdir(parents=True)
    record: dict[str, object] = {
        "source": SOURCE_COMMIT,
        "buildManifestSha256": digest(args.manifest),
        "recipeSha256": digest(Path(__file__)),
        "redisOwnerRecipeSha256": digest(Path(__file__).with_name("redis_owner.cjs")),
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
    if not args.prepare_only:
        with (
            (args.output / "stdout.log").open("wb") as out,
            (args.output / "stderr.log").open("wb") as err,
        ):
            process = subprocess.Popen(
                [args.node, "dist/main.js"],
                cwd=exported,
                env=synthetic_environment(args.mode),
                stdout=out,
                stderr=err,
            )
            record["nodePid"] = process.pid
            (args.output / "startup.json").write_text(json.dumps(record, indent=2) + "\n")
            record["exitCode"] = process.wait()
            record["finished"] = datetime.now(UTC).isoformat()
    (args.output / "completed.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
