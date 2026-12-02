import importlib
import json
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.models import NewLinkValues, NewUserValues

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/contracts/v7/identity"
OBSERVED = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))


def decoded(value):
    if isinstance(value, dict) and value == {"$undefined": True}:
        return UNDEFINED
    if isinstance(value, dict) and "$date" in value:
        return datetime.fromisoformat(value["$date"].replace("Z", "+00:00")).replace(tzinfo=None)
    return value


async def seed(postgres, record):
    async with postgres.engine.begin() as connection:
        for name, table in [("roles", "kh_role"), ("users", "kh_user"), ("links", "kh_user_role")]:
            for row in record["before"][name]:
                columns = ",".join(row)
                parameters = ",".join(":" + key for key in row)
                await connection.execute(
                    text(f"INSERT INTO {table}({columns}) VALUES({parameters})"),
                    {
                        key: int(value) if key in {"id", "user_id", "role_id"} else decoded(value)
                        for key, value in row.items()
                    },
                )


def store(postgres):
    module = importlib.import_module("knowledge_hub.modules.identity.store")
    return module.PostgresIdentityStore(postgres)


def sqlstate(error):
    return getattr(error.orig, "sqlstate", None)


@pytest.mark.parametrize(
    "record",
    [r for r in OBSERVED if r["input"]["op"] in {"build", "roles", "findUsername", "reviewers"}],
    ids=lambda r: r["name"],
)
async def test_raw_queries_match_original_pg(identity_postgres, record):
    await seed(identity_postgres, record)
    subject = store(identity_postgres)
    recipe = record["input"]
    expected = record["outcome"]
    raw_id = decoded(recipe.get("id", "101"))

    async def invoke():
        if recipe["op"] == "roles":
            return await subject.role_codes(raw_id)
        if recipe["op"] == "reviewers":
            return await subject.user_ids_by_role_code("ROLE_REVIEWER")
        if recipe["op"] == "findUsername":
            return await subject.find_user_by_username(decoded(recipe["username"]))
        return await subject.find_user_by_id(raw_id)

    if not expected["ok"] and "code" in expected["error"]:
        with pytest.raises(DBAPIError) as caught:
            await invoke()
        assert sqlstate(caught.value) == expected["error"]["code"]
        return
    result = await invoke()
    if recipe["op"] in {"roles", "reviewers"}:
        assert result == expected["value"]
    elif recipe["op"] == "findUsername":
        source = expected["value"]
        assert (result.id if result is not None else None) == (source["id"] if source else None)
    elif not expected["ok"] and expected["error"].get("status") == 404:
        assert result is None
    else:
        assert result is not None
        assert result.id == "101" and result.status == recipe.get("status", 1)
        if expected["ok"]:
            assert await subject.role_codes(raw_id) == expected["value"]["roles"]


@pytest.mark.parametrize(
    "record", [r for r in OBSERVED if r["input"]["op"] == "touch"], ids=lambda r: r["name"]
)
async def test_touch_keeps_original_criteria_and_affected_zero(identity_postgres, record):
    await seed(identity_postgres, record)
    subject = store(identity_postgres)
    source = next(item for item in record["trace"] if item.get("stage") == "user.update")
    when = decoded(source["args"][1]["lastLoginAt"])
    raw_id = decoded(record["input"].get("id", "101"))
    expected = record["outcome"]
    if not expected["ok"]:
        with pytest.raises(Exception) as caught:
            await subject.touch_last_login(raw_id, when)
        if "code" in expected["error"]:
            assert sqlstate(caught.value) == expected["error"]["code"]
        else:
            assert str(caught.value) == expected["error"]["message"]
        return
    await subject.touch_last_login(raw_id, when)
    async with identity_postgres.engine.connect() as connection:
        row = (
            await connection.execute(
                text("SELECT last_login_at,updated_at FROM kh_user WHERE id=101")
            )
        ).one()
    expected_last = decoded(record["after"]["users"][0]["last_login_at"])
    assert row.last_login_at == expected_last
    if expected_last is not None:
        assert row.updated_at > decoded(record["before"]["users"][0]["updated_at"])


@pytest.mark.parametrize(
    "name",
    [
        "register-normal",
        "register-colliding-user-id-updates-existing",
        "assign-colliding-link-id-updates-existing",
        "assign-new",
    ],
)
async def test_save_loads_existing_id_before_insert_or_update(identity_postgres, name):
    record = next(item for item in OBSERVED if item["name"] == name)
    await seed(identity_postgres, record)
    subject = store(identity_postgres)
    stage = "user.save" if name.startswith("register") else "link.save"
    values = next(
        t["args"][0] for t in record["trace"] if t.get("kind") == "call" and t.get("stage") == stage
    )
    if stage == "user.save":
        await subject.save_new_user(
            NewUserValues(
                id=values["id"],
                username=values["username"],
                password=values["password"],
                email=values["email"],
                real_name=values["realName"],
                status=values["status"],
            )
        )
        expected = next(row for row in record["after"]["users"] if row["id"] == values["id"])
        actual = await subject.find_user_by_id(values["id"])
        assert actual.username == expected["username"] and actual.password == expected["password"]
        assert actual.real_name == expected["real_name"] and actual.email == expected["email"]
        if values["id"] == "101":
            assert actual.created_at.replace(tzinfo=None) == decoded(expected["created_at"])
    else:
        await subject.save_new_link(
            NewLinkValues(id=values["id"], user_id=values["userId"], role_id=values["roleId"])
        )
        actual = await subject.find_user_role(values["userId"], values["roleId"])
        assert actual.id == values["id"]


@pytest.mark.parametrize("method", ["find_user_by_id", "role_codes", "find_user_role"])
async def test_invalid_bigint_still_fails_after_repeated_empty_lookup(identity_postgres, method):
    subject = store(identity_postgres)
    call = getattr(subject, method)
    args = ("999", "201") if method == "find_user_role" else ("999",)
    for _ in range(8):
        await call(*args)
    for raw, code in [("a/b", "22P02"), ("9223372036854775808", "22003")]:
        with pytest.raises(DBAPIError) as caught:
            await call(raw, "201") if method == "find_user_role" else await call(raw)
        assert sqlstate(caught.value) == code
