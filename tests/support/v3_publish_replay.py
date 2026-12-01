"""Replay original synthetic publish rows in each test's isolated Python schema."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from bson import json_util
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy import text

from knowledge_hub.modules.documents.storage_models import DocumentRow
from tests.support.storage import Databases
from tests.support.v3_publish_evidence import checked_artifact

EVIDENCE = Path(__file__).parents[1] / "fixtures/contracts/v3/publish/original"
MANIFEST = json.loads((EVIDENCE / "manifest.json").read_bytes())
LABELS: list[str] = MANIFEST["cases"]


def observation(label: str) -> tuple[dict[str, Any], dict[str, Any]]:
    record = json_util.loads(
        checked_artifact(EVIDENCE, label + ".json", MANIFEST["files"][label + ".json"])
    )
    response = json.loads(
        checked_artifact(
            EVIDENCE, label + ".response.bin", MANIFEST["files"][label + ".response.bin"]
        )
    )
    return cast(dict[str, Any], record), cast(dict[str, Any], response)


async def seed(storage: Databases, record: dict[str, Any]) -> None:
    before = record["before"]
    if before["postgres"] is not None:
        values = dict(before["postgres"])
        for key in ("created_at", "updated_at", "publish_time"):
            if values[key] is not None:
                values[key] = datetime.fromisoformat(values[key])
        async with storage.postgres.sessions() as session:
            session.add(DocumentRow(**values))
            await session.commit()
    if before["mongo"] is not None:
        collection = cast(AsyncCollection[dict[str, object]], storage.collection)
        await collection.insert_one(before["mongo"])
    if record["recipe"]["seed"].get("reject_update"):
        async with storage.postgres.engine.begin() as connection:
            await connection.execute(
                text("""CREATE FUNCTION reject_publish() RETURNS trigger
                LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic-publish-update-failure'; END $$""")
            )
            await connection.execute(
                text("""CREATE TRIGGER reject_publish BEFORE UPDATE ON kh_document
                FOR EACH ROW EXECUTE FUNCTION reject_publish()""")
            )


async def snapshot(storage: Databases, record: dict[str, Any]) -> dict[str, Any]:
    async with storage.postgres.sessions() as session:
        row = await session.scalar(
            text("SELECT to_jsonb(d)::text FROM kh_document d WHERE id=:id"),
            {"id": int(record["document_id"])},
        )
    return {
        "postgres": json.loads(row) if row else None,
        "mongo": await storage.collection.find_one({"_id": record["mongo_id"]}),
    }


def instant(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def check_result(
    record: dict[str, Any],
    expected: dict[str, Any],
    actual: dict[str, Any],
    after: dict[str, Any],
    started: datetime,
    ended: datetime,
) -> None:
    original_pg, previous_pg = record["after"]["postgres"], record["before"]["postgres"]
    pg = after["postgres"]
    want_pg = dict(original_pg) if original_pg is not None else None
    want_response = dict(expected)
    for column, wire in (("publish_time", "publishTime"), ("updated_at", "updatedAt")):
        if (
            original_pg is not None
            and previous_pg is not None
            and original_pg[column] != previous_pg[column]
        ):
            assert pg is not None
            timestamp = instant(pg[column])
            assert started.timestamp() - 2 <= timestamp.timestamp() <= ended.timestamp() + 2
            assert want_pg is not None
            want_pg[column] = pg[column]
            if wire in want_response:
                assert instant(actual[wire]) == timestamp.replace(
                    microsecond=timestamp.microsecond // 1000 * 1000
                )
                want_response[wire] = actual[wire]
    assert json.dumps(actual, sort_keys=True) == json.dumps(want_response, sort_keys=True), (
        actual,
        want_response,
    )
    assert pg == want_pg, (pg, want_pg)
    # PyMongo's configured tz_aware option differs from json_util.loads; BSON
    # instants are compared canonically, without dropping any stored field.
    assert json_util.dumps(
        after["mongo"], json_options=json_util.CANONICAL_JSON_OPTIONS, sort_keys=True
    ) == json_util.dumps(
        record["after"]["mongo"], json_options=json_util.CANONICAL_JSON_OPTIONS, sort_keys=True
    )
