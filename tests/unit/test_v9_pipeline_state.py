"""Pure state mutations: a permissive comparator must fail these contracts."""

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import bcrypt
import pytest
from bson import ObjectId

from tests.support.v9_pipeline_state import PipelineState

SOURCE = json.loads(
    (
        Path(__file__).parents[1] / "fixtures/contracts/v9/pipeline/default-002/observed.json"
    ).read_text(encoding="utf-8")
)
NO_REVIEW = json.loads(
    (
        Path(__file__).parents[1] / "fixtures/contracts/v9/pipeline/no-review-002/observed.json"
    ).read_text(encoding="utf-8")
)
OWNER = "kh_v9_pipeline_state_unit"
SHIFT = timedelta(days=10)


def instant(value):
    if isinstance(value, dict):
        value = value["$date"]
    return datetime.fromisoformat(value).astimezone(UTC)


def native(value):
    """Independent fixture translation; retains every observed field and value."""
    if isinstance(value, dict):
        if set(value) == {"$date"}:
            return instant(value) + SHIFT
        if set(value) == {"$oid"}:
            return ObjectId(value["$oid"])
        return {key: native(item) for key, item in value.items()}
    if isinstance(value, list):
        return [native(item) for item in value]
    return value


def actual(state):
    result = native(state)
    result["redis"][0]["value"] = OWNER
    return result


async def begin(record, source=SOURCE):
    aliases = {}
    comparison = PipelineState(source, aliases, OWNER)
    records = sorted(
        source["authentication"] + source["management"] + source["documentAttempts"],
        key=lambda item: item["started"],
    )
    for previous in records:
        if previous is record:
            break
        old, new = actual(previous["before"]), actual(previous["after"])
        await comparison.compare_before(previous["before"], old)
        await finish(comparison, previous, old, new)
    before = actual(record["before"])
    await comparison.compare_before(record["before"], before)
    return comparison, before, actual(record["after"]), aliases


async def finish(comparison, record, before, after):
    await comparison.compare_after(
        record,
        before,
        after,
        started=instant(record["started"]) + SHIFT,
        finished=instant(record["finished"]) + SHIFT,
    )


@pytest.mark.parametrize(
    "table",
    [
        "users",
        "roles",
        "links",
        "permissions",
        "rolePermissions",
        "userPermissions",
        "teams",
        "teamMembers",
        "documents",
        "reviews",
    ],
)
async def test_rejects_missing_rows_in_every_business_table(table):
    record = SOURCE["documentAttempts"][2]
    comparison, _, _, _ = await begin(record)
    state = record["before"]
    changed = actual(state)
    assert changed["postgres"][table], table
    changed["postgres"][table].pop()
    with pytest.raises(AssertionError):
        await comparison.compare_before(state, changed)


@pytest.mark.parametrize("mutation", ["extra_column", "scalar_type", "relation", "mongo_body"])
async def test_rejects_unapproved_field_or_relation_changes(mutation):
    record = SOURCE["documentAttempts"][2]
    comparison, _, _, _ = await begin(record)
    state = record["before"]
    changed = actual(state)
    if mutation == "extra_column":
        changed["postgres"]["users"][0]["surprise"] = None
    elif mutation == "scalar_type":
        changed["postgres"]["teams"][0]["status"] = True
    elif mutation == "relation":
        changed["postgres"]["teamMembers"][-1]["user_id"] = 1000000000000000001
    else:
        changed["mongo"][0]["content"] += "unexpected"
    with pytest.raises(AssertionError):
        await comparison.compare_before(state, changed)


async def test_unchanged_seed_timestamp_must_not_drift_after_initial_binding():
    record = SOURCE["authentication"][0]
    comparison, before, after, _ = await begin(record)
    seed = next(row for row in after["postgres"]["users"] if row["id"] == 1000000000000000001)
    seed["created_at"] += timedelta(microseconds=1)
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


