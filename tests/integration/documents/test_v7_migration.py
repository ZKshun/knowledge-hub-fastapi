import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError

from tests.support.storage import Databases

ROOT = Path(__file__).resolve().parents[3]
ORIGINAL = json.loads(
    (ROOT / "tests/fixtures/contracts/v7/identity/initialization.json").read_text(encoding="utf-8")
)
TABLES = "('kh_user','kh_role','kh_user_role')"
CATALOG = {
    "columns": f"SELECT table_name,column_name,data_type,is_nullable,column_default,character_maximum_length FROM information_schema.columns WHERE table_schema=:schema AND table_name IN {TABLES} ORDER BY table_name,ordinal_position",
    "indexes": f"SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname=:schema AND tablename IN {TABLES} ORDER BY tablename,indexname",
    "constraints": f"SELECT c.relname AS table_name,k.conname,k.contype::text AS contype,pg_get_constraintdef(k.oid) AS definition FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=:schema AND c.relname IN {TABLES} ORDER BY c.relname,k.conname",
}


async def test_identity_schema_and_original_seed_values(databases: Databases) -> None:
    await databases.migrate("0003")
    async with databases.postgres.engine.connect() as connection:
        for name, sql in CATALOG.items():
            result = await connection.execute(text(sql), {"schema": databases.schema})
            actual = [dict(row) for row in result.mappings()]
            if name == "indexes":
                actual = [
                    {**row, "indexdef": row["indexdef"].replace(databases.schema + ".", "public.")}
                    for row in actual
                ]
            assert actual == ORIGINAL["catalog"][name]
        for key, table in (("users", "kh_user"), ("roles", "kh_role"), ("links", "kh_user_role")):
            result = await connection.execute(text(f"SELECT * FROM {table} ORDER BY id"))
            actual = []
            for record in result.mappings():
                row = dict(record)
                for name in tuple(row):
                    if name in ("created_at", "updated_at"):
                        assert row.pop(name) is not None
                    elif name == "id" or name.endswith("_id"):
                        row[name] = str(row[name])
                actual.append(row)
            expected = [
                {
                    name: value
                    for name, value in row.items()
                    if name not in ("created_at", "updated_at")
                }
                for row in ORIGINAL["snapshot"][key]
            ]
            assert actual == expected


async def test_upgrade_preserves_existing_documents_reviews_and_recovery(
    databases: Databases,
) -> None:
    await databases.migrate("0002")
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO kh_document(id,title,content_id) VALUES(7001,'before-auth','body-7001')"
            )
        )
        await connection.execute(
            text("INSERT INTO kh_document_review(id,document_id,before_status) VALUES(7101,7001,0)")
        )
        await connection.execute(
            text(
                "INSERT INTO kh_document_operation(operation_id,document_id,operation_type,state,snapshot,created_at,updated_at) VALUES('00000000-0000-0000-0000-000000007001',7001,'update','prepared','{}',NOW(),NOW())"
            )
        )
        before = {}
        for table in ("kh_document", "kh_document_review", "kh_document_operation"):
            before[table] = [
                dict(row)
                for row in (await connection.execute(text(f"SELECT * FROM {table}"))).mappings()
            ]
    await databases.migrate("0003")
    async with databases.postgres.engine.begin() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0003"
        for table, expected in before.items():
            actual = [
                dict(row)
                for row in (await connection.execute(text(f"SELECT * FROM {table}"))).mappings()
            ]
            assert actual == expected
        await connection.execute(text("DELETE FROM kh_user_role WHERE id=3000000000000000004"))
    await databases.migrate("0003")
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM kh_user_role")) == 3
    async with databases.postgres.engine.begin() as connection:
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes.update(schema=databases.schema)

        def downgrade(sync):
            config.attributes["connection"] = sync
            command.downgrade(config, "0002")

        await connection.run_sync(downgrade)
        assert not await connection.run_sync(lambda sync: inspect(sync).has_table("kh_user"))
        assert (
            await connection.scalar(text("SELECT title FROM kh_document WHERE id=7001"))
            == "before-auth"
        )
    await databases.migrate("0003")
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM kh_user_role")) == 4


@pytest.mark.parametrize("table", ("kh_user", "kh_role", "kh_user_role"))
async def test_unversioned_identity_tables_are_never_adopted(
    databases: Databases, table: str
) -> None:
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(text(f"CREATE TABLE {table}(id BIGINT PRIMARY KEY)"))
        await connection.execute(text(f"INSERT INTO {table} VALUES(7201)"))
    with pytest.raises(RuntimeError, match="unversioned"):
        await databases.migrate("0003")
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text(f"SELECT id FROM {table}")) == 7201
        assert not await connection.run_sync(
            lambda sync: inspect(sync).has_table("alembic_version")
        )


async def test_explicit_upgrade_rolls_back_new_objects_when_existing_role_conflicts(
    databases: Databases,
) -> None:
    await databases.migrate("0002")
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(text("CREATE TABLE kh_role(id BIGINT PRIMARY KEY)"))
        await connection.execute(text("INSERT INTO kh_role VALUES(7301)"))
    with pytest.raises(DBAPIError):
        await databases.migrate("0003")
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0002"
        assert await connection.scalar(text("SELECT id FROM kh_role")) == 7301
        assert not await connection.run_sync(lambda sync: inspect(sync).has_table("kh_user"))
