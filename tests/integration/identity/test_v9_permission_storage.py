"""402 frozen original observations exercised against real PostgreSQL."""

import asyncio
import json
import os
from dataclasses import fields
from uuid import uuid4

import pytest
from sqlalchemy import event, text

from knowledge_hub.core.config import Settings
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.identity import permission_models as models
from knowledge_hub.modules.identity.permission_service import PermissionService
from knowledge_hub.modules.identity.permission_store import PostgresPermissionStore
from knowledge_hub.modules.identity.role_service import RoleService
from knowledge_hub.modules.identity.service import AuthService
from knowledge_hub.modules.identity.store import PostgresIdentityStore
from knowledge_hub.modules.identity.user_service import UserService
from tests.support.v8_identity import UnexpectedInfrastructure
from tests.support.v9_permission_replay import (
    FIXTURES,
    OBSERVED,
    Replay,
    check_error,
    check_snapshot,
    equal_result,
    expected_order,
    setup,
    wire,
    wrap_store,
)


@pytest.fixture
async def v9_permission_postgres():
    if os.environ.get("KH_RUN_STORAGE_DB_TESTS") != "1":
        pytest.skip("Requires isolated PostgreSQL and KH_RUN_STORAGE_DB_TESTS=1")
    settings = Settings(
        _env_file=None,
        postgres_host="127.0.0.1",
        postgres_port=55432,
        postgres_user="kh_test",
        postgres_password="local-contract-only",
        postgres_db="knowledge_hub_fastapi_test",
    )
    admin = PostgresDatabase(settings)
    schema = "knowledge_hub_legacy_v9_permissions_" + uuid4().hex[:16]
    postgres = PostgresDatabase(settings, schema=schema)
    try:
        async with admin.engine.begin() as connection:
            assert (
                await connection.scalar(text("SELECT current_database()")) == settings.postgres_db
            )
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        initialization = json.loads((FIXTURES / "initialization.json").read_text(encoding="utf-8"))
        async with postgres.engine.begin() as connection:
            for statement in initialization["statements"]:
                await connection.execute(text(statement))
        yield postgres
    finally:
        await postgres.close()
        async with admin.engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin.close()


def command(kind, raw):
    if not isinstance(raw, dict):
        return raw
    names = {
        "permissionName": "permission_name",
        "permissionCode": "permission_code",
        "permissionType": "permission_type",
        "parentId": "parent_id",
        "menuUrl": "menu_url",
        "apiUrl": "api_url",
        "pageSize": "page_size",
        "permissionIds": "permission_ids",
    }
    allowed = {f.name for f in fields(kind)}
    return kind(**{names.get(k, k): v for k, v in raw.items() if names.get(k, k) in allowed})


async def invoke(permission, users, auth, roles, recipe):
    op = recipe["op"]
    pid, rid, uid = (recipe.get("id", default) for default in ("402", "201", "101"))
    payload = recipe.get("input", UNDEFINED)
    calls = {
        "listAll": permission.list_all,
        "getById": lambda: permission.get_by_id(pid),
        "getChildren": lambda: permission.get_children(recipe.get("id", "401")),
        "create": lambda: permission.create(command(models.CreatePermissionCommand, payload)),
        "update": lambda: permission.update(pid, command(models.UpdatePermissionCommand, payload)),
        "delete": lambda: permission.delete(pid),
        "getTree": permission.get_tree,
        "page": lambda: permission.page(command(models.PermissionQuery, recipe.get("query", {}))),
        "getRolePermissionIds": lambda: permission.get_role_permission_ids(rid),
        "assignRolePermissions": lambda: permission.assign_role_permissions(
            rid, command(models.AssignPermissionIdsCommand, payload)
        ),
        "getUserDirectPermissionIds": lambda: permission.get_user_direct_permission_ids(uid),
        "assignUserPermissions": lambda: permission.assign_user_permissions(
            uid, command(models.AssignPermissionIdsCommand, payload)
        ),
        "getUserPermissionCodes": lambda: permission.get_user_permission_codes(uid),
        "buildAuthUser": lambda: users.build_auth_user(uid),
        "getMe": lambda: auth.get_me(uid),
        "validateCredentials": lambda: users.validate_credentials(
            recipe.get("username", "active"),
            recipe.get("password", "synthetic-v9-permission-password"),
        ),
        "login": lambda: auth.login(
            recipe.get("username", "active"),
            recipe.get("password", "synthetic-v9-permission-password"),
        ),
        "refresh": lambda: auth.refresh("synthetic-valid-refresh"),
        "legacyRoleDelete": lambda: roles.delete(rid),
    }
    if op in calls:
        return await calls[op]()
    if op.endswith("Controller"):
        await users.find_by_id_or_throw(uid)
        if op == "getUserPermissionsController":
            codes = await permission.get_user_permission_codes(uid)
            ids = await permission.get_user_direct_permission_ids(uid)
            return {"userId": uid, "permissionCodes": codes, "directPermissionIds": ids}
        ids = await permission.assign_user_permissions(
            uid, command(models.AssignPermissionIdsCommand, payload)
        )
        return {"userId": uid, "permissionIds": ids}
    if op.startswith("parallel"):
        method, raw_id = (
            (permission.assign_role_permissions, rid)
            if op == "parallelRoleAssign"
            else (permission.assign_user_permissions, uid)
        )
        return await asyncio.gather(
            *(
                method(raw_id, models.AssignPermissionIdsCommand(permission_ids=ids))
                for ids in recipe["sets"]
            ),
            return_exceptions=True,
        )
    raise AssertionError(op)