@pytest.mark.parametrize("offset", [timedelta(milliseconds=-3), timedelta(microseconds=1)])
async def test_new_database_date_must_be_inside_its_actual_database_window(offset):
    record = SOURCE["management"][1]
    comparison, before, after, _ = await begin(record)
    row = after["postgres"]["permissions"][0]
    assert row["id"] == record["response"]["id"] or str(row["id"]) == record["response"]["id"]
    edge = before["databaseStarted"] if offset < timedelta(0) else after["databaseFinished"]
    row["created_at"] = edge + offset
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_host_login_date_cannot_borrow_a_wider_database_window():
    record = SOURCE["authentication"][2]
    comparison, before, after, _ = await begin(record)
    after["databaseFinished"] += timedelta(hours=1)
    author = next(row for row in after["postgres"]["users"] if row["username"].startswith("v9_"))
    author["last_login_at"] = instant(record["finished"]) + SHIFT + timedelta(milliseconds=1)
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_source_unchanged_date_cannot_be_replaced_with_a_fresh_valid_date():
    record = SOURCE["documentAttempts"][2]
    comparison, before, after, _ = await begin(record)
    after["postgres"]["documents"][0]["updated_at"] = instant(record["started"]) + SHIFT
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_native_object_id_and_full_mongo_fields_are_verified():
    record = SOURCE["documentAttempts"][0]
    comparison, before, after, _ = await begin(record)
    await finish(comparison, record, before, after)
    changed = copy.deepcopy(after)
    changed["mongo"][0]["_id"] = ObjectId("000000000000000000000001")
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, changed)


async def test_new_ids_bind_the_callers_dictionary_and_cannot_be_rebound():
    record = SOURCE["management"][1]
    comparison, before, after, aliases = await begin(record)
    original = record["response"]["id"]
    row = next(row for row in after["postgres"]["permissions"] if str(row["id"]) == original)
    row["id"] = 777000000000000001
    await finish(comparison, record, before, after)
    assert aliases[original] == "777000000000000001"
    row["id"] += 1
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


@pytest.mark.parametrize(
    "mutation", ["owner_key", "owner_value", "owner_ttl", "token_pair", "extra_key"]
)
async def test_redis_ownership_and_activation_both_keys_are_required(mutation):
    record = SOURCE["authentication"][0]
    comparison, before, after, _ = await begin(record)
    if mutation == "owner_key":
        after["redis"][0]["key"] = "_v9_http_owner"
    elif mutation == "owner_value":
        after["redis"][0]["value"] = "someone_else"
    elif mutation == "owner_ttl":
        after["redis"][0]["pttl"] = 500
    elif mutation == "token_pair":
        after["redis"][1]["value"] = "1000000000000000001"
    else:
        after["redis"].append({"key": "unexpected", "type": "string", "value": "1", "pttl": 5})
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_random_activation_token_binds_through_user_key_and_reverse_key():
    record = SOURCE["authentication"][0]
    comparison, before, after, aliases = await begin(record)
    original = record["after"]["redis"][2]["value"]
    generated = "ab" * 32
    after["redis"][1]["key"] = "email:activation:token:" + generated
    after["redis"][2]["value"] = generated
    await finish(comparison, record, before, after)
    assert aliases[original] == generated
    after["redis"][2]["value"] = "cd" * 32
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


@pytest.mark.parametrize("ttl", [-1, 0, 600001])
async def test_reset_code_requires_expiring_ten_minute_ttl(ttl):
    record = SOURCE["authentication"][5]
    comparison, before, after, _ = await begin(record)
    after["redis"][1]["pttl"] = ttl
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_reset_code_random_value_is_bound_then_consumed():
    record = SOURCE["authentication"][5]
    comparison, before, after, aliases = await begin(record)
    original = record["after"]["redis"][1]["value"]
    after["redis"][1]["value"] = "123789"
    await finish(comparison, record, before, after)
    assert aliases[original] == "123789"
    reset = SOURCE["authentication"][6]
    current_before = actual(reset["before"])
    current_before["redis"][1]["value"] = "123789"
    await comparison.compare_before(reset["before"], current_before)
    current_after = actual(reset["after"])
    current_after["redis"].append(current_before["redis"][1])
    with pytest.raises(AssertionError):
        await finish(comparison, reset, current_before, current_after)


