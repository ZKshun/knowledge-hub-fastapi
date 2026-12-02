"""Run the fixed original v8 only against explicitly owned synthetic full-pipeline resources."""

import argparse
import hashlib
import json
import os
import socket
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg
from psycopg import sql
from pymongo import MongoClient

from scripts.legacy_v8.launch import synthetic_environment as http_environment
from scripts.legacy_v8.launch import verify_source as verify_source

SOURCE_COMMIT = "7c36ac86e3860f240c0dc9740177c6d505aaff52"
ROOT = Path(__file__).resolve().parents[2]
DATABASES = {
    "default": (43122, "knowledge_hub_legacy_v8_pipeline", None, "55"),
    "no-review": (43123, "knowledge_hub_legacy_v8_pipeline_no_review", "false", "56"),
}
VHOSTS = {"default": "legacy-v8-pipeline", "no-review": "legacy-v8-pipeline-no-review"}
REDIS_DATABASES = {"default": 13, "no-review": 14}
SECRET = "synthetic-v8-pipeline-secret-local-only"
OWNER = "knowledge-hub v8 pipeline synthetic evidence only"
PG_ADMIN = "postgresql://kh_test:local-contract-only@127.0.0.1:55432/postgres"
MONGO_ADMIN = "mongodb://127.0.0.1:57017/?appName=kh-v8-pipeline-preparation"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
            str(Path(__file__).with_name("pipeline_redis_owner.cjs")),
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
            marker = mongo[database]["_v8_pipeline_owner"].find_one({"_id": OWNER})
            if row != (OWNER,) or marker is None:
                raise ValueError(
                    "Both pipeline databases must have their explicit ownership marker"
                )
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
        mongo[database]["_v8_pipeline_owner"].insert_one({"_id": OWNER, "source": SOURCE_COMMIT})


def prepare_vhost(mode: str, *, initialize: bool) -> None:
    name = VHOSTS[mode]
    with httpx.Client(
        base_url="http://127.0.0.1:55673/api",
        auth=("kh_pipeline", "local-pipeline-contract-only"),
        trust_env=False,
    ) as client:
        response = client.get("/vhosts/" + name)
        if initialize:
            if response.status_code != 404:
                raise ValueError("Pipeline vhost already exists or broker preflight failed")
            client.put("/vhosts/" + name, json={"description": OWNER}).raise_for_status()
            client.put(
                "/permissions/" + name + "/kh_pipeline",
                json={"configure": ".*", "write": ".*", "read": ".*"},
            ).raise_for_status()
        else:
            response.raise_for_status()
            if response.json().get("description") != OWNER:
                raise ValueError("Pipeline vhost is not owned by this capture")


def synthetic_environment(mode: str) -> dict[str, str]:
    port, database, approval, worker = DATABASES[mode]
    environment = http_environment(mode)
    environment.update(
        {
            "PORT": str(port),
            "POSTGRES_DB": database,
            "MONGO_URI": f"mongodb://127.0.0.1:57017/{database}?appName=kh-v8-pipeline-{mode}",
            "SNOWFLAKE_WORKER_ID": worker,
            "RABBITMQ_ENABLED": "true",
            "RABBITMQ_URL": f"amqp://kh_pipeline:local-pipeline-contract-only@127.0.0.1:55672/{VHOSTS[mode]}",
            "ELASTICSEARCH_ENABLED": "true",
            "ELASTICSEARCH_NODE": "http://127.0.0.1:59200",
            "NEO4J_ENABLED": "true",
            "NEO4J_URI": "bolt://127.0.0.1:57687",
            "JWT_SECRET": SECRET,
            "REDIS_DB": str(REDIS_DATABASES[mode]),
            "REQUIRE_EMAIL_VERIFICATION": "true",
            "APP_PUBLIC_URL": f"http://127.0.0.1:{port}",
        }
    )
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
    prepare_vhost(args.mode, initialize=args.initialize_databases)
    args.output.mkdir(parents=True)
    record: dict[str, object] = {
        "source": SOURCE_COMMIT,
        "buildManifestSha256": digest(args.manifest),
        "recipeSha256": digest(Path(__file__)),
        "sharedLaunchSha256": digest(Path(__file__).with_name("launch.py")),
        "redisOwnerSha256": digest(Path(__file__).with_name("pipeline_redis_owner.cjs")),
        "redisDatabase": REDIS_DATABASES[args.mode],
        "node": node_version,
        "mode": args.mode,
        "port": DATABASES[args.mode][0],
        "database": DATABASES[args.mode][1],
        "worker": DATABASES[args.mode][3],
        "vhost": VHOSTS[args.mode],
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
