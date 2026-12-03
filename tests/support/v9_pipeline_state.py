"""Compare complete v9 pipeline storage, with explicit generated-value correspondence."""

import re
import time
from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Any

from bson import ObjectId
from redis.asyncio import Redis
from sqlalchemy import text

from knowledge_hub.core.passwords import BcryptPasswordCodec
from tests.support.storage import Databases
from tests.support.v1_state import snapshot as verified_document_snapshot

OWNER = "_v9_pipeline_owner"
TABLES = {
    "users": "kh_user",
    "roles": "kh_role",
    "links": "kh_user_role",
    "permissions": "kh_permission",
    "rolePermissions": "kh_role_permission",
    "userPermissions": "kh_user_permission",
    "teams": "kh_team",
    "teamMembers": "kh_team_member",
    "documents": "kh_document",
    "reviews": "kh_document_review",
}
RELATIONS = {
    "links": ("user_id", "role_id"),
    "rolePermissions": ("role_id", "permission_id"),
    "userPermissions": ("user_id", "permission_id"),
    "teamMembers": ("team_id", "user_id"),
}
DATES = {
    "created_at",
    "updated_at",
    "last_login_at",
    "publish_time",
    "reviewed_at",
    "createdAt",
    "updatedAt",
}
IDS = {
    "id",
    "user_id",
    "role_id",
    "permission_id",
    "team_id",
    "parent_id",
    "leader_id",
    "document_id",
    "content_id",
    "author_id",
    "create_by",
    "update_by",
    "reviewer_id",
    "documentId",
    "_id",
}
State = dict[str, Any]
DateKey = tuple[str, str, str]
Window = tuple[datetime, datetime]


def _sampling_clock() -> tuple[datetime, float]:
    return datetime.now(UTC), time.monotonic()


def _date(value: Any) -> datetime:
    if isinstance(value, dict):
        assert set(value) == {"$date"}, value
        value = value["$date"]
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    assert isinstance(value, datetime), value
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _oid(value: Any) -> str:
    if isinstance(value, dict):
        assert set(value) == {"$oid"}, value
        value = value["$oid"]
    assert isinstance(value, str | ObjectId), value
    result = str(value)
    assert str(ObjectId(result)) == result, result
    return result


def _rows(rows: list[State]) -> dict[str, State]:
    result = {str(row["id"]): row for row in rows}
    assert len(result) == len(rows), "duplicate row id"
    assert all(type(row["id"]) is int for row in rows), "PG bigint must remain integer"
    return result


def _database_date(table: str, field: str, record: State) -> bool:
    if table == "mongo":
        return False
    if table == "reviews":
        return field == "created_at"
    if table == "documents":
        request = record.get("request", {})
        return (
            field == "updated_at"
            and request.get("method") in {"POST", "PUT"}
            and request.get("path", "").endswith(
                ("/publish", "/archive", "/save-draft", "/submit", "/approve", "/reject")
            )
        )
    return field != "last_login_at"


def _within(value: datetime, window: Window, label: Any) -> None:
    assert window[0] - timedelta(milliseconds=2) <= value <= window[1], (label, value, window)


def _password_inputs(source: State) -> tuple[dict[str, str], set[str]]:
    result = {}
    dynamic = set()
    records = source["authentication"] + source["management"] + source["documentAttempts"]
    for record in records:
        if record.get("kind") == "replay-index":
            continue
        body = record["request"].get("body")
        if not isinstance(body, dict):
            continue
        password = body.get("newPassword", body.get("password"))
        if not isinstance(password, str):
            continue
        before = _rows(record["before"]["postgres"]["users"])
        for row in record["after"]["postgres"]["users"]:
            changed = before.get(str(row["id"]), {}).get("password") != row["password"]
            login = body.get("username") == row["username"] and 200 <= record["status"] < 300
            if changed or login:
                assert result.setdefault(row["password"], password) == password
            if changed:
                dynamic.add(row["password"])
    return result, dynamic


