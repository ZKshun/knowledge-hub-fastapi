"""Original BIGINT parsing after plan reuse and after a concurrent row deletion."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.reviews.models import ReviewRecord, ReviewTaskQuery
from knowledge_hub.modules.reviews.store import PostgresReviewStore
from tests.support.storage import Databases

ROOT = Path(__file__).parents[3]
FIXTURES = ROOT / "tests/fixtures/contracts/v6/reviews"
CAPTURE = json.loads((FIXTURES / "bigint.json").read_text(encoding="utf-8"))


def wire(record: ReviewRecord | None) -> Any:
    if record is None:
        return None
    return {
        "id": record.id,
        "documentId": record.document_id,
        "reviewerId": record.reviewer_id,
        "reviewerName": record.reviewer_name,
        "reviewResult": record.review_result,
        "reviewComment": record.review_comment,
        "beforeStatus": record.before_status,
        "reviewedAt": record.reviewed_at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        if record.reviewed_at
        else None,
        "createdAt": record.created_at.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
    }


def error_wire(error: DBAPIError) -> dict[str, object]:
    return {
        "kind": "error",
        "code": getattr(error.orig, "sqlstate", None),
        "message": str(error.orig.__cause__),
    }


async def read(store: PostgresReviewStore, operation: str, raw: str) -> Any:
    try:
        if operation == "current":
            value = wire(await store.find_pending(DocumentId(raw), latest=True))
        elif operation == "pending_any":
            value = wire(await store.find_pending(DocumentId(raw)))
        elif operation == "find_review":
            value = wire(await store.find_review(raw))
        else:
            value = [wire(row) for row in await store.history(DocumentId(raw))]
        return {"kind": "success", "value": value}
    except DBAPIError as error:
        return error_wire(error)


@pytest.mark.parametrize("operation", ["current", "history", "find_review", "pending_any"])
async def test_original_bigint_reads_survive_generic_plan(
    databases: Databases, operation: str
) -> None:
    await databases.migrate()
    store = PostgresReviewStore(databases.postgres)
    async with databases.postgres.sessions.begin() as session:
        await session.execute(
            text(
                "INSERT INTO kh_document_review(id,document_id,before_status,review_result,created_at) "
                "VALUES(201,101,0,1,'2024-01-02 03:04:05.678'),"
                "(202,101,0,2,'2024-01-02 03:04:06.678')"
            )
        )
    statements: list[str] = []
    event.listen(
        databases.postgres.engine.sync_engine,
        "before_cursor_execute",
        lambda _c, _u, statement, _p, _x, _m: statements.append(statement),
    )
    for index in range(7):
        await read(store, operation, str(2000 + index))
    mismatches = []
    for record in (item for item in CAPTURE["reads"] if item["operation"] == operation):
        statements.clear()
        actual = await read(store, operation, record["input"])
        expected = {
            key: value for key, value in record["outcome"].items() if key not in ("name", "status")
        }
        if actual != expected:
            mismatches.append((record["input"], expected, actual))
        assert len(statements) == len(record["trace"]) == 1
    assert await store.count_pending() == CAPTURE["count"]["value"] == 0
    assert (await store.page_tasks(ReviewTaskQuery())).total == 0
    if operation == "current":
        async with databases.postgres.sessions() as session:
            plans = (
                await session.execute(
                    text(
                        "SELECT generic_plans,custom_plans FROM pg_prepared_statements "
                        "WHERE statement LIKE '%kh_document_review%' "
                        "AND statement NOT LIKE '%pg_prepared_statements%'"
                    )
                )
            ).all()
        assert any(generic > 0 and custom == 5 for generic, custom in plans), plans
    assert not mismatches


@pytest.mark.parametrize("index", range(7))
async def test_original_zero_row_update_still_checks_bigint(
    databases: Databases, monkeypatch: pytest.MonkeyPatch, index: int
) -> None:
    await databases.migrate()
    store = PostgresReviewStore(databases.postgres)
    async with databases.postgres.sessions.begin() as session:
        await session.execute(
            text(
                "INSERT INTO kh_document_review(id,document_id,before_status,created_at) "
                "VALUES(201,101,0,'2024-01-02 03:04:05.678')"
            )
        )
    current = await store.find_review("201")
    assert current is not None
    record = CAPTURE["writes"][index]
    original = store._write_update
    # Reuse the same UPDATE shape on missing IDs, so a generic plan cannot
    # defer a malformed SET parameter until a row happens to match.
    for warmup in range(7):
        await original(str(2000 + warmup), {"reviewer_id": "42", "review_result": 1})
    deleted = False

    async def delete_before_update(review_id: str, changes: dict[str, object]) -> None:
        nonlocal deleted
        async with databases.postgres.sessions.begin() as other_session:
            await other_session.execute(text("DELETE FROM kh_document_review WHERE id=201"))
        deleted = True
        await original(review_id, changes)

    monkeypatch.setattr(store, "_write_update", delete_before_update)
    try:
        actual = {
            "kind": "success",
            "value": wire(
                await store.save_review(
                    current, replace(current, reviewer_id=record["input"], review_result=1)
                )
            ),
        }
    except DBAPIError as error:
        actual = error_wire(error)
    assert deleted and await store.find_review("201") is None
    expected = {
        key: value for key, value in record["outcome"].items() if key not in ("name", "status")
    }
    assert actual == expected


def test_bigint_supplement_is_bound_to_original_and_collector() -> None:
    manifest = json.loads((FIXTURES / "bigint-manifest.json").read_text(encoding="utf-8"))
    assert manifest["sourceCommit"] == "95917a30f695cb8df97e1f7f0060aeba033b50ab"
    assert manifest["node"] == "v22.23.2"
    assert (
        hashlib.sha256((ROOT / manifest["recipe"]["path"]).read_bytes()).hexdigest()
        == manifest["recipe"]["sha256"]
    )
    assert (
        hashlib.sha256((FIXTURES / "bigint.json").read_bytes()).hexdigest()
        == manifest["output"]["sha256"]
    )
    assert (
        hashlib.sha256((FIXTURES.parent / "source-build-manifest.json").read_bytes()).hexdigest()
        == manifest["buildManifestSha256"]
    )
    assert len(CAPTURE["reads"]) == 80 and len(CAPTURE["writes"]) == 7