async def test_bcrypt_hash_must_encode_the_observed_plaintext_and_then_stay_unchanged():
    record = SOURCE["authentication"][0]
    comparison, before, after, aliases = await begin(record)
    author = next(row for row in after["postgres"]["users"] if row["username"].startswith("v9_"))
    original = author["password"]
    author["password"] = bcrypt.hashpw(b"synthetic-pipeline-password", bcrypt.gensalt(10)).decode()
    await finish(comparison, record, before, after)
    assert aliases[original] == author["password"]
    author["password"] = bcrypt.hashpw(b"wrong-password", bcrypt.gensalt(10)).decode()
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_password_reset_must_not_keep_the_previous_valid_hash():
    record = SOURCE["authentication"][6]
    comparison, before, after, _ = await begin(record)
    username = SOURCE["authentication"][0]["request"]["body"]["username"]
    old = next(row for row in before["postgres"]["users"] if row["username"] == username)
    current = next(row for row in after["postgres"]["users"] if row["username"] == username)
    current["password"] = old["password"]
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_all_observed_default_snapshots_accept_native_dates_and_preserve_state():
    comparison = PipelineState(SOURCE, {}, OWNER)
    records = sorted(
        SOURCE["authentication"] + SOURCE["management"] + SOURCE["documentAttempts"],
        key=lambda record: record["started"],
    )
    for record in records:
        before, after = actual(record["before"]), actual(record["after"])
        await comparison.compare_before(record["before"], before)
        await finish(comparison, record, before, after)


async def test_removed_link_id_cannot_be_reused_for_a_new_original_link():
    record = SOURCE["management"][5]
    comparison, before, after, _ = await begin(record)
    author = SOURCE["authentication"][0]["response"]["userId"]
    prior = next(row for row in before["postgres"]["links"] if str(row["user_id"]) == author)
    current = next(row for row in after["postgres"]["links"] if str(row["user_id"]) == author)
    assert current["id"] != prior["id"]
    current["id"] = prior["id"]
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


async def test_persisting_reset_code_ttl_must_decay_not_be_silently_renewed(monkeypatch):
    monkeypatch.setattr("tests.support.v9_pipeline_state.time.monotonic", lambda: 100.0)
    record = SOURCE["authentication"][5]
    comparison, before, after, _ = await begin(record)
    await finish(comparison, record, before, after)
    monkeypatch.setattr("tests.support.v9_pipeline_state.time.monotonic", lambda: 110.0)
    unchanged = actual(record["after"])
    with pytest.raises(AssertionError):
        await comparison.compare_before(record["after"], unchanged)


async def test_reissued_bcrypt_hash_is_rejected_when_source_hash_was_unchanged():
    record = SOURCE["authentication"][2]
    comparison, before, after, _ = await begin(record)
    author = next(row for row in after["postgres"]["users"] if row["username"].startswith("v9_"))
    author["password"] = bcrypt.hashpw(b"synthetic-pipeline-password", bcrypt.gensalt(10)).decode()
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


class MemoryConnection:
    def __init__(self, rows):
        self.rows = rows
        self.times = iter(
            [datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC)]
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def scalar(self, statement):
        assert str(statement) == "SELECT clock_timestamp()"
        return next(self.times)

    async def execute(self, statement):
        query = str(statement)
        assert query.startswith("SELECT * FROM ") and query.endswith(" ORDER BY id")
        rows = self.rows[query.removeprefix("SELECT * FROM ").removesuffix(" ORDER BY id")]
        return SimpleNamespace(mappings=lambda: rows)


class MemoryRedis:
    def __init__(self, *, owner=OWNER):
        self.owner = owner

    async def get(self, key):
        assert key == "_v9_pipeline_owner"
        return self.owner

    async def type(self, key):
        assert key == "_v9_pipeline_owner"
        return "string"

    async def pttl(self, key):
        assert key == "_v9_pipeline_owner"
        return -1

    async def scan_iter(self):
        yield "_v9_pipeline_owner"


