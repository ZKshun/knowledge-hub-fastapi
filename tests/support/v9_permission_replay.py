"""Immutable original v9 observations, replayed through Python and real isolated PG.

Only SDK tokens/password comparisons and controlled repository failures are replayed;
service decisions and SQL mutations run the implementation under test.
"""

import asyncio
import json
from collections import Counter
from dataclasses import fields, is_dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.modules.identity.permission_models import PermissionTreeNode
from tests.support.v8_identity import equal_result as equal_result
from tests.support.v8_identity import value
from tests.support.v8_identity import wire as old_wire

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v9/permissions/original-001"
OBSERVED = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))
TABLES = (
    "kh_user",
    "kh_role",
    "kh_permission",
    "kh_user_role",
    "kh_role_permission",
    "kh_user_permission",
    "kh_document",
    "kh_document_review",
    "kh_team",
    "kh_team_member",
)


def wire(item):
    if isinstance(item, PermissionTreeNode):
        return {**wire(item.permission), "children": wire(item.children)}
    if is_dataclass(item):
        return {camel(f.name): wire(getattr(item, f.name)) for f in fields(item)}
    if isinstance(item, list):
        return [wire(v) for v in item]
    if isinstance(item, dict):
        return {k: wire(v) for k, v in item.items()}
    return old_wire(item)


def camel(name):
    head, *tail = name.split("_")
    return head + "".join(p.title() for p in tail)


async def setup(postgres, record):
    # Rebuild exactly the raw snapshot, including recipe setup mutations.
    async with postgres.engine.begin() as connection:
        await connection.execute(text("TRUNCATE " + ",".join(TABLES)))
        for table in TABLES:
            for row in record["before"][table]:
                await connection.execute(
                    text(
                        f"INSERT INTO {table}({','.join(row)}) VALUES({','.join(':' + k for k in row)})"
                    ),
                    {
                        key: int(raw)
                        if key == "id" or key.endswith("_id") and raw is not None
                        else value(raw).replace(tzinfo=None)
                        if isinstance(raw, dict) and "$date" in raw
                        else value(raw)
                        for key, raw in row.items()
                    },
                )
        # Restore sub-millisecond timestamps that JSON Date intentionally truncates.
        for table, key in (("kh_permission", "permission_times"), ("kh_user", "user_times")):
            for stamp in record["before"][key]:
                await connection.execute(
                    text(
                        f"UPDATE {table} SET created_at=CAST(:created AS timestamp),updated_at=CAST(:updated AS timestamp) WHERE id=:id"
                    ),
                    {
                        "id": int(stamp["id"]),
                        "created": datetime.fromisoformat(stamp["created_at"]),
                        "updated": datetime.fromisoformat(stamp["updated_at"]),
                    },
                )
        if "trigger" in record["input"]:
            table = (
                "kh_role_permission"
                if record["input"]["trigger"] == "role-link"
                else "kh_user_permission"
            )
            await connection.execute(
                text(
                    "CREATE FUNCTION permission_probe_failure() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF NEW.permission_id=403 THEN RAISE EXCEPTION 'synthetic second permission failure'; END IF; RETURN NEW; END $$"
                )
            )
            await connection.execute(
                text(
                    f"CREATE TRIGGER permission_probe BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION permission_probe_failure()"
                )
            )


