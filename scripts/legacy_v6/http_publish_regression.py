"""Re-observe unchanged v3/v4 inputs with fixed v6 HTTP, real stores, captured channel wire."""

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import httpx
import psycopg
from bson import ObjectId, json_util
from bson.codec_options import DatetimeConversion
from psycopg import sql
from pymongo import MongoClient

from scripts.legacy_v6.http_capture import ROOT, SOURCE, verify_source
from scripts.legacy_v6.launch import synthetic_environment

DATABASE = "knowledge_hub_legacy_v6_regression"
NODE = "D:/lxs-software/nodejs/node.exe"
JSON_OPTIONS = json_util.JSONOptions(datetime_conversion=DatetimeConversion.DATETIME_AUTO)


class Stores:
    def __init__(self) -> None:
        self.pg = psycopg.connect(
            host="127.0.0.1",
            port=55432,
            user="kh_test",
            password="local-contract-only",
            dbname=DATABASE,
            autocommit=True,
        )
        if self.pg.execute("SELECT current_database()").fetchone() != (DATABASE,):
            raise ValueError("Unexpected PG target")
        self.mongo: MongoClient[dict[str, Any]] = MongoClient(
            f"mongodb://127.0.0.1:57017/{DATABASE}",
            serverSelectionTimeoutMS=5000,
        )
        self.collection = self.mongo[DATABASE].document_content.with_options(
            codec_options=self.mongo[DATABASE].document_content.codec_options.with_options(
                datetime_conversion=DatetimeConversion.DATETIME_AUTO,
            )
        )
        self.pg.execute("DROP TRIGGER IF EXISTS v6_probe_reject ON kh_document")
        self.pg.execute("DROP FUNCTION IF EXISTS v6_probe_reject()")

    def seed(self, identity: str, mongo_id: ObjectId, before: dict[str, Any], reject: bool) -> None:
        self.pg.execute("DROP TRIGGER IF EXISTS v6_probe_reject ON kh_document")
        self.pg.execute("DROP FUNCTION IF EXISTS v6_probe_reject()")
        self.pg.execute("DELETE FROM kh_document_review WHERE document_id=%s", (identity,))
        self.pg.execute("DELETE FROM kh_document WHERE id=%s", (identity,))
        self.collection.delete_many({"$or": [{"_id": mongo_id}, {"documentId": identity}]})
        row = before["postgres"]
        if row is not None:
            values = dict(row)
            for key in ("created_at", "updated_at", "publish_time"):
                if values[key] is not None:
                    values[key] = datetime.fromisoformat(values[key])
            columns = list(values)
            query = sql.SQL("INSERT INTO kh_document ({}) VALUES ({})").format(
                sql.SQL(",").join(map(sql.Identifier, columns)),
                sql.SQL(",").join(sql.Placeholder() for _ in columns),
            )
            self.pg.execute(query, [values[key] for key in columns])
        if before["mongo"] is not None:
            self.collection.insert_one(before["mongo"])
        if reject:
            self.pg.execute("""CREATE FUNCTION v6_probe_reject() RETURNS trigger
                LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic-publish-update-failure'; END $$""")
            self.pg.execute(
                sql.SQL(
                    "CREATE TRIGGER v6_probe_reject BEFORE UPDATE ON kh_document FOR EACH ROW WHEN (OLD.id={}) EXECUTE FUNCTION v6_probe_reject()"
                ).format(sql.Literal(int(identity)))
            )

    def snapshot(self, identity: str, mongo_id: ObjectId) -> dict[str, Any]:
        row = self.pg.execute(
            "SELECT to_jsonb(d)::text FROM kh_document d WHERE id=%s", (identity,)
        ).fetchone()
        return {
            "postgres": json.loads(row[0]) if row else None,
            "mongo": self.collection.find_one({"_id": mongo_id}),
        }

    def close(self) -> None:
        self.pg.execute("DROP TRIGGER IF EXISTS v6_probe_reject ON kh_document")
        self.pg.execute("DROP FUNCTION IF EXISTS v6_probe_reject()")
        self.mongo.close()
        self.pg.close()