async def test_snapshot_retains_all_sql_columns_and_converts_only_verified_mongo(monkeypatch):
    names = {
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
    rows = {
        table: [{"id": index, "nullable": None, "flag": False}]
        for index, table in enumerate(names.values(), 1)
    }
    connection = MemoryConnection(rows)
    storage = SimpleNamespace(
        postgres=SimpleNamespace(engine=SimpleNamespace(connect=lambda: connection))
    )

    async def verified(_storage):
        assert _storage is storage
        return {
            "mongo": [
                {
                    "_id": "000000000000000000000009",
                    "documentId": "9",
                    "createdAt": "2026-01-01T00:00:00.123000",
                    "updatedAt": "2026-01-01T00:00:00.123000",
                    "content": "full body",
                }
            ]
        }

    monkeypatch.setattr("tests.support.v9_pipeline_state.verified_document_snapshot", verified)
    result = await PipelineState(SOURCE, {}, OWNER).snapshot(storage, MemoryRedis())
    assert result["postgres"] == {name: rows[table] for name, table in names.items()}
    assert result["mongo"] == [
        {
            "_id": ObjectId("000000000000000000000009"),
            "documentId": "9",
            "createdAt": datetime(2026, 1, 1, 0, 0, 0, 123000, tzinfo=UTC),
            "updatedAt": datetime(2026, 1, 1, 0, 0, 0, 123000, tzinfo=UTC),
            "content": "full body",
        }
    ]
    assert result["redis"] == [
        {"key": "_v9_pipeline_owner", "type": "string", "value": OWNER, "pttl": -1}
    ]
    assert result["databaseStarted"] == datetime(2026, 1, 1, tzinfo=UTC)
    assert result["databaseFinished"] == datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC)


async def test_snapshot_rejects_wrong_owner_before_touching_databases():
    with pytest.raises(AssertionError, match="owner"):
        await PipelineState(SOURCE, {}, OWNER).snapshot(None, MemoryRedis(owner="other"))


async def test_snapshot_preserves_accepted_journal_validation_failure(monkeypatch):
    rows = {
        name: []
        for name in (
            "kh_user",
            "kh_role",
            "kh_user_role",
            "kh_permission",
            "kh_role_permission",
            "kh_user_permission",
            "kh_team",
            "kh_team_member",
            "kh_document",
            "kh_document_review",
        )
    }
    connection = MemoryConnection(rows)
    storage = SimpleNamespace(
        postgres=SimpleNamespace(engine=SimpleNamespace(connect=lambda: connection))
    )

    async def invalid_journal(_storage):
        raise AssertionError("journal ownership")

    monkeypatch.setattr(
        "tests.support.v9_pipeline_state.verified_document_snapshot", invalid_journal
    )
    with pytest.raises(AssertionError, match="journal ownership"):
        await PipelineState(SOURCE, {}, OWNER).snapshot(storage, MemoryRedis())


async def test_first_baseline_cannot_accept_later_dynamic_rows_without_their_write_window():
    state = SOURCE["documentAttempts"][0]["before"]
    with pytest.raises(AssertionError, match="initial"):
        await PipelineState(SOURCE, {}, OWNER).compare_before(state, actual(state))


async def test_random_token_is_not_rewritten_when_it_contains_an_original_user_id():
    record = SOURCE["authentication"][0]
    comparison, before, after, aliases = await begin(record)
    old_id = record["response"]["userId"]
    new_id = "777000000000000001"
    generated = old_id + "a" * (64 - len(old_id))
    for row in after["postgres"]["users"]:
        if str(row["id"]) == old_id:
            row["id"] = int(new_id)
    for row in after["postgres"]["links"]:
        if str(row["user_id"]) == old_id:
            row["user_id"] = int(new_id)
    after["redis"][1]["key"] = "email:activation:token:" + generated
    after["redis"][1]["value"] = new_id
    after["redis"][2]["key"] = "email:activation:user:" + new_id
    after["redis"][2]["value"] = generated
    await finish(comparison, record, before, after)
    assert aliases[record["after"]["redis"][2]["value"]] == generated


@pytest.mark.parametrize("index", [0, 5])
async def test_first_random_redis_keys_cannot_have_a_sixty_second_lifetime(index):
    record = SOURCE["authentication"][index]
    comparison, before, after, _ = await begin(record)
    for row in after["redis"]:
        if row["key"] != "_v9_pipeline_owner":
            row["pttl"] = 60_000
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)


