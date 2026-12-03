import importlib
import json
import os
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.config import Settings
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.identity import models
from knowledge_hub.modules.identity.service import AuthService
from knowledge_hub.modules.identity.store import PostgresIdentityStore
from tests.support.v8_identity import (
    FIXTURES,
    OBSERVED,
    Replay,
    UnexpectedInfrastructure,
    check_snapshot,
    equal_result,
    expected_order,
    seed,
    trigger,
    value,
    wire,
    wrap_store,
)
from tests.support.v9_permission_legacy import HistoricalPermissionReader, historical_auth_shape


@pytest.fixture
async def v8_postgres():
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
    schema = "kh_v8_identity_" + uuid4().hex
    postgres = PostgresDatabase(settings, schema=schema)
    try:
        async with admin.engine.begin() as connection:
            assert (
                await connection.scalar(text("SELECT current_database()")) == settings.postgres_db
            )
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        initialization = json.loads((FIXTURES / "initialization.json").read_text(encoding="utf-8"))
        async with postgres.engine.begin() as connection:
            for statement in initialization["statements"][:9]:
                await connection.execute(text(statement))
        yield postgres
    finally:
        await postgres.close()
        async with admin.engine.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await admin.close()


def command(kind, raw):
    names = {
        "realName": "real_name",
        "roleCodes": "role_codes",
        "roleCode": "role_code",
        "roleName": "role_name",
        "pageSize": "page_size",
    }
    return kind(**{names.get(k, k): v for k, v in raw.items() if k != "requireEmailVerification"})


async def invoke(users, roles, auth, recipe, record, postgres):
    op = recipe["op"]
    raw_id = recipe.get("id", "101")
    role_id = recipe.get("roleId", raw_id)
    payload = recipe.get("input", {})
    direct = {
        "findEmail": lambda: users.find_by_email(recipe["email"]),
        "registerDirect": lambda: users.register(
            command(models.RegisterCommand, payload),
            require_email_verification=payload.get("requireEmailVerification", models.UNDEFINED),
        ),
        "createUser": lambda: users.create_user(command(models.CreateUserCommand, payload)),
        "updateUser": lambda: users.update_user(raw_id, command(models.UpdateUserCommand, payload)),
        "updateProfile": lambda: users.update_profile(
            raw_id, command(models.UpdateProfileCommand, payload)
        ),
        "deleteUser": lambda: users.delete_user(raw_id),
        "getUserVO": lambda: users.get_user_vo(raw_id),
        "getUserRoleCodes": lambda: users.get_user_role_codes(raw_id),
        "pageUsers": lambda: users.page_users(command(models.UserQuery, recipe.get("query", {}))),
        "replaceRoles": lambda: users.replace_roles(raw_id, recipe["roleCodes"]),
        "listAllRoles": users.list_all_roles,
        "roleList": roles.list_all,
        "roleGet": lambda: roles.get_by_id(role_id),
        "roleCreate": lambda: roles.create(command(models.CreateRoleCommand, payload)),
        "roleUpdate": lambda: roles.update(role_id, command(models.UpdateRoleCommand, payload)),
        "roleDelete": lambda: roles.delete(role_id),
        "activateEmail": lambda: users.activate_email(raw_id),
        "changePassword": lambda: users.change_password(
            raw_id, recipe.get("oldPassword", "synthetic-password"), "synthetic-new-password"
        ),
        "resetPassword": lambda: users.reset_password(raw_id, "synthetic-new-password"),
        "resetPasswordByEmail": lambda: users.reset_password_by_email(
            recipe.get("email", "alice@example.invalid"), "synthetic-new-password"
        ),
        "statistics": lambda: users.get_user_statistics(raw_id),
    }
    if op in direct:
        return await direct[op]()
    if op == "createUserController":
        return await users.get_user_vo(
            await users.create_user(command(models.CreateUserCommand, payload))
        )
    if op == "deleteUserTwice":
        await users.delete_user(raw_id)
        return await users.delete_user(raw_id)
    if op == "replaceRolesController":
        return {
            "userId": raw_id,
            "roleCodes": await users.replace_roles(raw_id, recipe["roleCodes"]),
        }
    if op in {"roleCreateController", "roleUpdateController"}:
        result = (
            await roles.create(command(models.CreateRoleCommand, payload))
            if op == "roleCreateController"
            else await roles.update(role_id, command(models.UpdateRoleCommand, payload))
        )
        output = wire(result)
        if op == "roleCreateController":
            output.pop("status")
        return output
    return await invoke_prior(users, roles, auth, recipe, record, postgres)


