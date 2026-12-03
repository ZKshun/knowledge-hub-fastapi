"""Original service outcomes/order over real PG; SDK ports replay separately tested raw SDK observations."""

from dataclasses import fields, is_dataclass
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.models import RegisterCommand
from knowledge_hub.modules.identity.service import AuthService, UserService
from tests.integration.identity.test_v7_identity_store import (
    OBSERVED,
    decoded,
    seed,
    sqlstate,
    store,
)
from tests.support.v8_identity_ports import unused_verification_arguments
from tests.support.v9_permission_legacy import HistoricalPermissionReader, historical_auth_shape

RECORDS = [
    r
    for r in OBSERVED
    if r["input"]["op"] in {"register", "assign", "login", "refresh", "meSequence", "warmInvalid"}
]
NAMES = {
    "user_id": "userId",
    "real_name": "realName",
    "access_token": "accessToken",
    "refresh_token": "refreshToken",
    "token_type": "tokenType",
    "expires_in": "expiresIn",
    "user_info": "userInfo",
}


def value(item):
    if isinstance(item, dict):
        special = decoded(item)
        return {k: value(v) for k, v in item.items()} if special is item else special
    if isinstance(item, list):
        return [value(v) for v in item]
    return item


def wire(item):
    if is_dataclass(item):
        return {
            NAMES.get(field.name, field.name): wire(getattr(item, field.name))
            for field in fields(item)
            if not (
                field.name == "email_verification_required"
                and getattr(item, field.name) is UNDEFINED
            )
        }
    if isinstance(item, list):
        return [wire(v) for v in item]
    return item


class ReplayedSdkError(Exception):
    pass


class Replay:
    def __init__(self, record):
        self.record = record
        self.events = []
        self.ids = [t["value"] for t in record["trace"] if t["kind"] == "id"]
        self.used_ids = []
        updates = [
            t
            for t in record["trace"]
            if t.get("kind") == "call" and t.get("stage") == "user.update"
        ]
        self.when = (
            value(updates[0]["args"][1]["lastLoginAt"])
            if updates
            else datetime(2024, 1, 2, tzinfo=UTC)
        )

    def next_id(self):
        result = self.ids[len(self.used_ids)]
        self.used_ids.append(result)
        self.events.append("id")
        return result

    def now(self):
        return self.when

    def observed_return(self, stage):
        matches = [
            t for t in self.record["trace"] if t.get("kind") == "return" and t.get("stage") == stage
        ]
        if not matches:
            raise ReplayedSdkError(self.record["outcome"]["error"]["message"])
        return value(matches[0]["value"])

    def expected_call(self, stage):
        return next(
            t for t in self.record["trace"] if t.get("kind") == "call" and t.get("stage") == stage
        )

    async def hash(self, password, rounds):
        self.events.append("hash")
        assert [password, rounds] == value(self.expected_call("hash")["args"])
        return self.observed_return("hash")

    async def compare(self, password, encoded):
        self.events.append("compare")
        assert [password, encoded] == value(self.expected_call("compare")["args"])
        return self.observed_return("compare")

    def sign(self, payload, *, expires_in):
        stage = "sign." + payload["type"]
        self.events.append(stage)
        call = self.expected_call(stage)
        assert payload == value(call["payload"])
        assert expires_in == value(call["options"]["expiresIn"])
        return self.observed_return(stage)

    def verify(self, token):
        self.events.append("verify")
        assert token == self.expected_call("verify")["token"]
        return self.observed_return("verify")


STAGES = {
    "user.save": "save_new_user",
    "link.save": "save_new_link",
    "role.findOne": "find_role_by_code",
    "link.findOne": "find_user_role",
    "user.update": "touch_last_login",
    "roles.query": "role_codes",
}


def expected_order(record):
    # Same-input v8 original retains every old step and adds email duplicate lookup.
    import json
    from pathlib import Path

    records = json.loads(
        (
            Path(__file__).resolve().parents[2] / "fixtures/contracts/v8/identity/observed.json"
        ).read_text(encoding="utf-8")
    )
    record = next(item for item in records if item["name"] == record["name"])
    result = []
    for event in record["trace"]:
        if event["kind"] == "id":
            result.append("id")
        if event["kind"] != "call":
            continue
        stage = event["stage"]
        if stage.endswith(".create"):
            continue
        if stage == "user.findOne":
            result.append(
                "find_user_by_username"
                if "username" in event["args"][0]["where"]
                else "find_user_by_email"
                if "email" in event["args"][0]["where"]
                else "find_user_by_id"
            )
        else:
            result.append(STAGES.get(stage, stage))
    return result


def wrap_store(subject, replay, recipe):
    fail_at = STAGES.get(recipe.get("fail"), recipe.get("fail"))
    if fail_at == "user.findOne":
        fail_at = "find_user_by_id"
    for name in [
        "find_user_by_username",
        "find_user_by_email",
        "find_user_by_id",
        "role_codes",
        "save_new_user",
        "find_role_by_code",
        "find_user_role",
        "save_new_link",
        "touch_last_login",
    ]:
        original = getattr(subject, name)

        async def call(*args, _original=original, _name=name, **kwargs):
            replay.events.append(_name)
            if fail_at == _name:
                raise RuntimeError("synthetic " + recipe["fail"] + " failure")
            return await _original(*args, **kwargs)

        setattr(subject, name, call)


