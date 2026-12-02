"""Fixed-v8 identity replay helpers; old fixture bytes are never projected or replaced."""

import asyncio
import json
from collections import Counter
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text

from knowledge_hub.core.json_values import UNDEFINED, number_text
from knowledge_hub.modules.identity.models import RegistrationResult
from tests.integration.identity.test_v7_identity_service_storage import Replay as V7Replay
from tests.integration.identity.test_v7_identity_service_storage import value

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v8/identity"
OBSERVED = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))
TABLES = (
    ("roles", "kh_role"),
    ("users", "kh_user"),
    ("links", "kh_user_role"),
    ("documents", "kh_document"),
)


def camel(name):
    head, *tail = name.split("_")
    return head + "".join(part.title() for part in tail)


def wire(item):
    if isinstance(item, float):
        return json.loads(number_text(item))
    if item is UNDEFINED:
        return {"$undefined": True}
    if isinstance(item, datetime):
        return {
            "$date": item.replace(tzinfo=UTC)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z")
        }
    if is_dataclass(item):
        return {
            camel(field.name): wire(getattr(item, field.name))
            for field in fields(item)
            if not (
                isinstance(item, RegistrationResult)
                and field.name == "email_verification_required"
                and getattr(item, field.name) is UNDEFINED
            )
        }
    if isinstance(item, list):
        return [wire(v) for v in item]
    if isinstance(item, dict):
        return {k: wire(v) for k, v in item.items()}
    return item


async def seed(postgres, record):
    async with postgres.engine.begin() as connection:
        for key, table in TABLES:
            for row in record["before"][key]:
                await connection.execute(
                    text(
                        f"INSERT INTO {table}({','.join(row)}) VALUES({','.join(':' + k for k in row)})"
                    ),
                    {
                        k: int(v)
                        if k
                        in {
                            "id",
                            "user_id",
                            "role_id",
                            "author_id",
                            "team_id",
                            "category_id",
                            "create_by",
                            "update_by",
                        }
                        and v is not None
                        else value(v)
                        for k, v in row.items()
                    },
                )


class Replay(V7Replay):
    def __init__(self, record):
        super().__init__(record)
        self.calls = Counter()
        self.pending = set()

    def observed_return(self, stage):
        self.calls[stage] += 1
        matches = [
            t for t in self.record["trace"] if t.get("kind") == "return" and t.get("stage") == stage
        ]
        if self.calls[stage] <= len(matches):
            return value(matches[self.calls[stage] - 1]["value"])
        raise RuntimeError(self.record["outcome"]["error"]["message"])

    async def drain(self):
        while self.pending:
            await asyncio.gather(*tuple(self.pending), return_exceptions=True)


class UnexpectedInfrastructure:
    def __getattr__(self, name):
        raise AssertionError(f"Identity-only original recipe did not call infrastructure {name}")


STAGES = {
    "find_user_by_username": "user.findOne",
    "find_user_by_email": "user.findOne",
    "find_user_by_id": "user.findOne",
    "find_role_by_id": "role.findOne",
    "find_role_by_code": "role.findOne",
    "find_user_role": "link.findOne",
    "save_new_user": "user.save",
    "save_user": "user.save",
    "save_new_link": "link.save",
    "save_role": "role.save",
    "role_codes": "roles.query",
    "user_ids_by_role_code": "roles.query",
    "touch_last_login": "user.update",
    "enabled_roles_by_codes": "role.find",
    "list_enabled_roles": "role.find",
    "query_users": "user.getManyAndCount",
    "delete_user_links": "link.delete",
    "count_role_links": "link.count",
    "remove_role": "role.remove",
    "count_authored_documents": "document.count",
    "sum_authored_document_metrics": "document.getRawOne",
}