class PipelineState:
    def __init__(self, source: State, aliases: dict[str, str], owner: str) -> None:
        self.aliases = aliases
        self.owner = owner
        self.identities: dict[str, str] = {}
        initial = source["authentication"][0]["before"]
        self.initial_state = initial
        owners = [row for row in initial["redis"] if row["key"] == OWNER]
        assert len(owners) == 1 and owners[0]["type"] == "string" and owners[0]["pttl"] == -1
        self._bind(owners[0]["value"], owner)
        self.seed_ids = {str(row["id"]) for rows in initial["postgres"].values() for row in rows}
        self.passwords, self.dynamic_passwords = _password_inputs(source)
        self.password_checks: set[tuple[str, str]] = set()
        self.codec = BcryptPasswordCodec()
        self.dates: dict[DateKey, tuple[datetime | None, datetime | None]] = {}
        self.initialized = False
        self.redis_expiry: dict[str, tuple[float, int]] = {}
        self.snapshot_samples: dict[int, tuple[State, datetime, float]] = {}

    def _bind(self, original: Any, current: Any) -> None:
        key, value = str(original), str(current)
        assert self.aliases.setdefault(key, value) == value, ("binding changed", key, value)

    def _bind_id(self, original: Any, current: Any) -> None:
        key, value = str(original), str(current)
        assert 0 < int(value) < 2**63, ("invalid generated bigint", value)
        assert self.identities.setdefault(value, key) == key, ("reused generated id", key, value)
        self._bind(key, value)

    async def snapshot(self, storage: Databases, redis: Redis) -> State:
        assert await redis.get(OWNER) == self.owner, "pipeline Redis owner mismatch"
        postgres = {}
        async with storage.postgres.engine.connect() as connection:
            started = await connection.scalar(text("SELECT clock_timestamp()"))
            for name, table in TABLES.items():
                rows = await connection.execute(text(f"SELECT * FROM {table} ORDER BY id"))
                postgres[name] = [dict(row) for row in rows.mappings()]
            finished = await connection.scalar(text("SELECT clock_timestamp()"))
        # This accepted helper validates journal ownership before removing only
        # operationId and proven empty compensated creationFence records.
        verified = await verified_document_snapshot(storage)
        mongo = []
        for row in verified["mongo"]:
            current = dict(row)
            current["_id"] = ObjectId(current["_id"])
            for key in ("createdAt", "updatedAt"):
                current[key] = _date(current[key])
            mongo.append(current)
        redis_rows = [
            {
                "key": key,
                "type": await redis.type(key),
                "value": await redis.get(key),
                "pttl": await redis.pttl(key),
            }
            for key in sorted([key async for key in redis.scan_iter()])
        ]
        assert await redis.get(OWNER) == self.owner, "pipeline Redis owner changed during snapshot"
        result = {
            "postgres": postgres,
            "mongo": mongo,
            "redis": redis_rows,
            "databaseStarted": started,
            "databaseFinished": finished,
        }
        sample_time, sample_monotonic = _sampling_clock()
        self.snapshot_samples[id(result)] = result, sample_time, sample_monotonic
        return result

    async def compare_before(self, expected: State, actual: State) -> None:
        if not self.initialized:
            assert expected == self.initial_state, "initial comparison must use original seed state"
        await self._compare(expected, actual, None, None, None)
        self.initialized = True

    async def compare_after(
        self,
        record: State,
        actual_before: State,
        actual_after: State,
        *,
        started: datetime,
        finished: datetime,
    ) -> None:
        assert self.initialized, "compare_before must establish the baseline"
        assert _date(started) <= _date(finished)
        await self._compare(
            record["after"], actual_after, record, actual_before, (started, finished)
        )

    def _bind_entities(self, expected: State, actual: State) -> None:
        natural = {
            "users": "username",
            "roles": "role_code",
            "permissions": "permission_code",
            "teams": "team_name",
        }
        for table in ("users", "roles", "permissions", "teams", "documents", "reviews"):
            old, new = _rows(expected[table]), _rows(actual[table])
            assert len(old) == len(new), table
            remaining = list(new.values())
            for key, row in old.items():
                candidate = self._entity_match(table, row, remaining, natural.get(table))
                assert candidate is not None, (table, key)
                if key in self.seed_ids:
                    assert str(candidate["id"]) == key, ("seed id changed", table, key)
                self._bind_id(key, candidate["id"])
                remaining.remove(candidate)
                if table == "documents":
                    self._bind(_oid(row["content_id"]), _oid(candidate["content_id"]))
        for table, columns in RELATIONS.items():
            _rows(actual[table])
            assert len(expected[table]) == len(actual[table]), table
            current = {tuple(str(row[c]) for c in columns): row for row in actual[table]}
            assert len(current) == len(actual[table]), (table, "duplicate relation")
            for row in expected[table]:
                key = tuple(self.aliases.get(str(row[c]), str(row[c])) for c in columns)
                assert key in current, (table, key)
                if str(row["id"]) in self.seed_ids:
                    assert current[key]["id"] == row["id"], (table, "seed relation id")
                self._bind_id(row["id"], current[key]["id"])

    def _entity_match(
        self,
        table: str,
        row: State,
        remaining: list[State],
        natural: str | None,
    ) -> State | None:
        bound = self.aliases.get(str(row["id"]))
        if bound is not None:
            return next((r for r in remaining if str(r["id"]) == bound), None)
        if natural:
            value = self.aliases.get(str(row[natural]), row[natural])
            candidates = [r for r in remaining if r[natural] == value]
            assert len(candidates) == 1, (table, natural, value)
            return candidates[0]
        return remaining[0] if remaining else None

    async def _password(self, original: str, current: str) -> None:
        if original not in self.dynamic_passwords:
            assert original == current, "fixed seed password bytes changed"
        if original not in self.passwords:
            assert original == current, "unobserved password cannot be normalized"
            return
        assert re.fullmatch(r"\$2[aby]\$10\$[./A-Za-z0-9]{53}", current), "bcrypt format/cost"
        check = original, current
        if check not in self.password_checks:
            plaintext = self.passwords[original]
            assert await self.codec.compare(plaintext, original), "original plaintext binding"
            assert await self.codec.compare(plaintext, current), "actual password differs"
            self.password_checks.add(check)
        self._bind(original, current)

    async def _compare(
        self,
        expected: State,
        actual: State,
        record: State | None,
        before: State | None,
        host_window: Window | None,
    ) -> None:
        shape = {"postgres", "mongo", "redis", "databaseStarted", "databaseFinished"}
        assert set(expected) == set(actual) == shape
        assert set(expected["postgres"]) == set(actual["postgres"]) == set(TABLES)
        assert _date(actual["databaseStarted"]) <= _date(actual["databaseFinished"])
        self._bind_entities(expected["postgres"], actual["postgres"])
        for table, originals in expected["postgres"].items():
            current = _rows(actual["postgres"][table])
            for original in originals:
                key = str(original["id"])
                row = current[self.aliases[key]]
                assert set(original) == set(row), (table, key, "columns")
                for field, value in original.items():
                    if field == "password":
                        await self._password(value, row[field])
                    else:
                        self._field(
                            value,
                            row[field],
                            (table, key, field),
                            record,
                            before,
                            actual,
                            host_window,
                        )
        self._mongo(expected["mongo"], actual["mongo"], record, before, actual, host_window)
        self._redis(expected["redis"], actual, record, before, host_window)

    def _field(
        self,
        original: Any,
        current: Any,
        key: DateKey,
        record: State | None,
        before: State | None,
        after: State,
        host_window: Window | None,
    ) -> None:
        field = key[2]
        if field in DATES:
            self._date_field(original, current, key, record, before, after, host_window)
        elif field in IDS and original is not None:
            if field in {"_id", "content_id"}:
                assert _oid(current) == self.aliases.get(_oid(original), _oid(original)), key
            elif type(original) is int:
                assert type(current) is int, key
                assert str(current) == self.aliases.get(str(original), str(original)), key
            else:
                assert type(current) is type(original), key
                assert current == self.aliases.get(original, original), key
        else:
            assert type(current) is type(original) and current == original, (key, current, original)

    def _date_field(
        self,
        original: Any,
        current: Any,
        key: DateKey,
        record: State | None,
        before: State | None,
        after: State,
        host_window: Window | None,
    ) -> None:
        source_time = None if original is None else _date(original)
        current_time = None if current is None else _date(current)
        assert (source_time is None) == (current_time is None), key
        previous = self.dates.get(key)
        if previous is not None and previous[0] == source_time:
            assert previous[1] == current_time, (key, "unchanged timestamp drifted")
        elif self.initialized:
            assert record is not None and before is not None and host_window is not None, key
            if current_time is not None:
                self._new_date(source_time, current_time, key, record, before, after, host_window)
            if previous is not None:
                assert previous[1] != current_time, (key, "timestamp change missing")
        self.dates[key] = source_time, current_time

    def _new_date(
        self,
        source_time: datetime | None,
        current_time: datetime,
        key: DateKey,
        record: State,
        before: State,
        after: State,
        host_window: Window,
    ) -> None:
        assert source_time is not None
        if _database_date(key[0], key[2], record):
            actual_window = (_date(before["databaseStarted"]), _date(after["databaseFinished"]))
            source_window = (
                _date(record["before"]["databaseStarted"]),
                _date(record["after"]["databaseFinished"]),
            )
        else:
            actual_window = (_date(host_window[0]), _date(host_window[1]))
            source_window = (_date(record["started"]), _date(record["finished"]))
        _within(current_time, actual_window, key)
        _within(source_time, source_window, ("source", key))

    def _mongo(
        self,
        expected: list[State],
        actual: list[State],
        record: State | None,
        before: State | None,
        after: State,
        host_window: Window | None,
    ) -> None:
        rows = {_oid(row["_id"]): row for row in actual}
        assert len(rows) == len(actual) == len(expected), "Mongo collection cardinality"
        for original in expected:
            key = _oid(original["_id"])
            assert self.aliases.get(key, key) in rows, ("Mongo ObjectId", key)
            row = rows[self.aliases.get(key, key)]
            assert set(original) == set(row), ("Mongo fields", key)
            for field, value in original.items():
                self._field(
                    value, row[field], ("mongo", key, field), record, before, after, host_window
                )

    def _redis(
        self,
        expected: list[State],
        snapshot: State,
        record: State | None,
        before: State | None,
        host_window: Window | None,
    ) -> None:
        actual = snapshot["redis"]
        source = {row["key"]: row for row in expected}
        current = {row["key"]: row for row in actual}
        assert len(source) == len(expected) == len(current) == len(actual), "Redis keys"
        assert OWNER in source and OWNER in current, "pipeline owner key"
        assert current[OWNER] == {"key": OWNER, "type": "string", "value": self.owner, "pttl": -1}
        self._redis_random(source, current)
        expected_keys = {self._replace(key) for key in source}
        assert expected_keys == set(current), ("Redis keys", expected_keys, set(current))
        sample = self.snapshot_samples.get(id(snapshot))
        now = sample[2] if sample is not None else time.monotonic()
        expiry = {}
        for key, row in source.items():
            target = self._replace(key)
            value = current[target]
            assert set(row) == set(value) == {"key", "type", "value", "pttl"}
            assert row["type"] == value["type"] == "string", key
            assert value["value"] == self.aliases.get(row["value"], row["value"]), key
            self._ttl(key, row["pttl"], value["pttl"])
            self._first_ttl(key, row["pttl"], value["pttl"], record, before, snapshot, host_window)
            if key != OWNER:
                self._ttl_elapsed(target, value["pttl"], now)
                expiry[target] = now, value["pttl"]
        self.redis_expiry = expiry

    def _first_ttl(
        self,
        key: str,
        original: int,
        current: int,
        record: State | None,
        before: State | None,
        after: State,
        host_window: Window | None,
    ) -> None:
        if record is None or key in {row["key"] for row in record["before"]["redis"]}:
            return
        assert before is not None and host_window is not None
        ceiling = self._ttl_ceiling(key)
        source_elapsed = (_date(record["finished"]) - _date(record["started"])).total_seconds()
        actual_elapsed = max(
            (_date(host_window[1]) - _date(host_window[0])).total_seconds(),
            (_date(after["databaseFinished"]) - _date(before["databaseStarted"])).total_seconds(),
        )
        sample = self.snapshot_samples.get(id(after))
        if sample is not None:
            actual_elapsed = max(
                actual_elapsed, (sample[1] - _date(host_window[0])).total_seconds()
            )
        for label, ttl, elapsed in (
            ("source", original, source_elapsed),
            ("actual", current, actual_elapsed),
        ):
            assert elapsed >= 0
            minimum = ceiling - ceil(elapsed * 1000) - 2
            assert minimum <= ttl <= ceiling, ("initial Redis lifetime", label, key, ttl, minimum)

    def _redis_random(self, source: State, current: State) -> None:
        for key, row in source.items():
            activation = key.startswith("email:activation:user:")
            reset = key.startswith("password:reset:code:")
            if not (activation or reset):
                continue
            target = self._replace(key)
            assert target in current, target
            value = current[target]["value"]
            pattern = r"[0-9a-f]{64}" if activation else r"[0-9]{6}"
            assert isinstance(value, str) and re.fullmatch(pattern, value), target
            assert re.fullmatch(pattern, row["value"]), key
            self._bind(row["value"], value)
            if activation:
                reverse = "email:activation:token:" + value
                assert reverse in current, "activation reverse key"
                assert current[reverse]["value"] == target.removeprefix("email:activation:user:")

    def _replace(self, value: str) -> str:
        for prefix in ("email:activation:user:", "email:activation:token:", "password:reset:code:"):
            if value.startswith(prefix):
                suffix = value.removeprefix(prefix)
                return prefix + self.aliases.get(suffix, suffix)
        return value

    @staticmethod
    def _ttl(key: str, original: Any, current: Any) -> None:
        assert type(original) is int and type(current) is int, key
        if key == OWNER:
            assert original == current == -1, key
            return
        ceiling = PipelineState._ttl_ceiling(key)
        assert 0 < original <= ceiling and 0 < current <= ceiling, (key, original, current)

    @staticmethod
    def _ttl_ceiling(key: str) -> int:
        if key.startswith("email:activation:"):
            return 86_400_000
        if key.startswith("password:reset:code:"):
            return 600_000
        raise AssertionError(("unobserved Redis namespace", key))

    def _ttl_elapsed(self, key: str, ttl: int, now: float) -> None:
        if key in self.redis_expiry:
            prior, remaining = self.redis_expiry[key]
            # Redis TTL is sampled separately from SQL, as in the accepted HTTP replay.
            assert abs(ttl - (remaining - (now - prior) * 1000)) < 2000, (key, ttl, remaining)
