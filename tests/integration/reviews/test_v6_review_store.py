"""Real PostgreSQL store results and query counts from the original TypeORM capture."""

import importlib
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from knowledge_hub.core.identifiers import DocumentId
from tests.support.storage import Databases

FIXTURES = Path(__file__).parents[2] / "fixtures/contracts/v6/reviews"
CAPTURE = json.loads((FIXTURES / "direct.json").read_text(encoding="utf-8"))
RECORDS = {record["recipe"]["name"]: record for record in CAPTURE["records"]}
STAMP = datetime(2024, 1, 2, 3, 4, 5, 678000, tzinfo=UTC)


def store_type() -> Any:
    try:
        return importlib.import_module("knowledge_hub.modules.reviews.store").PostgresReviewStore
    except ModuleNotFoundError:
        pytest.fail("The mapped real PostgreSQL review store has not been implemented")


def date(value: dict[str, str] | None) -> datetime | None:
    return datetime.fromisoformat(value["$date"].replace("Z", "+00:00")) if value else None


def wire(review: Any) -> dict[str, Any]:
    def stamp(value: datetime | None) -> Any:
        return (
            {
                "$date": value.astimezone(UTC)
                .isoformat(timespec="milliseconds")
                .replace("+00:00", "Z")
            }
            if value
            else None
        )

    return {
        "id": review.id,
        "documentId": review.document_id,
        "reviewerId": review.reviewer_id,
        "reviewerName": review.reviewer_name,
        "reviewResult": review.review_result,
        "reviewComment": review.review_comment,
        "beforeStatus": review.before_status,
        "reviewedAt": stamp(review.reviewed_at),
        "createdAt": stamp(review.created_at),
    }


async def seed(databases: Databases, rows: list[dict[str, Any]]) -> None:
    await databases.migrate()
    async with databases.postgres.engine.begin() as connection:
        for row in rows:
            await connection.exec_driver_sql(
                "INSERT INTO kh_document_review(id,document_id,reviewer_id,reviewer_name,review_result,review_comment,before_status,reviewed_at,created_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)",
                (
                    int(row["id"]),
                    int(row["document_id"]),
                    int(row["reviewer_id"]) if row["reviewer_id"] is not None else None,
                    row["reviewer_name"],
                    row["review_result"],
                    row["review_comment"],
                    row["before_status"],
                    date(row["reviewed_at"]).replace(tzinfo=None) if row["reviewed_at"] else None,
                    date(row["created_at"]).replace(tzinfo=None),
                ),
            )


QUERY_CASES = [
    name
    for name, record in RECORDS.items()
    if record["recipe"]["op"] in ("list", "count", "current", "history")
]


@pytest.mark.parametrize("name", QUERY_CASES)
async def test_real_queries_match_original_rows_and_lazy_count(
    databases: Databases, name: str
) -> None:
    store_class = store_type()
    from knowledge_hub.modules.reviews.models import ReviewTaskQuery

    record = RECORDS[name]
    await seed(databases, record["before"]["reviews"])
    statements: list[str] = []
    event.listen(
        databases.postgres.engine.sync_engine,
        "before_cursor_execute",
        lambda _c, _u, statement, _p, _x, _m: statements.append(statement),
    )
    store = store_class(databases.postgres)
    operation = record["recipe"]["op"]
    if operation == "list":
        query = record["recipe"].get("query", {})
        result = await store.page_tasks(
            ReviewTaskQuery(
                status=query.get("status"),
                page=query.get("page", 1),
                page_size=query.get("pageSize", 20),
            )
        )
        actual: Any = {
            "items": [wire(item) for item in result.items],
            "total": result.total,
            "page": result.page,
            "pageSize": result.page_size,
        }
    elif operation == "count":
        actual = await store.count_pending()
    elif operation == "current":
        current = await store.find_pending(DocumentId("101"), latest=True)
        actual = wire(current) if current is not None else None
    else:
        actual = [wire(item) for item in await store.history(DocumentId("101"))]
    assert actual == record["result"]["value"]
    actual_reads = [
        statement for statement in statements if statement.lstrip().upper().startswith("SELECT")
    ]
    source_reads = [item["query"] for item in record["trace"] if item["kind"] == "sql"]
    assert len(actual_reads) == len(source_reads)
    assert ["COUNT(" in statement.upper() for statement in actual_reads] == [
        "COUNT(" in statement.upper() for statement in source_reads
    ]


