"""Replay the 75 historical inputs/before-states on the isolated original v7 instance."""

import argparse
import copy
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import psycopg
from bson import ObjectId
from psycopg import sql
from psycopg.rows import dict_row
from pymongo import MongoClient

from scripts.legacy_v1.database import BIGINT_COLUMNS, encode
from scripts.legacy_v7.http_support import mint
from scripts.legacy_v7.launch import (
    ROOT,
    digest,
    prepare_databases,
    verify_source,
)
from scripts.legacy_v7.launch import (
    SOURCE_COMMIT as SOURCE,
)

DATABASE = "knowledge_hub_legacy_v7_regression"
APP_NAME = "kh-v7-http-regression"
LEGACY = ROOT / "tests/fixtures/contracts/v1"


class RegressionDatabase:
    def __init__(self) -> None:
        self.pg = psycopg.connect(
            host="127.0.0.1",
            port=55432,
            user="kh_test",
            password="local-contract-only",
            dbname=DATABASE,
            autocommit=True,
            row_factory=dict_row,
        )
        if self.pg.execute("SELECT current_database() AS name").fetchone() != {"name": DATABASE}:
            raise ValueError("Refusing to operate outside the exclusive regression database")
        self.mongo: MongoClient[dict[str, Any]] = MongoClient(
            f"mongodb://127.0.0.1:57017/{DATABASE}?appName=kh-v7-regression-capture",
            serverSelectionTimeoutMS=5000,
        )
        self.collection = self.mongo[DATABASE].document_content
        if self.collection.database.name != DATABASE:
            raise ValueError("Unexpected Mongo database")

    def seed(self, before: dict[str, Any]) -> None:
        # This database is exclusively allocated to this synthetic replay; never another DB/schema.
        self.pg.execute("DELETE FROM kh_document_review")
        self.pg.execute("DELETE FROM kh_document")
        self.collection.delete_many({})
        for row in before["postgres"]:
            values = dict(row)
            for key in BIGINT_COLUMNS:
                if values[key] is not None:
                    values[key] = int(values[key])
            for key in ("created_at", "updated_at", "publish_time"):
                if values[key] is not None:
                    values[key] = datetime.fromisoformat(values[key])
            columns = list(values)
            query = sql.SQL("INSERT INTO kh_document ({}) VALUES ({})").format(
                sql.SQL(",").join(map(sql.Identifier, columns)),
                sql.SQL(",").join(sql.Placeholder() for _ in columns),
            )
            self.pg.execute(query, [values[key] for key in columns])
        for row in before["mongo"]:
            values = dict(row)
            values["_id"] = ObjectId(values["_id"])
            for key in ("createdAt", "updatedAt"):
                values[key] = datetime.fromisoformat(values[key]).replace(tzinfo=UTC)
            self.collection.insert_one(values)

    def snapshot(self) -> dict[str, object]:
        rows = self.pg.execute("SELECT * FROM kh_document ORDER BY id").fetchall()
        return {
            "postgres": [
                {
                    key: str(value)
                    if key in BIGINT_COLUMNS and value is not None
                    else encode(value)
                    for key, value in row.items()
                }
                for row in rows
            ],
            "mongo": [
                {key: encode(value) for key, value in row.items()}
                for row in self.collection.find().sort("_id", 1)
            ],
        }

    def failpoint(self, command: str) -> None:
        state = self.mongo.admin.command({"getParameter": 1, "failpoint.failCommand": 1})[
            "failpoint.failCommand"
        ]
        if state["mode"] != 0:
            raise ValueError("Another failCommand is active; refusing to overwrite it")
        self.mongo.admin.command(
            {
                "configureFailPoint": "failCommand",
                "mode": {"times": 1},
                "data": {
                    "failCommands": [command],
                    "errorCode": 2,
                    "errorLabels": [],
                    "appName": APP_NAME,
                },
            }
        )

    def clear_own_failpoint(self) -> None:
        state = self.mongo.admin.command({"getParameter": 1, "failpoint.failCommand": 1})[
            "failpoint.failCommand"
        ]
        if state.get("data", {}).get("appName") == APP_NAME:
            self.mongo.admin.command({"configureFailPoint": "failCommand", "mode": "off"})

    def close(self) -> None:
        self.clear_own_failpoint()
        self.mongo.close()
        self.pg.close()


