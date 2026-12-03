"""Replay the immutable original TeamService inputs against real isolated PG.

Only DB-generated current times and the winner of the genuine unique race are
variable. Fixed 2024 timestamps retain exact microseconds in the PG snapshot.
"""

import asyncio
import hashlib
import json
import os
import re
from collections import Counter
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import event, text

from knowledge_hub.core.config import Settings
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.teams.errors import TeamBadRequest, TeamNotFound
from knowledge_hub.modules.teams.models import (
    CreateTeamCommand,
    TeamDetail,
    TeamPage,
    TeamQuery,
    TeamTreeNode,
    UpdateTeamCommand,
)
from knowledge_hub.modules.teams.service import TeamService
from knowledge_hub.modules.teams.store import PostgresTeamStore

ROOT = Path(__file__).resolve().parents[2]
ORIGINAL = ROOT / "tests/fixtures/contracts/v9/team/original-001"
OBSERVATIONS = json.loads((ORIGINAL / "observed.json").read_text(encoding="utf-8"))
STAMP = datetime(2024, 1, 2, 3, 4, 5, 123456)
STAGES = {
    "find_team_by_id": "team.findOne",
    "save_team": "team.save",
    "count_undeleted_children": "team.count",
    "delete_team_members": "member.delete",
    "count_team_members": "member.count",
    "query_teams": "team.getManyAndCount",
    "list_enabled_teams": "team.find",
    "list_undeleted_user_ids": "user.find",
    "find_member": "member.findOne",
    "save_member": "member.save",
    "remove_members": "member.delete",
    "list_member_views": "member.getRawMany",
}


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def team_database():
    if os.environ.get("KH_RUN_STORAGE_DB_TESTS") != "1":
        pytest.skip("Requires isolated PG and KH_RUN_STORAGE_DB_TESTS=1")
    settings = Settings(
        _env_file=None,
        postgres_host="127.0.0.1",
        postgres_port=55432,
        postgres_user="kh_test",
        postgres_password="local-contract-only",
        postgres_db="knowledge_hub_fastapi_test",
    )
    schema = "knowledge_hub_legacy_v9_team_" + uuid4().hex
    admin = PostgresDatabase(settings)
    async with admin.engine.begin() as connection:
        assert await connection.scalar(text("SELECT current_database()")) == settings.postgres_db
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await connection.execute(
            text(f"COMMENT ON SCHEMA {schema} IS 'v9 team Python replay owned synthetic schema'")
        )
    database = PostgresDatabase(settings, schema=schema)
    try:
        original_sql = (
            ROOT / "tests/fixtures/contracts/v9/migration/original-001/original-init.sql"
        ).read_text(encoding="utf-8")
        assert (
            hashlib.sha256(original_sql.encode()).hexdigest()
            == "4bf37fd79b3efaabf11978436862f312f47332b1bed2aac4f4149b89048b8abe"
        )
        async with database.engine.begin() as connection:
            for statement in original_sql.split(";"):
                if statement.strip():
                    await connection.execute(text(statement))
        yield database
    finally:
        await database.close()
        async with admin.engine.begin() as connection:
            assert (
                await connection.scalar(
                    text(
                        "SELECT obj_description(oid,'pg_namespace') FROM pg_namespace WHERE nspname=:schema"
                    ),
                    {"schema": schema},
                )
                == "v9 team Python replay owned synthetic schema"
            )
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.close()


def decode(value):
    if isinstance(value, list):
        return [decode(item) for item in value]
    if isinstance(value, dict):
        if value == {"$undefined": True}:
            return UNDEFINED
        if "$number" in value:
            return float(value["$number"])
        if "$date" in value:
            return datetime.fromisoformat(value["$date"])
        return {key: decode(item) for key, item in value.items()}
    return value


def camel(name):
    head, *tail = name.split("_")
    return head + "".join(part.title() for part in tail)


