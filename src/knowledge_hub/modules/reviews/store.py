# Save/reload/diff and lazy-count behavior adapted from TypeORM 0.3.27:
# EntityPersistExecutor, SubjectChangedColumnsComputer, and SelectQueryBuilder.
# Modified 2026-12-01. Fixed-source MIT notice: THIRD_PARTY_NOTICES.md and
# licenses/third-party/typeorm-0.3.27.txt (the npm package omits LICENSE).

from dataclasses import asdict, replace
from datetime import datetime

from sqlalchemy import func, insert, select, update
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql import Select
from sqlalchemy.sql.elements import Cast, ColumnElement

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.text import node_utf8_string
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.integrations.postgres.identifiers import bigint_parameter
from knowledge_hub.modules.reviews.models import ReviewPage, ReviewRecord, ReviewTaskQuery
from knowledge_hub.modules.reviews.storage_models import ReviewRow, node_date, to_record


class PostgresReviewStore:
    def __init__(self, postgres: PostgresDatabase) -> None:
        self.postgres = postgres

    async def find_review(self, review_id: str) -> ReviewRecord | None:
        async with self.postgres.sessions() as session:
            result = (
                await session.execute(_identified_rows(ReviewRow.id, review_id).limit(1))
            ).first()
            row = result[0] if result is not None else None
            return to_record(row) if row is not None else None

    async def find_pending(
        self, document_id: DocumentId, *, latest: bool = False
    ) -> ReviewRecord | None:
        query = _identified_rows(
            ReviewRow.document_id,
            document_id,
            ReviewRow.review_result.is_(None),
        )
        if latest:
            query = query.order_by(ReviewRow.created_at.desc())
        async with self.postgres.sessions() as session:
            result = (await session.execute(query.limit(1))).first()
            row = result[0] if result is not None else None
            return to_record(row) if row is not None else None

    async def insert_pending(
        self, review_id: str, document_id: DocumentId, before_status: int
    ) -> ReviewRecord:
        # Source EntityManager.save checks the supplied ID before starting its
        # independent write transaction, including an otherwise new review.
        async with self.postgres.sessions() as session:
            result = (await session.execute(_identified_rows(ReviewRow.id, review_id))).first()
            loaded = result[0] if result is not None else None
            previous = to_record(loaded) if loaded is not None else None
        if previous is not None:
            target = replace(previous, document_id=document_id, before_status=before_status)
            changes = {
                field: value
                for field, value in asdict(target).items()
                if field in ("document_id", "before_status") and value != getattr(previous, field)
            }
            if changes:
                await self._write_update(review_id, changes)
            return target
        async with self.postgres.sessions() as session:
            try:
                created_at = (
                    await session.execute(
                        insert(ReviewRow)
                        .values(
                            id=_identifier(review_id),
                            document_id=_identifier(document_id),
                            before_status=before_status,
                        )
                        .returning(ReviewRow.created_at)
                    )
                ).scalar_one()
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise
        return ReviewRecord(
            id=review_id,
            document_id=document_id,
            before_status=before_status,
            created_at=node_date(created_at),
        )

    async def save_review(
        self,
        current: ReviewRecord,
        target: ReviewRecord,
        *,
        provided_fields: frozenset[str] | None = None,
    ) -> ReviewRecord:
        async with self.postgres.sessions() as session:
            result = (await session.execute(_identified_rows(ReviewRow.id, current.id))).first()
            loaded = result[0] if result is not None else None
            previous = to_record(loaded) if loaded is not None else None
        values = asdict(target)
        if provided_fields is not None:
            # TypeORM ignores source undefined properties against its fresh
            # save reload, including when that reload finds no row to update.
            values = {field: value for field, value in values.items() if field in provided_fields}
        if previous is None:
            async with self.postgres.sessions() as session:
                try:
                    await session.execute(insert(ReviewRow).values(**_values(values)))
                    await session.commit()
                except BaseException:
                    await session.invalidate()
                    raise
            return target
        changes = {
            field: value
            for field, value in values.items()
            if field != "id" and value != getattr(previous, field)
        }
        if changes:
            await self._write_update(current.id, changes)
        return target

    async def _write_update(self, review_id: str, changes: dict[str, object]) -> None:
        async with self.postgres.sessions() as session:
            try:
                bound_id = _identifier(review_id)
                values = _values(changes)
                bindings: list[ColumnElement[int]] = [bound_id]
                for field in ("document_id", "reviewer_id"):
                    value = changes.get(field)
                    if isinstance(value, str):
                        bound = _identifier(value)
                        values[field] = bound
                        bindings.append(bound)
                mutation = (
                    update(ReviewRow)
                    .where(ReviewRow.id == bound_id)
                    .values(**values)
                    .cte("review_update")
                )
                # Node/pg parses BIGINT parameters even when UPDATE matches no
                # rows. Project them in the same statement so a generic plan
                # cannot skip the text casts in WHERE or SET.
                await session.execute(select(*bindings).add_cte(mutation))
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def page_tasks(self, query: ReviewTaskQuery) -> ReviewPage:
        conditions: list[ColumnElement[bool]] = []
        if not query.status or query.status == "pending":
            conditions.append(ReviewRow.review_result.is_(None))
        elif query.status in ("approved", "rejected"):
            conditions.append(ReviewRow.review_result == (1 if query.status == "approved" else 2))
        offset = (query.page - 1) * query.page_size
        async with self.postgres.sessions() as session:
            rows = (
                await session.scalars(
                    select(ReviewRow)
                    .where(*conditions)
                    .order_by(ReviewRow.created_at.desc())
                    .offset(offset)
                    .limit(query.page_size)
                )
            ).all()
            items = tuple(to_record(row) for row in rows)
            if len(items) == query.page_size or offset > 0 and not items:
                total = await session.scalar(
                    select(func.count()).select_from(ReviewRow).where(*conditions)
                )
                assert total is not None
            else:
                total = len(items) + offset
        return ReviewPage(items=items, total=total, page=query.page, page_size=query.page_size)

    async def count_pending(self) -> int:
        async with self.postgres.sessions() as session:
            count = await session.scalar(
                select(func.count()).select_from(ReviewRow).where(ReviewRow.review_result.is_(None))
            )
            assert count is not None
            return count

    async def history(self, document_id: DocumentId) -> tuple[ReviewRecord, ...]:
        async with self.postgres.sessions() as session:
            rows = await session.execute(
                _identified_rows(ReviewRow.document_id, document_id).order_by(
                    ReviewRow.created_at.desc()
                )
            )
            return tuple(to_record(row[0]) for row in rows if row[0] is not None)


def _identifier(value: str) -> Cast[int]:
    return bigint_parameter(node_utf8_string(value))


def _identified_rows(
    column: InstrumentedAttribute[int], value: str, *conditions: ColumnElement[bool]
) -> Select[ReviewRow, int]:
    # Project the one-row parameter even if the join has no matching entity.
    # This keeps Node/pg's unconditional BIGINT input validation under reused
    # generic plans without another query or connection-wide codec changes.
    anchor = select(_identifier(value).label("bound_id")).subquery("review_id")
    predicate = column == anchor.c.bound_id
    for condition in conditions:
        predicate &= condition
    return select(ReviewRow, anchor.c.bound_id).select_from(anchor.outerjoin(ReviewRow, predicate))


def _values(values: dict[str, object]) -> dict[str, object]:
    result = dict(values)
    for field, value in values.items():
        if isinstance(value, str):
            result[field] = (
                _identifier(value)
                if field in ("id", "document_id", "reviewer_id")
                else node_utf8_string(value)
            )
        elif isinstance(value, datetime):
            result[field] = node_date(value).replace(tzinfo=None)
    return result