async def invoke_prior(users, roles, auth, recipe, record, postgres):
    from tests.integration.identity.test_v7_identity_service_storage import invoke as old_invoke

    op = recipe["op"]
    raw_id = recipe.get("id", "101")
    calls = {
        "build": lambda: users.build_auth_user(raw_id),
        "roles": lambda: users.store.role_codes(raw_id),
        "findUsername": lambda: users.find_by_username(recipe["username"]),
        "reviewers": auth.get_reviewer_ids,
        "touch": lambda: users.touch_last_login(raw_id),
    }
    if op in calls:
        return await calls[op]()
    if op == "warmV8":
        methods = {
            "getUserVO": users.get_user_vo,
            "getUserRoleCodes": users.get_user_role_codes,
            "roleGet": roles.get_by_id,
            "statistics": users.get_user_statistics,
            "replaceRoles": lambda item: users.replace_roles(item, recipe["roleCodes"]),
        }
        call = methods[recipe["target"]]
        for _ in range(7):
            try:
                await call("999")
            except Exception:
                pass
        return await call(raw_id)
    if op == "resetThenRefresh":
        token = next(
            t["token"] for t in record["trace"] if t["kind"] == "controlled-pre-reset-token"
        )
        await users.reset_password("101", "synthetic-new-password")
        return await auth.refresh(token)
    return await old_invoke(users, auth, recipe, record, postgres)


@pytest.mark.parametrize(
    "record",
    [r for r in OBSERVED if not r["input"]["op"].startswith("race")],
    ids=lambda r: r["name"],
)
async def test_fixed_v8_service_and_pg(record, v8_postgres):
    await seed(v8_postgres, record)
    recipe = value(record["input"])
    await trigger(v8_postgres, recipe)
    replay = Replay(record)
    store = PostgresIdentityStore(v8_postgres)
    wrap_store(store, replay, recipe, v8_postgres)
    users = importlib.import_module("knowledge_hub.modules.identity.user_service").UserService(
        permissions=HistoricalPermissionReader(),
        store=store,
        passwords=replay,
        ids=replay,
        clock=replay,
    )
    if recipe.get("deleteAfterCredentials"):
        original = users.validate_credentials

        async def delete_after_credentials(*args):
            result = await original(*args)
            async with v8_postgres.engine.begin() as connection:
                await connection.execute(text("DELETE FROM kh_user_role WHERE user_id=101"))
                await connection.execute(text("DELETE FROM kh_user WHERE id=101"))
            return result

        users.validate_credentials = delete_after_credentials
    roles = importlib.import_module("knowledge_hub.modules.identity.role_service").RoleService(
        store=store, ids=replay
    )
    infrastructure = UnexpectedInfrastructure()
    auth = AuthService(
        users=users,
        tokens=replay,
        access_expires=recipe.get("accessExpires", "2h"),
        refresh_expires=recipe.get("refreshExpires", "7d"),
        email=infrastructure,
        activation=infrastructure,
        reset_codes=infrastructure,
        require_email_verification=False,
        random=lambda: 0.5,
    )
    async with v8_postgres.engine.connect() as connection:
        lower = await connection.scalar(text("SELECT clock_timestamp()"))
    expected = record["outcome"]
    result = None
    if expected["ok"]:
        result = await invoke(users, roles, auth, recipe, record, v8_postgres)
    else:
        with pytest.raises(Exception) as caught:
            await invoke(users, roles, auth, recipe, record, v8_postgres)
        error = expected["error"]
        if "code" in error:
            assert isinstance(caught.value, DBAPIError)
            assert caught.value.orig.sqlstate == error["code"]
        else:
            assert str(caught.value) == error["message"]
    await replay.drain()
    async with v8_postgres.engine.connect() as connection:
        upper = await connection.scalar(text("SELECT clock_timestamp()"))
    if expected["ok"]:
        equal_result(
            {"$undefined": True}
            if result is None and expected["value"] == {"$undefined": True}
            else historical_auth_shape(wire(result)),
            expected["value"],
            record,
            lower,
            upper,
        )
    assert replay.events == expected_order(record)
    assert replay.used_ids == replay.ids
    await check_snapshot(v8_postgres, record, lower, upper)
