"""v8 adds exactly the source email verification column without recreating identity."""

import json

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.support.storage import ROOT, Databases


async def snapshot(databases: Databases):
    async with databases.postgres.engine.connect() as connection:
        return {
            table: [
                dict(row)
                for row in (
                    await connection.execute(text(f"SELECT * FROM {table} ORDER BY 1"))
                ).mappings()
            ]
            for table in (
                "kh_user",
                "kh_role",
                "kh_user_role",
                "kh_document",
                "kh_document_review",
                "kh_document_operation",
            )
        }


async def test_v8_upgrade_preserves_every_existing_row_and_default(databases: Databases):
    await databases.migrate("0003")
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO kh_user(id,username,password,status,deleted) VALUES(8101,'v8-old-disabled','synthetic',0,true)"
            )
        )
        await connection.execute(text("DELETE FROM kh_user_role WHERE id=3000000000000000004"))
        await connection.execute(
            text("UPDATE kh_role SET description='retained custom' WHERE id=2000000000000000001")
        )
        await connection.execute(
            text(
                "INSERT INTO kh_document(id,title,content_id) VALUES(8201,'before-v8','body-8201')"
            )
        )
        await connection.execute(
            text("INSERT INTO kh_document_review(id,document_id,before_status) VALUES(8301,8201,0)")
        )
        await connection.execute(
            text(
                "INSERT INTO kh_document_operation(operation_id,document_id,operation_type,state,snapshot,created_at,updated_at) VALUES('00000000-0000-0000-0000-000000008201',8201,'update','prepared','{}',NOW(),NOW())"
            )
        )
    before = await snapshot(databases)
    await databases.migrate("0004")
    after = await snapshot(databases)
    assert [row.pop("email_verified") for row in after["kh_user"]] == [1] * 4
    assert before == after
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0004"
        row = (
            await connection.execute(
                text(
                    "SELECT data_type,is_nullable,column_default FROM information_schema.columns WHERE table_schema=:schema AND table_name='kh_user' AND column_name='email_verified'"
                ),
                {"schema": databases.schema},
            )
        ).one()
        assert tuple(row) == ("smallint", "NO", "1")
    await databases.migrate("0004")
    stable = await snapshot(databases)
    for row in stable["kh_user"]:
        row.pop("email_verified")
    assert stable == before


async def test_v8_downgrade_only_removes_added_column(databases: Databases):
    await databases.migrate("0004")
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(
            text(
                "UPDATE kh_user SET email_verified=9,real_name='retained name' WHERE id=1000000000000000001"
            )
        )
    before = await snapshot(databases)
    for row in before["kh_user"]:
        row.pop("email_verified")
    async with databases.postgres.engine.begin() as connection:
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes["schema"] = databases.schema

        def downgrade(sync):
            config.attributes["connection"] = sync
            command.downgrade(config, "0003")

        await connection.run_sync(downgrade)
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0003"
    assert await snapshot(databases) == before
    await databases.migrate("0004")
    after = await snapshot(databases)
    assert [row.pop("email_verified") for row in after["kh_user"]] == [1] * 3
    assert after == before


async def test_v8_conflicting_column_is_not_adopted_or_stamped(databases: Databases):
    await databases.migrate("0003")
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(
            text("ALTER TABLE kh_user ADD COLUMN email_verified TEXT DEFAULT 'unowned'")
        )
    before = await snapshot(databases)
    with pytest.raises(DBAPIError):
        await databases.migrate("0004")
    assert await snapshot(databases) == before
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0003"


async def test_v8_smallint_range_null_and_email_not_unique(databases: Databases):
    await databases.migrate("0004")
    for value in (0, 1, 9, -32768, 32767):
        async with databases.postgres.engine.begin() as connection:
            await connection.execute(
                text("UPDATE kh_user SET email_verified=:value,email='shared@synthetic.invalid'"),
                {"value": value},
            )
            assert await connection.scalar(text("SELECT min(email_verified) FROM kh_user")) == value
    for value in (None, 32768, -32769):
        with pytest.raises(DBAPIError):
            async with databases.postgres.engine.begin() as connection:
                await connection.execute(
                    text("UPDATE kh_user SET email_verified=:value"), {"value": value}
                )


async def test_v8_matches_original_catalog_and_seed_values(databases: Databases):
    original = json.loads(
        (ROOT / "tests/fixtures/contracts/v8/identity/initialization.json").read_text(
            encoding="utf-8"
        )
    )
    await databases.migrate("0004")
    tables = "('kh_user','kh_role','kh_user_role')"
    queries = {
        "columns": f"SELECT table_name,column_name,data_type,is_nullable,column_default,character_maximum_length FROM information_schema.columns WHERE table_schema=:schema AND table_name IN {tables} ORDER BY table_name,ordinal_position",
        "indexes": f"SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname=:schema AND tablename IN {tables} ORDER BY tablename,indexname",
        "constraints": f"SELECT c.relname AS table_name,k.conname,k.contype::text AS contype,pg_get_constraintdef(k.oid) AS definition FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=:schema AND c.relname IN {tables} ORDER BY c.relname,k.conname",
    }
    async with databases.postgres.engine.connect() as connection:
        for kind, sql in queries.items():
            actual = [
                dict(row)
                for row in (
                    await connection.execute(text(sql), {"schema": databases.schema})
                ).mappings()
            ]
            expected = original["catalog"][kind]
            if kind == "columns":
                # Explicit ALTER appends the new column; physical ordinal is not an API contract.
                actual = sorted(actual, key=lambda row: (row["table_name"], row["column_name"]))
                expected = sorted(expected, key=lambda row: (row["table_name"], row["column_name"]))
                assert len(actual) == 21
            if kind == "indexes":
                actual = [
                    {**row, "indexdef": row["indexdef"].replace(databases.schema + ".", "public.")}
                    for row in actual
                ]
                assert len(actual) == 7
            assert actual == expected
        for key, table in (("users", "kh_user"), ("roles", "kh_role"), ("links", "kh_user_role")):
            actual = []
            for record in (
                await connection.execute(text(f"SELECT * FROM {table} ORDER BY id"))
            ).mappings():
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
                for row in original["snapshot"][key]
            ]
            assert actual == expected


async def test_original_create_if_absent_does_not_upgrade_v7(databases: Databases):
    original = json.loads(
        (ROOT / "tests/fixtures/contracts/v8/identity/initialization.json").read_text(
            encoding="utf-8"
        )
    )
    await databases.migrate("0003")
    async with databases.postgres.engine.begin() as connection:
        for statement in original["statements"]:
            await connection.execute(text(statement))
        count = await connection.scalar(
            text(
                "SELECT count(*) FROM information_schema.columns WHERE table_schema=:schema AND table_name='kh_user' AND column_name='email_verified'"
            ),
            {"schema": databases.schema},
        )
        assert count == 0
    await databases.migrate("0004")
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT min(email_verified) FROM kh_user")) == 1