async def test_pending_insert_uses_database_defaults_after_existing_id_lookup(
    databases: Databases,
) -> None:
    store = store_type()(databases.postgres)
    await seed(databases, [])
    statements: list[str] = []
    event.listen(
        databases.postgres.engine.sync_engine,
        "before_cursor_execute",
        lambda _c, _u, statement, _p, _x, _m: statements.append(statement),
    )
    before = datetime.now(UTC)
    saved = await store.insert_pending("301", DocumentId("000101"), 1)
    after = datetime.now(UTC)
    loaded = await store.find_review("+301")
    assert loaded is not None
    assert loaded.document_id == "101" and loaded.before_status == 1
    assert (
        loaded.reviewer_id is None and loaded.reviewer_name is None and loaded.review_result is None
    )
    assert loaded.review_comment is None and loaded.reviewed_at is None
    assert (
        before.replace(microsecond=before.microsecond // 1000 * 1000) <= loaded.created_at <= after
    )
    assert loaded.created_at.microsecond % 1000 == 0
    assert saved.created_at == loaded.created_at
    assert statements[0].lstrip().upper().startswith("SELECT")
    assert statements[1].lstrip().upper().startswith("INSERT")


@pytest.mark.parametrize(
    "name",
    [
        "approve-defaults",
        "approve-reviewer-00042",
        "approve-reviewer-+42",
        "approve-reviewer-0x2a",
        "approve-unicode",
    ],
)
async def test_review_save_keeps_original_values_and_bigint_binding(
    databases: Databases, name: str
) -> None:
    store = store_type()(databases.postgres)
    record = RECORDS[name]
    await seed(databases, record["before"]["reviews"])
    current = await store.find_review("201")
    assert current is not None
    decision = record["recipe"].get("decision", {})
    target = replace(
        current,
        review_result=1,
        reviewer_id=decision.get("reviewerId"),
        reviewer_name=decision.get("reviewerName", "审核员"),
        review_comment=decision.get("reviewComment"),
        reviewed_at=STAMP,
    )
    await store.save_review(current, target)
    loaded = await store.find_review("201")
    expected = record["after"]["reviews"][0]
    assert loaded is not None
    assert (
        loaded.reviewer_id,
        loaded.reviewer_name,
        loaded.review_comment,
        loaded.review_result,
    ) == (
        expected["reviewer_id"],
        expected["reviewer_name"],
        expected["review_comment"],
        expected["review_result"],
    )
    assert loaded.created_at == current.created_at


@pytest.mark.parametrize(
    "name",
    [
        "approve-reviewer-empty",
        "approve-reviewer-bad",
        "approve-reviewer-9223372036854775808",
        "approve-comment-nul",
    ],
)
async def test_invalid_review_save_leaves_pending_row(databases: Databases, name: str) -> None:
    store = store_type()(databases.postgres)
    record = RECORDS[name]
    await seed(databases, record["before"]["reviews"])
    current = await store.find_review("201")
    assert current is not None
    decision = record["recipe"]["decision"]
    with pytest.raises(DBAPIError):
        await store.save_review(
            current,
            replace(
                current,
                review_result=1,
                reviewer_id=decision.get("reviewerId"),
                review_comment=decision.get("reviewComment"),
                reviewed_at=STAMP,
            ),
        )
    assert await store.find_review("201") == current


async def test_save_reload_preserves_whole_snapshot_overwrite_and_skips_noop(
    databases: Databases,
) -> None:
    store = store_type()(databases.postgres)
    await seed(databases, RECORDS["approve-defaults"]["before"]["reviews"])
    current = await store.find_review("201")
    assert current is not None
    await store.save_review(
        current, replace(current, review_result=2, review_comment="other decision")
    )
    await store.save_review(current, replace(current, review_result=1))
    latest = await store.find_review("201")
    assert latest is not None and latest.review_result == 1 and latest.review_comment is None
    async with databases.postgres.engine.begin() as connection:
        await connection.execute(
            text(
                "CREATE FUNCTION review_fail_update() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'must not update'; END $$"
            )
        )
        await connection.execute(
            text(
                "CREATE TRIGGER review_fail_update BEFORE UPDATE ON kh_document_review FOR EACH ROW EXECUTE FUNCTION review_fail_update()"
            )
        )
    assert await store.save_review(latest, latest) == latest
