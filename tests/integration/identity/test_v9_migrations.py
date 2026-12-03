"""Compare the explicit v9 upgrade with the original live catalog and retained rows."""

import json
from datetime import datetime

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import DBAPIError

from scripts.legacy_v9.migration_capture import COLUMNS, CONSTRAINTS, INDEXES
from tests.support.storage import ROOT, Databases

ORIGINAL = json.loads(
    (ROOT / "tests/fixtures/contracts/v9/migration/original-001/observed.json").read_bytes()
)
NEW_TABLES = (
    "kh_permission",
    "kh_role_permission",
    "kh_user_permission",
    "kh_team",
    "kh_team_member",
)
OLD_TABLES = (
    "kh_user",
    "kh_role",
    "kh_user_role",
    "kh_document",
    "kh_document_review",
    "kh_document_operation",
)


async def snapshot(databases: Databases, tables=OLD_TABLES):
    async with databases.postgres.engine.connect() as connection:
        return {
            table: [
                dict(row)
                for row in (
                    await connection.execute(text(f"SELECT * FROM {table} ORDER BY 1"))
                ).mappings()
            ]
            for table in tables
        }


async def table_names(databases: Databases):
    async with databases.postgres.engine.connect() as connection:
        return set(
            await connection.run_sync(
                lambda sync: inspect(sync).get_table_names(schema=databases.schema)
            )
        )


async def downgrade_to_v8(databases: Databases):
    async with databases.postgres.engine.begin() as connection:
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes.update(schema=databases.schema)

        def downgrade(sync):
            config.attributes["connection"] = sync
            command.downgrade(config, "0004")

        await connection.run_sync(downgrade)


def normalize_catalog(rows, kind, schema):
    result = [dict(row) for row in rows if row["table_name"] != "kh_document_operation"]
    if kind == "columns":
        # v8 ALTER appends email_verified; physical position of old columns is not wire.
        for row in result:
            if row["table_name"] not in NEW_TABLES:
                row.pop("ordinal_position")
        result.sort(key=lambda row: (row["table_name"], row["column_name"]))
    elif kind == "indexes":
        for row in result:
            row["definition"] = row["definition"].replace(schema + ".", "public.")
    return result


def normalize_seed(record, started, finished):
    row = dict(record)
    for key in tuple(row):
        if key in ("created_at", "updated_at"):
            assert isinstance(row[key], datetime)
            assert started <= row.pop(key) <= finished
        elif (key == "id" or key.endswith("_id")) and row[key] is not None:
            row[key] = str(row[key])
    return row


async def test_v9_catalog_and_all_seed_values_match_original(databases: Databases):
    async with databases.postgres.engine.connect() as connection:
        started = await connection.scalar(text("SELECT NOW() AT TIME ZONE 'UTC'"))
    await databases.migrate()
    assert await table_names(databases) == {*OLD_TABLES, *NEW_TABLES, "alembic_version"}
    async with databases.postgres.engine.connect() as connection:
        finished = await connection.scalar(text("SELECT NOW() AT TIME ZONE 'UTC'"))
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0005"
        for kind, query in (
            ("columns", COLUMNS),
            ("constraints", CONSTRAINTS),
            ("indexes", INDEXES),
        ):
            query = query.replace("='public'", "=:schema")
            # Internal catalog "char" is bytes in asyncpg and text in psycopg.
            for field in ("contype", "confupdtype", "confdeltype"):
                query = query.replace(f"con.{field} AS", f"con.{field}::text AS")
            rows = (await connection.execute(text(query), {"schema": databases.schema})).mappings()
            actual = [dict(row) for row in rows]
            if kind == "columns":
                assert len(actual) == 100
            elif kind == "indexes":
                assert len(actual) == 26
            assert normalize_catalog(actual, kind, databases.schema) == normalize_catalog(
                ORIGINAL[kind], kind, "public"
            ), kind
        for table, expected_rows in ORIGINAL["seeds"].items():
            raw = (await connection.execute(text(f"SELECT * FROM {table} ORDER BY id"))).mappings()
            actual = [normalize_seed(record, started, finished) for record in raw]
            expected = [
                {
                    key: value
                    for key, value in row.items()
                    if key not in ("created_at", "updated_at")
                }
                for row in expected_rows
            ]
            assert actual == expected, table