def plain(value):
    if value is UNDEFINED:
        return {"$undefined": True}
    if isinstance(value, datetime):
        value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return {"$date": value.isoformat(timespec="milliseconds").replace("+00:00", "Z")}
    if isinstance(value, TeamDetail):
        return {**plain(value.team), "memberCount": value.member_count}
    if isinstance(value, TeamTreeNode):
        return {**plain(value.team), "children": plain(value.children)}
    if isinstance(value, TeamPage):
        return {
            "items": plain(value.items),
            "total": value.total,
            "page": plain(value.page),
            "pageSize": plain(value.page_size),
        }
    if is_dataclass(value):
        return {
            camel(field.name): plain(getattr(value, field.name))
            for field in fields(value)
            if getattr(value, field.name) is not UNDEFINED
        }
    if isinstance(value, list):
        return [plain(item) for item in value]
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    return value


def command(cls, raw):
    if not isinstance(raw, dict):
        return raw
    return cls(
        **{field.name: raw[camel(field.name)] for field in fields(cls) if camel(field.name) in raw}
    )


async def reset(database, observation):
    async with database.engine.begin() as connection:
        await connection.execute(
            text("DROP TRIGGER IF EXISTS team_capture_member_failure ON kh_team_member")
        )
        await connection.execute(text("DROP FUNCTION IF EXISTS team_capture_failure()"))
        await connection.execute(
            text(
                "TRUNCATE kh_team_member,kh_team,kh_user_permission,kh_role_permission,kh_permission,kh_user_role,kh_role,kh_user,kh_document_review,kh_document"
            )
        )
        before = observation["before"]
        for row in before["users"]:
            values = {**row, "id": int(row["id"]), "stamp": STAMP}
            await connection.execute(
                text(
                    "INSERT INTO kh_user(id,username,password,real_name,status,email_verified,deleted,created_at,updated_at) VALUES(:id,:username,'synthetic-no-login-hash',:real_name,:status,:email_verified,:deleted,:stamp,:stamp)"
                ),
                values,
            )
        for group, table, times in [
            ("teams", "kh_team", "teamTimeText"),
            ("members", "kh_team_member", "memberTimeText"),
        ]:
            time_rows = {row["id"]: row for row in before[times]}
            for row in before[group]:
                values = decode(row)
                for key in values:
                    if key.endswith("_id") or key == "id":
                        values[key] = int(values[key]) if values[key] is not None else None
                    if key in ("created_at", "updated_at"):
                        values[key] = datetime.fromisoformat(time_rows[row["id"]][key])
                await connection.execute(
                    text(
                        f"INSERT INTO {table}({','.join(values)}) VALUES({','.join(':' + key for key in values)})"
                    ),
                    values,
                )
        trigger = observation["input"].get("trigger")
        if trigger:
            condition = "IF NEW.user_id=104 THEN " if trigger == "member-insert-second" else ""
            tail = "END IF; RETURN NEW;" if condition else ""
            await connection.execute(
                text(
                    f"CREATE FUNCTION team_capture_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN {condition} RAISE EXCEPTION 'synthetic team member write failure'; {tail} END $$"
                )
            )
            action = "INSERT" if condition else "DELETE"
            await connection.execute(
                text(
                    f"CREATE TRIGGER team_capture_member_failure BEFORE {action} ON kh_team_member FOR EACH ROW EXECUTE FUNCTION team_capture_failure()"
                )
            )


async def snapshot(database):
    queries = {
        "teams": "SELECT * FROM kh_team ORDER BY id",
        "members": "SELECT * FROM kh_team_member ORDER BY id",
        "users": "SELECT id,username,real_name,status,email_verified,deleted FROM kh_user ORDER BY id",
        "teamTimeText": "SELECT id,created_at::text,updated_at::text FROM kh_team ORDER BY id",
        "memberTimeText": "SELECT id,created_at::text FROM kh_team_member ORDER BY id",
    }
    result = {}
    async with database.engine.connect() as connection:
        for group, query in queries.items():
            rows = (await connection.execute(text(query))).mappings()
            result[group] = [
                {
                    key: str(value)
                    if value is not None and (key == "id" or key.endswith("_id"))
                    else plain(value)
                    for key, value in row.items()
                }
                for row in rows
            ]
    return result