def capture(output: Path) -> None:
    if output.exists():
        raise ValueError("Use a new evidence destination")
    source = verify_source()
    environment = synthetic_environment("no-review")
    environment.update(POSTGRES_DB=DATABASE, MONGO_URI=f"mongodb://127.0.0.1:57017/{DATABASE}")
    host = Path(__file__).with_name("http_publish_host.cjs")
    records: dict[str, list[dict[str, Any]]] = {"v3": [], "v4": []}
    stores = Stores()
    process = subprocess.Popen(
        [NODE, str(host), str(ROOT / ".local/legacy-v6")],
        cwd=ROOT / ".local/legacy-v6",
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    assert process.stdout is not None and process.stdin is not None
    try:
        ready = json.loads(process.stdout.readline())
        if not ready.get("ready"):
            raise ValueError("Original host failed to start")
        with httpx.Client(
            base_url=f"http://127.0.0.1:{ready['port']}", trust_env=False, timeout=15
        ) as client:
            v3 = ROOT / "tests/fixtures/contracts/v3/publish/original"
            labels = json.loads((v3 / "manifest.json").read_bytes())["cases"]
            v4 = ROOT / "tests/fixtures/contracts/v4/publish/http.json"
            old_v4 = json.loads(v4.read_bytes())["observations"]
            inputs = [("v3", label, v3 / (label + ".json"), None) for label in labels]
            inputs.extend(("v4", case["name"], v4, case) for case in old_v4)
            for group, name, old_path, prior_case in inputs:
                original = cast(
                    dict[str, Any],
                    prior_case or json_util.loads(old_path.read_bytes(), json_options=JSON_OPTIONS),
                )
                if group == "v3":
                    identity, mongo_id = original["document_id"], original["mongo_id"]
                    before = original["before"]
                    reject = bool(original["recipe"]["seed"].get("reject_update"))
                    request = original["request"]
                    raw = original["recipe"].get("body_utf8", "").encode()
                    headers = original["recipe"].get("headers", {})
                else:
                    identity, mongo_id = original["documentId"], ObjectId(original["contentId"])
                    before = {
                        "postgres": original["before"]["postgres"],
                        "mongo": json_util.loads(
                            original["before"]["mongoEjson"], json_options=JSON_OPTIONS
                        ),
                    }
                    reject = False
                    request = original["request"]
                    raw = (
                        json.dumps(request["body"]).encode() if request["body"] is not None else b""
                    )
                    headers = (
                        {"content-type": "application/json"} if request["body"] is not None else {}
                    )
                stores.seed(identity, mongo_id, before, reject)
                started = datetime.now(UTC).isoformat()
                response = client.request(
                    request["method"], request["path"], content=raw, headers=headers
                )
                ended = datetime.now(UTC).isoformat()
                process.stdin.write("messages\n")
                process.stdin.flush()
                messages = json.loads(process.stdout.readline())["messages"]
                current = {
                    **original,
                    "legacyLabel": name,
                    "legacyInputSha256": hashlib.sha256(old_path.read_bytes()).hexdigest(),
                    "response": {
                        "status": response.status_code,
                        "contentType": response.headers.get("content-type"),
                        "bodyHex": response.content.hex(),
                    },
                    "started_at": started,
                    "ended_at": ended,
                    "messages": messages,
                }
                after = stores.snapshot(identity, mongo_id)
                current["after"] = (
                    after
                    if group == "v3"
                    else {
                        "postgres": after["postgres"],
                        "mongoEjson": json_util.dumps(
                            after["mongo"], json_options=json_util.CANONICAL_JSON_OPTIONS
                        ),
                    }
                )
                records[group].append(current)
                if len(records[group]) % 10 == 0:
                    print(f"{group}: {len(records[group])}", flush=True)
    finally:
        process.stdin.write("close\n")
        process.stdin.flush()
        try:
            _, error = process.communicate(timeout=15)
            if process.returncode != 0:
                raise RuntimeError("Original capture host failed: " + error)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            stores.close()
    record = {
        "sourceCommit": SOURCE,
        "sourceManifest": source,
        "requireApproval": "false",
        "kind": "real-Nest-HTTP-PG-Mongo-controlled-confirmed-channel",
        "recipes": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(__file__), host)
        },
        "observations": records,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json_util.dumps(
            record, ensure_ascii=True, indent=2, json_options=json_util.CANONICAL_JSON_OPTIONS
        )
        + "\n",
        encoding="utf-8",
    )
    print({key: len(value) for key, value in records.items()})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    capture(parser.parse_args().output)


if __name__ == "__main__":
    main()