async def test_v9_upgrade_and_downgrade_keep_every_existing_row(databases: Databases):
    await databases.migrate("0004")
    async with databases.postgres.engine.begin() as connection:
        for statement in (
            "INSERT INTO kh_user(id,username,password,status,deleted,email_verified) VALUES(9101,'v9-retained','synthetic',0,true,0)",
            "UPDATE kh_user SET email_verified=7 WHERE id=1000000000000000002",
            "UPDATE kh_role SET description='v9 retained',status=0 WHERE id=2000000000000000001",
            "DELETE FROM kh_user_role WHERE id=3000000000000000004",
            "INSERT INTO kh_document(id,title,content_id) VALUES(9201,'before-v9','body-9201')",
            "INSERT INTO kh_document_review(id,document_id,before_status) VALUES(9301,9201,0)",
            "INSERT INTO kh_document_operation(operation_id,document_id,operation_type,state,snapshot,created_at,updated_at) VALUES('00000000-0000-0000-0000-000000009201',9201,'update','prepared','{}',NOW(),NOW())",
        ):
            await connection.execute(text(statement))
    before = await snapshot(databases)
    await databases.migrate()
    assert await table_names(databases) == {*OLD_TABLES, *NEW_TABLES, "alembic_version"}
    assert await snapshot(databases) == before
    first_new = await snapshot(databases, NEW_TABLES)
    await databases.migrate()
    assert await snapshot(databases, NEW_TABLES) == first_new
    await downgrade_to_v8(databases)
    assert await table_names(databases) == {*OLD_TABLES, "alembic_version"}
    assert await snapshot(databases) == before
    await databases.migrate()
    assert await snapshot(databases) == before
    second_new = await snapshot(databases, NEW_TABLES)
    for state in (first_new, second_new):
        for rows in state.values():
            for row in rows:
                row.pop("created_at", None)
                row.pop("updated_at", None)
    assert first_new == second_new


@pytest.mark.parametrize("missing", ("role", "user"))
async def test_v9_missing_referenced_old_seed_rolls_back_without_repair(
    databases: Databases, missing
):
    await databases.migrate("0004")
    async with databases.postgres.engine.begin() as connection:
        if missing == "role":
            await connection.execute(
                text("DELETE FROM kh_user_role WHERE role_id=2000000000000000002")
            )
            await connection.execute(text("DELETE FROM kh_role WHERE id=2000000000000000002"))
        else:
            await connection.execute(
                text("DELETE FROM kh_user_role WHERE user_id=1000000000000000003")
            )
            await connection.execute(text("DELETE FROM kh_user WHERE id=1000000000000000003"))
    before = await snapshot(databases)
    with pytest.raises(DBAPIError) as failure:
        await databases.migrate()
    assert failure.value.orig.sqlstate == "23503"
    assert await snapshot(databases) == before
    assert await table_names(databases) == {*OLD_TABLES, "alembic_version"}
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0004"


@pytest.mark.parametrize("table", NEW_TABLES)
async def test_v9_unversioned_new_table_is_rejected_without_adoption(databases: Databases, table):
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(text(f"CREATE TABLE {table}(id BIGINT PRIMARY KEY)"))
        await connection.execute(text(f"INSERT INTO {table} VALUES(9401)"))
    with pytest.raises(RuntimeError, match="unversioned"):
        await databases.migrate()
    assert await table_names(databases) == {table}
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text(f"SELECT id FROM {table}")) == 9401


