import asyncio
import json
import os
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from bson import json_util
from bson.codec_options import DatetimeConversion
from psycopg import sql
from pymongo import AsyncMongoClient
from sqlalchemy import event

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.documents.pipeline_reader import PostgresMongoDocumentReader
from knowledge_hub.modules.documents.storage_models import DocumentRow

ORIGINAL = json.loads(Path("tests/fixtures/contracts/v5/reader/original.json").read_bytes())
pytestmark = pytest.mark.skipif(
    os.getenv("KH_RUN_STORAGE_DB_TESTS") != "1", reason="dedicated loopback DB opt-in"
)
JSON_OPTIONS = json_util.JSONOptions(
    tz_aware=True, datetime_conversion=DatetimeConversion.DATETIME_AUTO
)


@pytest.fixture
async def reader_database():
    name = "knowledge_hub_v5_reader_py_" + uuid4().hex[:16]
    admin = await asyncio.to_thread(
        psycopg.connect,
        "postgresql://kh_test:local-contract-only@127.0.0.1:55432/knowledge_hub_fastapi_test",
        autocommit=True,
    )
    await asyncio.to_thread(
        admin.execute, sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    )
    settings = Settings(
        _env_file=None,
        postgres_host="127.0.0.1",
        postgres_port=55432,
        postgres_user="kh_test",
        postgres_password="local-contract-only",
        postgres_db=name,
    )
    database = PostgresDatabase(settings)
    mongo = AsyncMongoClient("mongodb://127.0.0.1:57017")
    collection = mongo[name].get_collection("document_content")
    try:
        async with database.engine.begin() as connection:
            await connection.run_sync(lambda sync: DocumentRow.__table__.create(sync))
        async with database.sessions.begin() as session:
            for original in ORIGINAL["postgres"]:
                row = dict(original)
                row["id"] = int(row["id"])
                for key in ("created_at", "updated_at", "publish_time"):
                    if row[key] is not None:
                        row[key] = datetime.fromisoformat(row[key]).replace(tzinfo=None)
                session.add(DocumentRow(**row))
        await collection.insert_many(
            json_util.loads(ORIGINAL["mongoEjson"], json_options=JSON_OPTIONS)
        )
        yield database, collection
    finally:
        await mongo.drop_database(name)
        await mongo.close()
        await database.close()
        await asyncio.to_thread(
            admin.execute, sql.SQL("DROP DATABASE {}").format(sql.Identifier(name))
        )
        await asyncio.to_thread(admin.close)


def metadata(document):
    result = {}
    for key, value in asdict(document).items():
        if key == "content":
            continue
        key = key.split("_")[0] + "".join(part.title() for part in key.split("_")[1:])
        result[key] = (
            value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            if isinstance(value, datetime)
            else value
        )
    return result


async def load(reader, case):
    if case["recipe"]["mode"] == "all":
        return await reader.list_published_documents()
    result = []
    for identity in case["recipe"]["ids"]:
        document = await reader.get_document(identity)
        if document is not None:
            result.append(document)
    return result


@pytest.mark.parametrize("case", ORIGINAL["observations"], ids=lambda item: item["recipe"]["name"])
async def test_original_reader_filters_raw_bson_order_and_failure(case, reader_database):
    database, collection = reader_database
    queries, statements = [], []
    state = SimpleNamespace(calls=0)

    class Collection:
        def __init__(self, underlying):
            self.underlying = underlying
            self.codec_options = underlying.codec_options

        def with_options(self, **kwargs):
            return Collection(self.underlying.with_options(**kwargs))

        async def find_one(self, query):
            queries.append({**query, "_id": str(query["_id"])})
            state.calls += 1
            if case["recipe"].get("failure") and state.calls == 2:
                raise RuntimeError("synthetic second Mongo failure")
            return await self.underlying.find_one(query)

    event.listen(
        database.engine.sync_engine,
        "before_cursor_execute",
        lambda conn, cursor, statement, parameters, context, executemany: statements.append(
            statement
        ),
    )
    reader = PostgresMongoDocumentReader(database, Collection(collection))

    if case["result"]["kind"] == "error":
        with pytest.raises(RuntimeError, match=case["result"]["message"]):
            await load(reader, case)
    else:
        documents = await load(reader, case)
        assert [metadata(item) for item in documents] == [
            item["metadata"] for item in case["documents"]
        ]
        assert [
            json.loads(json_util.dumps(item.content, json_options=json_util.CANONICAL_JSON_OPTIONS))
            for item in documents
        ] == [json.loads(item["contentEjson"]) for item in case["documents"]]
    assert queries == case["mongoQueries"]
    if case["recipe"]["mode"] == "all":
        assert len(statements) == 1
        assert "ORDER BY" not in statements[0].upper()
        assert "LIMIT" not in statements[0].upper()