class Replay:
    def __init__(self, record):
        self.record, self.recipe = record, value(record["input"])
        self.events, self.used_ids = [], []
        self.counts = Counter()
        self.ids = [t["value"] for t in record["trace"] if t["kind"] == "id"]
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
        self.barrier = asyncio.Barrier(2)
        self.barrier_count = 0
        self.link_attempts = []
        self.write_before_barrier = False

    def enter(self, stage):
        self.events.append(stage)
        self.counts[stage] += 1
        if self.recipe.get("failAt") == {"stage": stage, "call": self.counts[stage]}:
            raise RuntimeError("synthetic " + stage + " failure")
        return self.counts[stage]

    def next_id(self):
        try:
            self.enter("id")
        except RuntimeError:
            self.events.pop()  # Original logs id only after its controlled enter succeeds.
            raise
        result = self.ids[len(self.used_ids)]
        self.used_ids.append(result)
        return result

    def now(self):
        return self.when

    async def compare(self, supplied, stored):
        self.enter("bcrypt.compare")
        call = next(
            t
            for t in self.record["trace"]
            if t.get("stage") == "bcrypt.compare" and t["kind"] == "call"
        )
        assert [supplied, stored] == value(call["args"])
        return next(
            t["value"]
            for t in self.record["trace"]
            if t.get("stage") == "bcrypt.compare" and t["kind"] == "return"
        )

    def sign(self, payload, *, expires_in):
        stage = "sign." + payload["type"]
        self.enter(stage)
        call = next(
            t for t in self.record["trace"] if t.get("stage") == stage and t["kind"] == "call"
        )
        assert payload == call["payload"] and expires_in == call["options"]["expiresIn"]
        return next(
            t["value"]
            for t in self.record["trace"]
            if t.get("stage") == stage and t["kind"] == "return"
        )

    def verify(self, token):
        assert token == "synthetic-valid-refresh"
        return {"sub": "101", "username": "active", "type": "refresh"}


STAGES = {
    "list_enabled_permissions": "permission.find",
    "find_permission_by_id": "permission.findOne",
    "find_permission_by_code": "permission.findOne",
    "list_enabled_children": "permission.find",
    "save_new_permission": "permission.save",
    "save_permission": "permission.save",
    "count_existing_children": "permission.count",
    "count_role_permission_links": "rolePermission.count",
    "count_user_permission_links": "userPermission.count",
    "query_permissions": "permission.getManyAndCount",
    "find_role_by_id": "role.findOne",
    "find_enabled_permissions_by_ids": "permission.find",
    "get_role_permission_ids": "rolePermission.find",
    "delete_role_permission_links": "rolePermission.delete",
    "save_role_permission_link": "rolePermission.save",
    "get_user_direct_permission_ids": "userPermission.find",
    "delete_user_permission_links": "userPermission.delete",
    "save_user_permission_link": "userPermission.save",
    "direct_permission_codes": "userPermission.getRawMany",
    "role_permission_codes": "permissionRoles.getRawMany",
    "enabled_role_codes": "permissionRoles.getRawMany",
    "find_user_by_id": "user.findOne",
    "find_user_by_username": "user.findOne",
    "role_codes": "authRoles.getRawMany",
    "touch_last_login": "user.update",
    "count_role_links": "legacyUserRole.count",
    "remove_role": "legacyRole.remove",
}


def wrap_store(store, replay, postgres, *, legacy=False):
    for name, stage in STAGES.items():
        if not hasattr(store, name):
            continue
        if legacy and name == "find_role_by_id":
            stage = "legacyRole.findOne"
        original = getattr(store, name)

        async def call(*args, _original=original, _stage=stage, _name=name, **kwargs):
            if _name in {
                "save_new_permission",
                "save_role_permission_link",
                "save_user_permission_link",
            }:
                replay.enter(_stage.replace(".save", ".create"))
            track_link_attempt(replay, _name, args)
            occurrence = replay.enter(_stage)
            result = await _original(*args, **kwargs)
            for change in replay.recipe.get("after", []):
                if change["stage"] == _stage and change["call"] == occurrence:
                    async with postgres.engine.begin() as connection:
                        for sql in change["sql"]:
                            await connection.execute(text(sql))
            if replay.recipe["op"].startswith("parallel") and _stage.endswith("Permission.delete"):
                replay.barrier_count += 1
                await asyncio.wait_for(replay.barrier.wait(), 10)
            return result

        setattr(store, name, call)


def track_link_attempt(replay, name, args):
    if name in {"save_role_permission_link", "save_user_permission_link"}:
        replay.link_attempts.append(args[0])
        if replay.recipe["op"].startswith("parallel") and replay.barrier_count != 2:
            replay.write_before_barrier = True