@pytest.mark.parametrize("index", [0, 5])
async def test_first_ttl_validation_also_checks_the_source_window(index):
    record = SOURCE["authentication"][index]
    comparison, before, after, _ = await begin(record)
    altered = copy.deepcopy(record)
    for row in altered["after"]["redis"]:
        if row["key"] != "_v9_pipeline_owner":
            row["pttl"] = 60_000
    with pytest.raises(AssertionError):
        await finish(comparison, altered, before, after)


async def test_all_three_fixed_seed_password_hashes_cannot_be_replaced_by_valid_rehash():
    state = SOURCE["authentication"][0]["before"]
    changed = actual(state)
    new_hash = bcrypt.hashpw(b"123456", bcrypt.gensalt(10)).decode()
    assert len(changed["postgres"]["users"]) == 3
    for user in changed["postgres"]["users"]:
        user["password"] = new_hash
    with pytest.raises(AssertionError):
        await PipelineState(SOURCE, {}, OWNER).compare_before(state, changed)


async def test_ttl_uses_real_snapshot_sampling_not_later_password_comparison_time(monkeypatch):
    record = SOURCE["authentication"][0]
    comparison, before, after, _ = await begin(record)
    tables = {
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

    def connect():
        connection = MemoryConnection(
            {table: after["postgres"][name] for name, table in tables.items()}
        )
        connection.times = iter([after["databaseStarted"], after["databaseFinished"]])
        return connection

    storage = SimpleNamespace(postgres=SimpleNamespace(engine=SimpleNamespace(connect=connect)))

    class SampledRedis:
        async def get(self, key):
            return next(row["value"] for row in after["redis"] if row["key"] == key)

        async def type(self, _key):
            return "string"

        async def pttl(self, key):
            return next(row["pttl"] for row in after["redis"] if row["key"] == key)

        async def scan_iter(self):
            for row in after["redis"]:
                yield row["key"]

    async def verified(_storage):
        return {"mongo": []}

    monkeypatch.setattr("tests.support.v9_pipeline_state.verified_document_snapshot", verified)
    start = instant(record["started"]) + SHIFT
    monkeypatch.setattr(
        "tests.support.v9_pipeline_state._sampling_clock",
        lambda: (start + timedelta(seconds=10), 100.0),
    )
    for row in after["redis"][1:]:
        row["pttl"] = 86_391_000
    sampled = await comparison.snapshot(storage, SampledRedis())
    # Ten seconds passed before Redis sampling; comparison itself is much later.
    monkeypatch.setattr("tests.support.v9_pipeline_state.time.monotonic", lambda: 10_000.0)
    await finish(comparison, record, before, sampled)
    monkeypatch.setattr(
        "tests.support.v9_pipeline_state._sampling_clock",
        lambda: (start + timedelta(seconds=11), 101.0),
    )
    for row in after["redis"][1:]:
        row["pttl"] -= 1000
    later = await comparison.snapshot(storage, SampledRedis())
    monkeypatch.setattr("tests.support.v9_pipeline_state.time.monotonic", lambda: 20_000.0)
    await comparison.compare_before(record["after"], later)


async def test_observed_no_review_sequence_includes_non_http_replay_snapshots():
    replay = [row for row in NO_REVIEW["documentAttempts"] if row["kind"] == "replay-index"]
    assert len(replay) == 2 and all("request" not in row for row in replay)
    comparison = PipelineState(NO_REVIEW, {}, OWNER)
    records = sorted(
        NO_REVIEW["authentication"] + NO_REVIEW["management"] + NO_REVIEW["documentAttempts"],
        key=lambda record: record["started"],
    )
    for record in records:
        before, after = actual(record["before"]), actual(record["after"])
        await comparison.compare_before(record["before"], before)
        await finish(comparison, record, before, after)


async def test_non_http_replay_still_rejects_unrelated_state_change():
    record = next(row for row in NO_REVIEW["documentAttempts"] if row["kind"] == "replay-index")
    comparison, before, after, _ = await begin(record, NO_REVIEW)
    after["postgres"]["users"][0]["email"] = "unexpected@synthetic.invalid"
    with pytest.raises(AssertionError):
        await finish(comparison, record, before, after)
