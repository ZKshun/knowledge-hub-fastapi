"""Real dedicated PG/Mongo replay of the original v6 metadata adapter observations."""

import asyncio
import json
import os
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from bson import Code, ObjectId, json_util
from psycopg import sql
from pymongo import AsyncMongoClient
from sqlalchemy import event, select

from knowledge_hub.core.config import Settings
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.documents.storage_models import DocumentRow, OperationRow
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore

ROOT = Path("tests/fixtures/contracts/v6/documents")
ORIGINAL = json.loads((ROOT / "metadata.json").read_bytes())
SOURCE = {item["id"]: item for item in ORIGINAL["observations"]}
STAMP = datetime(2025, 1, 2, 3, 4, 5, 678000, tzinfo=UTC)
IDENTITY = DocumentId("9007199254741003")
pytestmark = pytest.mark.skipif(
    os.getenv("KH_RUN_STORAGE_DB_TESTS") != "1", reason="isolated DB opt-in"
)


@pytest.fixture
async def metadata_database():
    name = "knowledge_hub_v6_document_py_" + uuid4().hex[:16]
    admin = await asyncio.to_thread(
        psycopg.connect,
        "postgresql://kh_test:local-contract-only@127.0.0.1:55432/knowledge_hub_fastapi_test",
        autocommit=True,
    )
    await asyncio.to_thread(
        admin.execute, sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    )
    database = PostgresDatabase(
        Settings(
            _env_file=None,
            postgres_host="127.0.0.1",
            postgres_port=55432,
            postgres_user="kh_test",
            postgres_password="local-contract-only",
            postgres_db=name,
        )
    )
    mongo = AsyncMongoClient("mongodb://127.0.0.1:57017")
    collection = mongo[name].get_collection("document_content")
    try:
        async with database.engine.begin() as connection:
            await connection.run_sync(lambda sync: DocumentRow.__table__.create(sync))
            await connection.run_sync(lambda sync: OperationRow.__table__.create(sync))
        async with database.sessions.begin() as session:
            session.add(
                DocumentRow(
                    id=int(IDENTITY),
                    title="Synthetic metadata",
                    content_id="6b0e8a52ae01e5cdcb0dc19d",
                    status=9,
                    created_at=STAMP.replace(tzinfo=None),
                    updated_at=STAMP.replace(tzinfo=None),
                )
            )
        await collection.insert_one(
            {
                "_id": ObjectId("6b0e8a52ae01e5cdcb0dc19d"),
                "documentId": IDENTITY,
                "content": Code("raw code"),
                "contentLength": 8,
                "contentSummary": "raw code",
                "version": 7,
                "deleted": False,
                "createdAt": STAMP,
                "updatedAt": STAMP,
            }
        )
        yield database, collection, PostgresMongoDocumentStore(database, collection)
    finally:
        await mongo.drop_database(name)
        await mongo.close()
        await database.close()
        await asyncio.to_thread(
            admin.execute, sql.SQL("DROP DATABASE {}").format(sql.Identifier(name))
        )
        await asyncio.to_thread(admin.close)


def tagged(document):
    result = {}
    for field, value in asdict(document).items():
        key = field.split("_")[0] + "".join(part.title() for part in field.split("_")[1:])
        result[key] = (
            {
                "$date": value.astimezone(UTC)
                .isoformat(timespec="milliseconds")
                .replace("+00:00", "Z")
            }
            if isinstance(value, datetime)
            else value
        )
    return result


async def test_v6_document_metadata_raw_status_id_and_missing(metadata_database):
    _, _, store = metadata_database
    actual = await store.get_metadata(DocumentId("000" + IDENTITY))
    assert tagged(actual) == SOURCE["metadata-raw9"]["value"]
    assert await store.get_metadata(DocumentId("9007199254741999")) is None
    # New loose path must not globally make the accepted old CRUD enum conversion loose.
    with pytest.raises(ValueError):
        await store.get(IDENTITY)


async def test_v6_document_metadata_content_keeps_code_and_does_not_write(metadata_database):
    database, collection, store = metadata_database
    before = await collection.find_one({"documentId": IDENTITY})
    statements = []
    event.listen(
        database.engine.sync_engine,
        "before_cursor_execute",
        lambda conn, cursor, statement, parameters, context, executemany: statements.append(
            statement
        ),
    )
    content = await store.load_publication_content("6b0e8a52ae01e5cdcb0dc19d")
    assert type(content) is Code
    assert json.loads(json_util.dumps(content)) == json.loads(SOURCE["raw-code"]["ejson"])
    assert statements == []
    assert await collection.find_one({"documentId": IDENTITY}) == before


async def test_v6_document_save_metadata_diffs_then_commits_without_mongo_or_journal(
    metadata_database,
):
    database, collection, store = metadata_database
    before = await collection.find_one({"documentId": IDENTITY})
    current = await store.get_metadata(IDENTITY)
    started = datetime.now(UTC)
    saved = await store.save_metadata(current, replace(current, title="Changed metadata", status=2))
    finished = datetime.now(UTC)
    expected = dict(SOURCE["save-metadata"]["value"])
    actual = tagged(saved)
    expected.pop("updatedAt")
    actual.pop("updatedAt")
    assert actual == expected
    assert started <= saved.updated_at <= finished
    async with database.sessions() as session:
        row = await session.get(DocumentRow, int(IDENTITY))
        assert row.title == "Changed metadata" and row.status == 2
        assert row.updated_at == saved.updated_at.replace(tzinfo=None)
        assert list(await session.scalars(select(OperationRow))) == []
    assert await collection.find_one({"documentId": IDENTITY}) == before