class ReplayStore:
    def __init__(self, database, observation):
        self.store = PostgresTeamStore(database)
        self.database = database
        self.recipe = observation["input"]
        self.trace = []
        self.task_traces = {}
        self.pending_terminal = None
        self.counts = Counter()
        self.barrier = asyncio.Barrier(2) if self.recipe["op"] == "raceAdd" else None

    def __getattr__(self, name):
        method = getattr(self.store, name)
        stage = STAGES[name]

        async def call(*args):
            # query_teams includes synchronous builder preparation. The original
            # terminal is reached only when preparation succeeds and SQL starts.
            if name == "query_teams":
                self.pending_terminal = stage
            else:
                self.note(stage)
            self.counts[stage] += 1
            count = self.counts[stage]
            fault = self.recipe.get("failAt", {})
            if fault == {"stage": stage, "call": count}:
                if self.pending_terminal is not None:
                    self.note(self.pending_terminal)
                    self.pending_terminal = None
                raise RuntimeError("synthetic " + stage + " failure")
            value = await method(*args)
            after = self.recipe.get("after", {})
            if after.get("stage") == stage and after.get("call") == count:
                async with self.database.engine.begin() as connection:
                    for sql in after["sql"]:
                        await connection.execute(text(sql))
            if self.barrier is not None and stage == "member.findOne" and value is None:
                await asyncio.wait_for(self.barrier.wait(), 10)
            return value

        return call

    def note(self, stage):
        self.trace.append(stage)
        self.task_traces.setdefault(asyncio.current_task(), []).append(stage)


class ReplayIds:
    def __init__(self, observation, trace):
        self.values = iter(row["value"] for row in observation["trace"] if row["kind"] == "id")
        self.trace = trace

    def next_id(self):
        self.trace.append("id")
        return next(self.values)


def failure(error):
    original = getattr(error, "orig", error)
    code = getattr(original, "sqlstate", None)
    if code:
        # asyncpg exposes constraint/column on the underlying driver cause.
        cause = getattr(original, "__cause__", original)
        result = {"name": "QueryFailedError", "code": code}
        for key, attr in [("column", "column_name"), ("constraint", "constraint_name")]:
            if getattr(cause, attr, None) is not None:
                result[key] = getattr(cause, attr)
        return result
    name = (
        "NotFoundException"
        if isinstance(error, TeamNotFound)
        else "BadRequestException"
        if isinstance(error, TeamBadRequest)
        else "TypeORMError"
        if isinstance(error, ValueError)
        else "Error"
        if isinstance(error, RuntimeError)
        else type(error).__name__
    )
    return {"name": name, "message": str(error)}


async def invoke(service, recipe):
    op = recipe["op"]
    raw_id = recipe.get("id", "401")
    if op == "create":
        return await service.create(command(CreateTeamCommand, recipe["input"]))
    if op == "update":
        return await service.update(raw_id, command(UpdateTeamCommand, recipe["input"]))
    if op in ("delete", "deleteTwice"):
        await service.delete(raw_id)
        if op == "deleteTwice":
            await service.delete(raw_id)
        return UNDEFINED
    if op == "getDetail":
        return await service.get_detail(raw_id)
    if op == "page":
        return await service.page(command(TeamQuery, recipe["query"]))
    if op == "getTree":
        return await service.get_tree(recipe.get("rootOnly", False))
    if op == "raceAdd":
        return await race(service, raw_id, recipe["userIds"])
    member_methods = {"addMembers": service.add_members, "removeMembers": service.remove_members}
    if op in member_methods:
        return await member_methods[op](raw_id, recipe["userIds"])
    assert op == "listMembers"
    return await service.list_members(raw_id)


async def race(service, raw_id, user_ids):
    results = await asyncio.gather(
        service.add_members(raw_id, user_ids),
        service.add_members(raw_id, user_ids),
        return_exceptions=True,
    )
    return [
        {"ok": False, "error": failure(item)}
        if isinstance(item, BaseException)
        else {"ok": True, "value": item}
        for item in results
    ]


def normalized(value, generated_ids=(), field=""):
    if isinstance(value, list):
        return [normalized(item, generated_ids, field) for item in value]
    if isinstance(value, dict):
        if "ok" in value and "error" in value and isinstance(value["error"], dict):
            error = value["error"]
            keys = (
                ("name", "code", "column", "constraint") if "code" in error else ("name", "message")
            )
            value = {**value, "error": {key: error[key] for key in keys if key in error}}
        return {
            key: normalized(item, generated_ids, key)
            for key, item in value.items()
            if not (key == "json" and "ok" in value)
        }
    if isinstance(value, str):
        if field == "id" and value in generated_ids:
            return "<race-link-id>"
        if field in {"$date", "created_at", "updated_at"} and re.match(
            r"20(?:2[5-9]|[3-9][0-9])-\d\d-\d\d[ T]\d\d:\d\d:\d\d", value
        ):
            return "<db-generated-time>"
    return value


