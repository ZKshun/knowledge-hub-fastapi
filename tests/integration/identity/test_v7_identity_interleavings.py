import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.modules.identity.models import RegisterCommand
from knowledge_hub.modules.identity.service import UserService
from tests.integration.identity.test_v7_identity_store import OBSERVED, seed, sqlstate, store
from tests.support.v9_permission_legacy import HistoricalPermissionReader


@pytest.mark.parametrize("name", ["register-same-username-race", "assign-same-pair-race"])
async def test_read_then_save_races_keep_one_pg_unique_failure(identity_postgres, name):
    record = next(item for item in OBSERVED if item["name"] == name)
    await seed(identity_postgres, record)
    subject = store(identity_postgres)
    is_register = name.startswith("register")
    method_name = "find_user_by_username" if is_register else "find_user_role"
    original = getattr(subject, method_name)
    entered = 0
    both = asyncio.Event()

    async def read_then_wait(*args):
        nonlocal entered
        result = await original(*args)
        assert result is None
        entered += 1
        if entered == 2:
            both.set()
        await asyncio.wait_for(both.wait(), 5)
        return result

    setattr(subject, method_name, read_then_wait)
    ids = [event["value"] for event in record["trace"] if event["kind"] == "id"]
    hashes = [
        event["value"]
        for event in record["trace"]
        if event.get("kind") == "return" and event.get("stage") == "hash"
    ]
    used = []

    def next_id():
        identifier = ids[len(used)]
        used.append(identifier)
        return identifier

    async def encode(password, rounds):
        assert password == "synthetic-password" and rounds == 10
        return hashes.pop(0)

    users = UserService(
        permissions=HistoricalPermissionReader(),
        store=subject,
        passwords=SimpleNamespace(hash=encode),
        ids=SimpleNamespace(next_id=next_id),
        clock=SimpleNamespace(now=lambda: datetime.now(UTC)),
    )

    async def call():
        if is_register:
            return await users.register(
                RegisterCommand(username="race-user", password="synthetic-password")
            )
        return await users.assign_role("101", "ROLE_ADMIN")

    results = await asyncio.gather(call(), call(), return_exceptions=True)
    failures = [result for result in results if isinstance(result, BaseException)]
    assert len(failures) == 1 and isinstance(failures[0], DBAPIError)
    source_failure = next(item["error"] for item in record["outcome"]["value"] if not item["ok"])
    assert sqlstate(failures[0]) == source_failure["code"] == "23505"
    assert source_failure["constraint"] in str(failures[0].orig)
    assert used == ids
    async with identity_postgres.engine.connect() as connection:
        users_count = await connection.scalar(text("SELECT count(*) FROM kh_user"))
        links_count = await connection.scalar(text("SELECT count(*) FROM kh_user_role"))
        assert users_count == len(record["after"]["users"])
        assert links_count == len(record["after"]["links"])
        if is_register:
            success = next(result for result in results if not isinstance(result, BaseException))
            row_id = await connection.scalar(
                text("SELECT id FROM kh_user WHERE username='race-user'")
            )
            assert str(row_id) == success.user_id
            linked = await connection.scalar(
                text("SELECT count(*) FROM kh_user_role WHERE user_id=:id AND role_id=201"),
                {"id": row_id},
            )
            assert linked == 1