def wrap_store(subject, replay, recipe, postgres):
    counts = Counter()
    for name, stage in STAGES.items():
        if not hasattr(subject, name):
            continue
        original = getattr(subject, name)

        async def call(*args, _original=original, _stage=stage, **kwargs):
            task = asyncio.current_task()
            replay.pending.add(task)
            try:
                replay.events.append(_stage)
                counts[_stage] += 1
                occurrence = counts[_stage]
                fail_at = recipe.get("failAt", {})
                if recipe.get("fail") == _stage or (
                    fail_at.get("stage") == _stage and fail_at.get("call") == occurrence
                ):
                    raise RuntimeError(f"synthetic {_stage} failure")
                if _stage == "document.getRawOne" and "rawSum" in recipe:
                    result = recipe["rawSum"]
                else:
                    result = await _original(*args, **kwargs)
                after = recipe.get("after", {})
                if after.get("stage") == _stage and after.get("call", 1) == occurrence:
                    async with postgres.engine.begin() as connection:
                        for statement in after["sql"]:
                            await connection.execute(text(statement))
                return result
            finally:
                replay.pending.discard(task)

        setattr(subject, name, call)


def expected_order(record):
    return [
        "id" if t["kind"] == "id" else t["stage"]
        for t in record["trace"]
        if t["kind"] == "id"
        or t["kind"] == "call"
        and not t["stage"].endswith(".create")
        and t["stage"] != "document.getRawMany"
    ]


async def trigger(postgres, recipe):
    if "trigger" not in recipe:
        return
    table, action = recipe["trigger"].split("-")
    table = {"user": "kh_user", "link": "kh_user_role", "role": "kh_role"}[table]
    async with postgres.engine.begin() as connection:
        await connection.execute(
            text(
                "CREATE FUNCTION identity_probe_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic identity write failure'; END $$"
            )
        )
        await connection.execute(
            text(
                f"CREATE TRIGGER identity_probe_failure BEFORE {action.upper()} ON {table} FOR EACH ROW EXECUTE FUNCTION identity_probe_failure()"
            )
        )


def equal_result(actual, expected, record, lower, upper):
    if isinstance(expected, dict) and "$date" in expected:
        assert isinstance(actual, dict) and set(actual) == {"$date"}
        original = value(expected).replace(tzinfo=UTC)
        if original.year == 2024:
            assert actual == expected
        else:
            observed = value(actual).replace(tzinfo=UTC)
            assert lower.replace(microsecond=lower.microsecond // 1000 * 1000) <= observed <= upper
        return
    if isinstance(expected, dict):
        assert isinstance(actual, dict) and actual.keys() == expected.keys(), (actual, expected)
        for key in expected:
            equal_result(actual[key], expected[key], record, lower, upper)
    elif isinstance(expected, list):
        assert isinstance(actual, list) and len(actual) == len(expected)
        for a, e in zip(actual, expected, strict=True):
            equal_result(a, e, record, lower, upper)
    else:
        assert actual == expected, (actual, expected)
        if isinstance(expected, bool) or isinstance(actual, bool):
            assert type(actual) is type(expected)
        if isinstance(expected, str):
            assert isinstance(actual, str)


async def check_snapshot(postgres, record, lower, upper):
    async with postgres.engine.connect() as connection:
        for key, table in TABLES:
            actual = (
                (await connection.execute(text(f"SELECT * FROM {table} ORDER BY id")))
                .mappings()
                .all()
            )
            expected = record["after"][key]
            previous = {r["id"]: r for r in record["before"][key]}
            assert len(actual) == len(expected), key
            for row, source in zip(actual, expected, strict=True):
                assert set(row) == set(source)
                for field, raw in source.items():
                    observed = row[field]
                    if (
                        field
                        in {
                            "id",
                            "user_id",
                            "role_id",
                            "author_id",
                            "team_id",
                            "category_id",
                            "create_by",
                            "update_by",
                        }
                        and raw is not None
                    ):
                        assert str(observed) == raw
                    elif isinstance(raw, dict) and "$date" in raw:
                        changed = (
                            source["id"] not in previous or raw != previous[source["id"]][field]
                        )
                        if (
                            field in {"created_at", "updated_at"}
                            and changed
                            and value(raw).year != 2024
                        ):
                            assert lower <= observed.replace(tzinfo=UTC) <= upper
                        else:
                            assert observed.replace(
                                microsecond=observed.microsecond // 1000 * 1000
                            ) == value(raw)
                    else:
                        assert observed == raw, (key, field, observed, raw)