async def test_v9_conflicting_new_table_rolls_back_created_objects(databases: Databases):
    await databases.migrate("0004")
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(text("CREATE TABLE kh_team(id BIGINT PRIMARY KEY)"))
        await connection.execute(text("INSERT INTO kh_team VALUES(9402)"))
    before = await snapshot(databases)
    with pytest.raises(DBAPIError) as failure:
        await databases.migrate()
    assert failure.value.orig.sqlstate == "42P07"
    assert await table_names(databases) == {*OLD_TABLES, "kh_team", "alembic_version"}
    assert await snapshot(databases) == before
    async with databases.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT id FROM kh_team")) == 9402
        assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == "0004"


async def test_v9_source_absent_constraints_remain_absent(databases: Databases):
    await databases.migrate()
    async with databases.postgres.engine.begin() as connection:
        # These are valid in the original DDL despite lacking referenced parent/leader rows.
        await connection.execute(
            text(
                "INSERT INTO kh_permission(id,parent_id,permission_name,permission_code,permission_type,status) VALUES(9501,9999,'unrestricted','v9:unrestricted',-1,9)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO kh_team(id,team_name,team_code,leader_id,parent_id,status) VALUES(9502,'a','repeat',9999,9998,9),(9503,'b','repeat',9999,9998,-1)"
            )
        )
        await connection.execute(
            text(
                "INSERT INTO kh_team_member(id,team_id,user_id,member_role) VALUES(9504,9502,1000000000000000001,'custom')"
            )
        )
        assert (
            await connection.scalar(text("SELECT count(*) FROM kh_team WHERE team_code='repeat'"))
            == 2
        )


@pytest.mark.parametrize(
    "statement,sqlstate",
    (
        (
            "INSERT INTO kh_permission(id,permission_name,permission_code,permission_type) VALUES(9601,'duplicate','dashboard',1)",
            "23505",
        ),
        (
            "INSERT INTO kh_role_permission(id,role_id,permission_id) VALUES(9602,2000000000000000002,4000000000000000011)",
            "23505",
        ),
        (
            "INSERT INTO kh_team_member(id,team_id,user_id) VALUES(9603,8000000000000000001,1000000000000000001)",
            "23505",
        ),
        ("DELETE FROM kh_role WHERE id=2000000000000000003", "23503"),
        ("DELETE FROM kh_permission WHERE id=4000000000000000011", "23503"),
        ("DELETE FROM kh_team WHERE id=8000000000000000001", "23503"),
        (
            "INSERT INTO kh_user_permission(id,user_id,permission_id) VALUES(9604,9999,4000000000000000011)",
            "23503",
        ),
        (
            "INSERT INTO kh_permission(id,permission_name,permission_code,permission_type) VALUES(9605,'range','v9:range',32768)",
            "22003",
        ),
        ("INSERT INTO kh_team(id,team_name,parent_id) VALUES(9606,'null',NULL)", "23502"),
    ),
)
async def test_v9_original_constraint_errors(databases: Databases, statement, sqlstate):
    await databases.migrate()
    async with databases.postgres.engine.begin() as connection:
        if statement.startswith("DELETE FROM kh_role "):
            # Prove the new role-permission FK, independently of the older user-role FK.
            await connection.execute(
                text("DELETE FROM kh_user_role WHERE role_id=2000000000000000003")
            )
        if "'duplicate','dashboard'" in statement:
            await connection.execute(
                text("UPDATE kh_permission SET deleted=true WHERE permission_code='dashboard'")
            )
    before = await snapshot(databases, (*OLD_TABLES, *NEW_TABLES))
    with pytest.raises(DBAPIError) as failure:
        async with databases.postgres.engine.begin() as connection:
            await connection.execute(text(statement))
    assert failure.value.orig.sqlstate == sqlstate
    assert await snapshot(databases, (*OLD_TABLES, *NEW_TABLES)) == before