async def replay(database, observation):
    await reset(database, observation)
    assert await snapshot(database) == observation["before"]
    store = ReplayStore(database, observation)
    service = TeamService(store=store, ids=ReplayIds(observation, store.trace))
    sql = []

    def capture(_connection, _cursor, statement, _parameters, _context, _many):
        if store.pending_terminal is not None:
            store.note(store.pending_terminal)
            store.pending_terminal = None
        sql.append(statement)

    event.listen(database.engine.sync_engine, "before_cursor_execute", capture)
    try:
        value = await invoke(service, decode(observation["input"]))
        outcome = {"ok": True, "value": plain(value)}
    except Exception as error:
        outcome = {"ok": False, "error": failure(error)}
    finally:
        event.remove(database.engine.sync_engine, "before_cursor_execute", capture)
    after = await snapshot(database)
    assert_timestamp_binding(observation, outcome, after)
    ids = (
        [row["value"] for row in observation["trace"] if row["kind"] == "id"]
        if observation["input"]["op"] == "raceAdd"
        else []
    )
    expected = normalized(observation["outcome"], ids)
    actual = normalized(outcome, ids)
    if ids:
        expected["value"].sort(key=lambda row: row["ok"])
        actual["value"].sort(key=lambda row: row["ok"])
    assert actual == expected, (observation["name"], actual, expected)
    assert normalized(after, ids) == normalized(observation["after"], ids), observation["name"]
    expected_trace = [
        row["stage"] if row["kind"] == "call" else "id"
        for row in observation["trace"]
        if row["kind"] == "id" or row["kind"] == "call" and not row["stage"].endswith(".create")
    ]
    if ids:
        assert Counter(store.trace) == Counter(expected_trace)
        assert max(
            i for i, stage in enumerate(store.trace) if stage == "member.findOne"
        ) < store.trace.index("member.save")
        expected_tasks = [
            [
                row["stage"]
                for row in observation["trace"]
                if row["kind"] == "call"
                and row["label"] == label
                and not row["stage"].endswith(".create")
            ]
            for label in ("left", "right")
        ]
        assert sorted(store.task_traces.values()) == sorted(expected_tasks)
    else:
        assert store.trace == expected_trace, (observation["name"], store.trace, expected_trace)

    def writes(statements):
        return [
            re.match(r'(INSERT INTO|UPDATE|DELETE FROM)\s+"?(kh_\w+)', statement).groups()
            for statement in statements
            if re.match(r'(INSERT INTO|UPDATE|DELETE FROM)\s+"?(kh_\w+)', statement)
        ]

    assert writes(sql) == writes(
        [row["query"] for row in observation["trace"] if row["kind"] == "sql"]
    ), observation["name"]
    original_reads = sum(
        row["kind"] == "sql" and row["query"].startswith("SELECT") for row in observation["trace"]
    )
    assert sum(statement.startswith("SELECT") for statement in sql) == original_reads, observation[
        "name"
    ]
    return outcome, after, sql


def assert_timestamp_binding(observation, outcome, after):
    if outcome["ok"] and observation["input"]["op"] in {"create", "update"}:
        saved = next(row for row in after["teams"] if row["id"] == outcome["value"]["id"])
        assert outcome["value"]["createdAt"] == saved["created_at"]
        assert outcome["value"]["updatedAt"] == saved["updated_at"]
    # Generated dates belong to this execution; fixed dates retain exact PG
    # microseconds in snapshot comparison, and returned dates bind to saved rows.
    for group in ("teams", "members"):
        for row in after[group]:
            for key in ("created_at", "updated_at"):
                if key in row and not row[key]["$date"].startswith("2024-"):
                    stamp = datetime.fromisoformat(row[key]["$date"])
                    assert abs((datetime.now(UTC) - stamp).total_seconds()) < 60