def expected_order(record):
    return [
        "id" if t["kind"] == "id" else t["stage"]
        for t in record["trace"]
        if t["kind"] in {"id", "call"}
    ]


def check_error(actual, expected):
    if "code" in expected:
        assert isinstance(actual, DBAPIError), repr(actual)
        assert actual.orig.sqlstate == expected["code"]
        driver = actual.orig.__cause__
        for key, attr in (
            ("constraint", "constraint_name"),
            ("column", "column_name"),
            ("table", "table_name"),
        ):
            if key in expected:
                assert getattr(driver, attr) == expected[key]
    elif expected["name"] == "RangeError":
        assert isinstance(actual, RecursionError), repr(actual)
    else:
        assert str(actual) == expected["message"]


async def check_snapshot(postgres, record, lower, upper, replay):
    async with postgres.engine.connect() as connection:
        for table in TABLES:
            rows = (
                (await connection.execute(text(f"SELECT * FROM {table} ORDER BY id")))
                .mappings()
                .all()
            )
            assert len(rows) == len(record["after"][table]), table
            parallel_links = record["input"]["op"].startswith("parallel") and table == (
                "kh_role_permission"
                if record["input"]["op"] == "parallelRoleAssign"
                else "kh_user_permission"
            )
            if parallel_links:
                owner = "role_id" if table == "kh_role_permission" else "user_id"
                assert {(str(r[owner]), str(r["permission_id"])) for r in rows} == {
                    (r[owner], r["permission_id"]) for r in record["after"][table]
                }
            for row, expected in zip(rows, record["after"][table], strict=True):
                if parallel_links:
                    expected = next(
                        r
                        for r in record["after"][table]
                        if r[owner] == str(row[owner])
                        and r["permission_id"] == str(row["permission_id"])
                    )
                assert row.keys() == expected.keys()
                check_snapshot_row(
                    row, expected, table, record, lower, upper, replay, parallel_links
                )
        # Preserve raw microseconds on no-op saves; Date equality alone misses it.
        for table, key in (("kh_permission", "permission_times"), ("kh_user", "user_times")):
            previous = {x["id"]: x for x in record["before"][key]}
            for expected in record["after"][key]:
                if expected == previous.get(expected["id"]):
                    actual = (
                        await connection.execute(
                            text(
                                f"SELECT created_at::text, updated_at::text FROM {table} WHERE id=:id"
                            ),
                            {"id": int(expected["id"])},
                        )
                    ).one()
                    assert tuple(actual) == (expected["created_at"], expected["updated_at"])


def check_snapshot_row(row, expected, table, record, lower, upper, replay, parallel_links):
    owner = "role_id" if table == "kh_role_permission" else "user_id"
    for key, raw in expected.items():
        actual = row[key]
        if parallel_links and key == "id" and raw not in {r["id"] for r in record["before"][table]}:
            assert any(
                attempt.id == str(actual)
                and str(getattr(attempt, owner)) == str(row[owner])
                and str(attempt.permission_id) == str(row["permission_id"])
                for attempt in replay.link_attempts
            )
        elif raw is not None and (key == "id" or key.endswith("_id")):
            assert str(actual) == raw, (table, key, actual, raw)
        elif isinstance(raw, dict) and "$date" in raw:
            observed = actual.replace(tzinfo=UTC)
            # Explicit lastLoginAt is an input clock replay, not a generated timestamp.
            previous = next((r for r in record["before"][table] if r["id"] == expected["id"]), {})
            if value(raw).year == 2024 or key == "last_login_at" or previous.get(key) == raw:
                assert observed.replace(microsecond=observed.microsecond // 1000 * 1000) == value(
                    raw
                ).replace(tzinfo=UTC)
            else:
                assert lower <= observed <= upper
        else:
            assert actual == raw, (table, key, actual, raw)
