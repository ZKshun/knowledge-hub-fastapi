import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.models import RegisterCommand
from knowledge_hub.modules.identity.store import PostgresIdentityStore
from knowledge_hub.modules.identity.user_service import UserService
from tests.integration.identity.test_v8_identity_storage import v8_postgres as v8_postgres
from tests.support.v8_identity import OBSERVED, seed
from tests.support.v9_permission_legacy import HistoricalPermissionReader


@pytest.mark.parametrize(
    "record", [r for r in OBSERVED if r["input"]["op"].startswith("race")], ids=lambda r: r["name"]
)
async def test_original_identity_races_keep_partial_persistence(v8_postgres, record):
    await seed(v8_postgres, record)
    subject = PostgresIdentityStore(v8_postgres)
    operation = record["input"]["op"]
    method = {
        "raceRegister": "find_user_by_username",
        "raceAssign": "find_user_role",
        "raceEmail": "find_user_by_email",
        "raceReplace": "delete_user_links",
    }[operation]
    original = getattr(subject, method)
    both = asyncio.Event()
    entered = 0

    async def boundary(*args):
        nonlocal entered
        result = await original(*args)
        assert result is None
        entered += 1
        if entered == 2:
            both.set()
        await asyncio.wait_for(both.wait(), 5)
        return result

    setattr(subject, method, boundary)
    ids = [t["value"] for t in record["trace"] if t["kind"] == "id"]
    hashes = [
        t["value"] for t in record["trace"] if t["kind"] == "return" and t.get("stage") == "hash"
    ]
    used = []

    def next_id():
        result = ids[len(used)]
        used.append(result)
        return result

    async def encode(password, rounds):
        assert password == "synthetic-password" and rounds == 10
        return hashes.pop(0)

    users = UserService(
        permissions=HistoricalPermissionReader(),
        store=subject,
        passwords=SimpleNamespace(hash=encode),
        ids=SimpleNamespace(next_id=next_id),
        clock=SimpleNamespace(),
    )

    async def call(index):
        if operation == "raceRegister":
            return await users.register(
                RegisterCommand(username="race-user", password="synthetic-password")
            )
        if operation == "raceEmail":
            return await users.register(
                RegisterCommand(
                    username=("left-email", "right-email")[index],
                    password="synthetic-password",
                    email="shared@example.invalid",
                )
            )
        if operation == "raceReplace":
            return await users.replace_roles("101", record["input"]["roleSets"][index])
        return await users.assign_role("101", "ROLE_ADMIN")

    results = await asyncio.gather(call(0), call(1), return_exceptions=True)
    failures = [r for r in results if isinstance(r, BaseException)]
    expected_failures = [r["error"] for r in record["outcome"]["value"] if not r["ok"]]
    assert len(failures) == len(expected_failures)
    for error, expected in zip(failures, expected_failures, strict=True):
        assert isinstance(error, DBAPIError)
        assert error.orig.sqlstate == expected["code"] == "23505"
        assert expected["constraint"] in str(error.orig)
    assert used == ids
    assert entered == 2
    await check_race_rows(v8_postgres, record, operation, results)


async def check_race_rows(v8_postgres, record, operation, results):
    async with v8_postgres.engine.connect() as connection:
        rows = (
            (await connection.execute(text("SELECT * FROM kh_user ORDER BY id"))).mappings().all()
        )
        links = (
            (await connection.execute(text("SELECT * FROM kh_user_role ORDER BY id")))
            .mappings()
            .all()
        )
        assert len(rows) == len(record["after"]["users"])
        assert len(links) == len(record["after"]["links"])
        if operation in {"raceRegister", "raceEmail"}:
            successes = [r for r in results if not isinstance(r, BaseException)]
            for result in successes:
                assert result.email_verification_required is UNDEFINED
                row = next(r for r in rows if str(r.id) == result.user_id)
                assert row.status == row.email_verified == 1 and row.deleted is False
                assert row.email == ("shared@example.invalid" if operation == "raceEmail" else None)
                assert row.real_name is None and row.avatar is None and row.last_login_at is None
                assert sum(link.user_id == row.id and link.role_id == 201 for link in links) == 1
        if operation == "raceReplace":
            expected_roles = {
                r["role_id"] for r in record["after"]["links"] if r["user_id"] == "101"
            }
            assert {str(r.role_id) for r in links if r.user_id == 101} == expected_roles
        # Fixed preexisting accounts and roles must survive each partial operation.
        for source in record["before"]["users"]:
            row = next(r for r in rows if str(r.id) == source["id"])
            for key in (
                "username",
                "password",
                "email",
                "real_name",
                "avatar",
                "status",
                "email_verified",
                "deleted",
            ):
                assert row[key] == source[key]