async def trigger(postgres, recipe):
    if "trigger" not in recipe:
        return
    async with postgres.engine.begin() as connection:
        await connection.execute(
            text(
                "CREATE FUNCTION identity_probe_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic identity write failure'; END $$"
            )
        )
        action = "UPDATE" if recipe["trigger"] == "user-update" else "INSERT"
        table = "kh_user_role" if recipe["trigger"] == "link-insert" else "kh_user"
        await connection.execute(
            text(
                f"CREATE TRIGGER identity_probe_failure BEFORE {action} ON {table} FOR EACH ROW EXECUTE FUNCTION identity_probe_failure()"
            )
        )


async def invoke(users, auth, recipe, record, postgres):
    operation = recipe["op"]
    if operation == "register":
        payload = recipe.get("input", {"username": "new-user", "password": "synthetic-password"})
        return await auth.register(
            RegisterCommand(
                **{("real_name" if k == "realName" else k): v for k, v in payload.items()}
            )
        )
    if operation == "assign":
        return await users.assign_role(recipe.get("id", "101"), recipe.get("roleCode", "ROLE_USER"))
    if operation == "login":
        return await auth.login(
            recipe.get("username", "alice"), recipe.get("password", "synthetic-password")
        )
    if operation == "refresh":
        token = next(t["token"] for t in record["trace"] if t["kind"] == "refresh-input")
        return await auth.refresh(token)
    if operation == "meSequence":
        actor = await auth.build_auth_user(recipe.get("id", "101"))
        changes = {
            "disable": "UPDATE kh_user SET status=0 WHERE id=101",
            "delete": "UPDATE kh_user SET deleted=true WHERE id=101",
            "role-disable": "UPDATE kh_role SET status=0 WHERE id=203",
        }
        if recipe.get("changeBetweenReads") in changes:
            async with postgres.engine.begin() as connection:
                await connection.execute(text(changes[recipe["changeBetweenReads"]]))
        return await auth.get_me(actor.user_id)
    if operation == "warmInvalid":
        method = (
            users.store.role_codes if recipe.get("target") == "roles" else users.build_auth_user
        )
        for _ in range(7):
            try:
                await method("999")
            except Exception:
                pass
        return await method(recipe["id"])
    raise AssertionError(operation)


async def check_snapshot(postgres, record, lower, upper):
    async with postgres.engine.connect() as connection:
        for key, table in [("users", "kh_user"), ("roles", "kh_role"), ("links", "kh_user_role")]:
            actual = (
                (await connection.execute(text(f"SELECT * FROM {table} ORDER BY id")))
                .mappings()
                .all()
            )
            expected = record["after"][key]
            previous = {row["id"]: row for row in record["before"][key]}
            assert len(actual) == len(expected)
            for row, source in zip(actual, expected, strict=True):
                if key == "users":
                    assert row.email_verified == 1
                    row = {
                        column: item for column, item in row.items() if column != "email_verified"
                    }
                assert set(row) == set(source)
                for field, raw in source.items():
                    observed = row[field]
                    if field in {"id", "user_id", "role_id"}:
                        assert str(observed) == raw
                    elif isinstance(raw, dict) and "$date" in raw:
                        original_date = decoded(raw)
                        changed = (
                            source["id"] not in previous or raw != previous[source["id"]][field]
                        )
                        if field in {"created_at", "updated_at"} and changed:
                            assert lower <= observed.replace(tzinfo=UTC) <= upper
                        else:
                            assert (
                                observed.replace(microsecond=observed.microsecond // 1000 * 1000)
                                == original_date
                            )
                    else:
                        assert observed == raw


@pytest.mark.parametrize("record", RECORDS, ids=lambda r: r["name"])
async def test_original_identity_service_over_real_postgres(identity_postgres, record, monkeypatch):
    await seed(identity_postgres, record)
    recipe = value(record["input"])
    await trigger(identity_postgres, recipe)
    replay = Replay(record)
    subject = store(identity_postgres)
    wrap_store(subject, replay, recipe)
    users = UserService(
        permissions=HistoricalPermissionReader(),
        store=subject,
        passwords=replay,
        ids=replay,
        clock=replay,
    )
    if recipe.get("deleteAfterCredentials"):
        original = users.validate_credentials

        async def after_credentials(*args):
            result = await original(*args)
            async with identity_postgres.engine.begin() as connection:
                await connection.execute(text("DELETE FROM kh_user_role WHERE user_id=101"))
                await connection.execute(text("DELETE FROM kh_user WHERE id=101"))
            return result

        monkeypatch.setattr(users, "validate_credentials", after_credentials)
    auth = AuthService(
        users=users,
        tokens=replay,
        access_expires=recipe.get("accessExpires", "2h"),
        refresh_expires=recipe.get("refreshExpires", "7d"),
        **unused_verification_arguments(),
    )
    async with identity_postgres.engine.connect() as connection:
        lower = await connection.scalar(text("SELECT clock_timestamp()"))
    expected = record["outcome"]
    if expected["ok"]:
        result = await invoke(users, auth, recipe, record, identity_postgres)
        assert historical_auth_shape(wire(result)) == (
            None if expected["value"] == {"$undefined": True} else expected["value"]
        )
    else:
        with pytest.raises(Exception) as caught:
            await invoke(users, auth, recipe, record, identity_postgres)
        if "code" in expected["error"]:
            assert isinstance(caught.value, DBAPIError)
            assert sqlstate(caught.value) == expected["error"]["code"]
        else:
            assert str(caught.value) == expected["error"]["message"]
    async with identity_postgres.engine.connect() as connection:
        upper = await connection.scalar(text("SELECT clock_timestamp()"))
    assert replay.events == expected_order(record)
    assert replay.used_ids == replay.ids
    await check_snapshot(identity_postgres, record, lower, upper)
