import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from sqlalchemy import exists, select, text, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.postgres.identifiers import bigint_parameter
from knowledge_hub.modules.documents.storage_models import (
    OperationRecord,
    OperationRow,
    as_utc,
    to_operation_record,
)


class DocumentLock:
    def __init__(self, engine: AsyncEngine, *, timeout_ms: int = 5000) -> None:
        if type(timeout_ms) is not int or timeout_ms < 1:
            raise ValueError("timeout_ms must be a positive integer")
        self.engine, self.timeout_ms = engine, timeout_ms

    @asynccontextmanager
    async def acquire(self, document_id: DocumentId) -> AsyncIterator[None]:
        async with self.engine.connect() as connection:
            key = 0
            acquired = False
            try:
                canonical = await connection.scalar(select(bigint_parameter(document_id)))
                if canonical is None:
                    raise ValueError("Document ID cannot be null")
                key = canonical
                await connection.execute(
                    text("SELECT set_config('lock_timeout', :value, true)"),
                    {"value": f"{self.timeout_ms}ms"},
                )
                await connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
                acquired = True
                # Session lock survives this commit and all independent business transactions.
                await connection.commit()
                yield
            finally:
                cleanup = asyncio.create_task(self._release(connection, key, acquired))
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    await cleanup
                    raise

    @staticmethod
    async def _release(connection: AsyncConnection, key: int, acquired: bool) -> None:
        if not acquired:
            # A cancelled/failed acquisition may have reached the server: never reuse its session.
            await connection.invalidate()
            return
        try:
            await connection.rollback()
            released = await connection.scalar(
                text("SELECT pg_advisory_unlock(:key)"), {"key": key}
            )
            if released is not True:
                raise RuntimeError("Document session lock was lost")
            await connection.commit()
        except BaseException:
            await connection.invalidate()
            raise


async def lock_operation(
    session: AsyncSession, operation_id: str, *, timeout_ms: int = 5000
) -> OperationRow | None:
    if type(timeout_ms) is not int or timeout_ms < 1:
        raise ValueError("timeout_ms must be positive")
    await session.execute(
        text("SELECT set_config('lock_timeout', :timeout, true)"), {"timeout": f"{timeout_ms}ms"}
    )
    # The writer holds this row from before Mongo until SQL commit/rollback. Acquiring
    # it in a fresh transaction proves the previous business transaction has ended.
    return await session.scalar(
        select(OperationRow)
        .where(OperationRow.operation_id == operation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


_PENDING_STATES = ("prepared", "compensation_pending")


class OperationJournal:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def prepare(self, record: OperationRecord) -> None:
        if record.state != "prepared":
            raise ValueError("New operations must be prepared")
        async with self.sessions.begin() as session:
            session.add(
                OperationRow(
                    operation_id=record.operation_id,
                    document_id=int(record.document_id),
                    operation_type=record.operation_type,
                    state=record.state,
                    expected_version=record.expected_version,
                    snapshot=record.snapshot,
                    last_error=record.last_error,
                    created_at=as_utc(record.created_at),
                    updated_at=as_utc(record.updated_at),
                )
            )

    async def get(self, operation_id: str) -> OperationRecord | None:
        async with self.sessions() as session:
            row = await session.get(OperationRow, operation_id)
            return to_operation_record(row) if row else None

    async def has_pending(self, document_id: DocumentId) -> bool:
        async with self.sessions() as session:
            return bool(
                await session.scalar(
                    select(
                        exists().where(
                            OperationRow.document_id == bigint_parameter(document_id),
                            OperationRow.state.in_(_PENDING_STATES),
                        )
                    )
                )
            )

    async def list_pending(self, limit: int = 100) -> list[OperationRecord]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        async with self.sessions() as session:
            rows = await session.scalars(
                select(OperationRow)
                .where(OperationRow.state.in_(_PENDING_STATES))
                .order_by(OperationRow.created_at, OperationRow.operation_id)
                .limit(limit)
            )
            return [to_operation_record(row) for row in rows]

    async def mark_completed(self, session: AsyncSession, operation_id: str) -> None:
        # Caller owns this transaction, shared with the metadata write.
        result = await session.scalar(
            update(OperationRow)
            .where(
                OperationRow.operation_id == operation_id,
                OperationRow.state.in_(_PENDING_STATES),
            )
            .values(state="completed", updated_at=datetime.now(UTC))
            .returning(OperationRow.operation_id)
        )
        if result is None:
            raise ValueError("Operation is not pending")