def before_state(
    index: int, records: list[tuple[Path, dict[str, Any]]], documents: dict[str, str]
) -> dict[str, Any]:
    before: dict[str, Any] = copy.deepcopy(
        records[index - 1][1]["state"] if index else {"postgres": [], "mongo": []}
    )
    name = records[index][0].stem
    if name.startswith("028_"):
        before["mongo"] = [
            row for row in before["mongo"] if row["documentId"] != documents["missing"]
        ]
    if name.startswith("075_"):
        for row in before["postgres"]:
            if row["id"] in {documents["full"], documents["archived"]}:
                row["created_at"] = "2099-01-01T00:00:00.000000"
    return before


def capture(output: Path) -> None:
    if output.exists():
        raise ValueError("Use a new destination")
    source_path = ROOT / ".local/v7-source-build-manifest.json"
    verify_source(ROOT / ".local/legacy-v7", source_path)
    prepare_databases(ROOT / ".local/legacy-v7", "regression", initialize=False)
    source = {"path": source_path.name, "sha256": digest(source_path)}
    records = [
        (path, json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(LEGACY.glob("[0-9]*.json"))
    ]
    documents = {
        path.stem.split("_create_", 1)[1]: case["response"]["body"]["id"]
        for path, case in records
        if "_create_" in path.stem and case["response"]["status"] == 201
    }
    database = RegressionDatabase()
    output.mkdir(parents=True)
    files = []
    try:
        token = mint({"sub": "1000000000000000001", "type": "access", "iat": 1})
        with httpx.Client(
            base_url="http://127.0.0.1:43115",
            trust_env=False,
            timeout=30,
            headers={"Authorization": "Bearer " + token},
        ) as client:
            if client.get("/").text != "Hello World!":
                raise ValueError("Unexpected original app")
            actor_response = client.get("/auth/me")
            actor_response.raise_for_status()
            actor = actor_response.json()
            assert actor["userId"] == "1000000000000000001" and actor["roles"] == [
                "ROLE_ADMIN",
                "ROLE_REVIEWER",
            ]
            for index, (path, original) in enumerate(records):
                before = before_state(index, records, documents)
                database.seed(before)
                if database.snapshot() != before:
                    raise ValueError(f"Seed changed historical state: {path.name}")
                command = {"068": "insert", "070": "update", "073": "update", "074": "delete"}.get(
                    path.stem[:3]
                )
                if command:
                    database.failpoint(command)
                request = original["request"]
                try:
                    response = client.request(
                        request["method"],
                        request["path"].format_map(documents),
                        json=request["body"],
                    )
                finally:
                    if command:
                        database.clear_own_failpoint()
                record = {
                    "legacyInputSha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "request": request,
                    "before": before,
                    "response": {
                        "status": response.status_code,
                        "contentType": response.headers.get("content-type"),
                        "body": response.json(),
                        "bodyHex": response.content.hex(),
                    },
                    "state": database.snapshot(),
                }
                target = output / path.name
                target.write_text(
                    json.dumps(record, ensure_ascii=True, indent=2) + "\n", encoding="utf-8"
                )
                files.append(
                    {"file": path.name, "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
                )
                if (index + 1) % 10 == 0:
                    print(f"Captured {index + 1}/{len(records)}", flush=True)
    finally:
        database.close()
    manifest = {
        "sourceCommit": SOURCE,
        "sourceManifest": source,
        "database": DATABASE,
        "mongoFailureAppName": APP_NAME,
        "actor": actor,
        "authorization": "Bearer " + token,
        "sourceInputs": {
            str(path.relative_to(ROOT)).replace("\\", "/"): digest(path) for path, _ in records
        },
        "sharedRecipes": {
            name: digest(ROOT / name)
            for name in (
                "scripts/legacy_v7/launch.py",
                "scripts/legacy_v7/http_support.py",
                "scripts/legacy_v1/database.py",
            )
        },
        "recipeSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "records": files,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Captured {len(files)} real original v7 responses with both storage snapshots")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    capture(parser.parse_args().output)


if __name__ == "__main__":
    main()