@pytest.mark.parametrize("record", OBSERVED, ids=lambda r: r["name"])
async def test_original_permission_service_and_pg(record, v9_permission_postgres):
    postgres = v9_permission_postgres
    await setup(postgres, record)
    replay = Replay(record)
    store = PostgresPermissionStore(postgres)
    identity = PostgresIdentityStore(postgres)
    legacy = PostgresIdentityStore(postgres)
    wrap_store(store, replay, postgres)
    wrap_store(identity, replay, postgres)
    wrap_store(legacy, replay, postgres, legacy=True)
    permission = PermissionService(store=store, ids=replay)
    users = UserService(
        store=identity, passwords=replay, ids=replay, clock=replay, permissions=permission
    )
    roles = RoleService(store=legacy, ids=replay)
    infra = UnexpectedInfrastructure()
    auth = AuthService(
        users=users,
        tokens=replay,
        access_expires="2h",
        refresh_expires="7d",
        email=infra,
        activation=infra,
        reset_codes=infra,
        require_email_verification=False,
        random=lambda: 0.5,
    )
    async with postgres.engine.connect() as connection:
        lower = await connection.scalar(text("SELECT clock_timestamp()"))
    statements, commits = [], []

    def capture_sql(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    def capture_commit(connection):
        commits.append(True)

    event.listen(postgres.engine.sync_engine, "before_cursor_execute", capture_sql)
    event.listen(postgres.engine.sync_engine, "commit", capture_commit)
    expected = record["outcome"]
    if expected["ok"]:
        result = await invoke(permission, users, auth, roles, replay.recipe)
    else:
        with pytest.raises(Exception) as caught:
            await invoke(permission, users, auth, roles, replay.recipe)
        check_error(caught.value, expected["error"])
    event.remove(postgres.engine.sync_engine, "before_cursor_execute", capture_sql)
    event.remove(postgres.engine.sync_engine, "commit", capture_commit)
    check_sql_boundaries(record, statements, commits)
    async with postgres.engine.connect() as connection:
        upper = await connection.scalar(text("SELECT clock_timestamp()"))
    parallel = replay.recipe["op"].startswith("parallel")
    if expected["ok"]:
        if parallel:
            check_concurrent_outcome(result, expected, replay)
        else:
            equal_result(
                {"$undefined": True} if result is None else wire(result),
                expected["value"],
                record,
                lower,
                upper,
            )
    original_order = expected_order(record)
    # Query construction is inside the Python store port. In Nest it precedes
    # getManyAndCount; invalid keyword/skip produce no repository terminal call.
    if "permission.getManyAndCount" not in original_order and replay.recipe["op"] == "page":
        replay.events[:] = [v for v in replay.events if v != "permission.getManyAndCount"]
    if parallel:
        assert sorted(replay.events) == sorted(original_order)
    else:
        assert replay.events == original_order
    assert replay.used_ids == replay.ids
    await check_snapshot(postgres, record, lower, upper, replay)


def check_sql_boundaries(record, statements, commits):
    name = record["name"]
    if name in {"normal-buildAuthUser", "normal-getUserPermissionCodes"}:
        assert len(statements) == (5 if name == "normal-buildAuthUser" else 3)
        assert all(sql.startswith("SELECT") for sql in statements)
        assert not commits
    if name == "update-empty":
        assert len(statements) == 2 and all(sql.startswith("SELECT") for sql in statements)
        assert not commits
    if name.startswith("assign-duplicate-generated-id-"):
        table = (
            "kh_role_permission" if name.endswith("assignRolePermissions") else "kh_user_permission"
        )
        assert sum(sql.startswith("INSERT INTO " + table) for sql in statements) == 1
        assert sum("UPDATE " + table + " SET" in sql for sql in statements) == 1
        assert len(commits) == 3  # committed DELETE, INSERT, then PK reload/update
    if name.startswith("assign-trigger-second-"):
        table = (
            "kh_role_permission" if name.endswith("assignRolePermissions") else "kh_user_permission"
        )
        assert sum(sql.startswith("INSERT INTO " + table) for sql in statements) == 2
        assert len(commits) == 2  # DELETE and first save survive the second real PG error


def check_concurrent_outcome(result, expected, replay):
    # A single observed winner is not a scheduling guarantee. Keep the
    # two-DELETE barrier, per-caller successful values and real PG error.
    actual_errors = [v for v in result if isinstance(v, BaseException)]
    original_errors = [v["error"] for v in expected["value"] if v["status"] == "rejected"]
    assert len(actual_errors) == len(original_errors)
    for actual, original in zip(actual_errors, original_errors, strict=True):
        check_error(actual, original)
    for index, actual in enumerate(result):
        if not isinstance(actual, BaseException):
            assert actual == replay.recipe["sets"][index]
    assert replay.barrier_count == 2 and not replay.write_before_barrier
