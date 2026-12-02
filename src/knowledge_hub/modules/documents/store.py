from collections.abc import Awaitable, Callable
from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import cast

from bson import ObjectId
from bson.codec_options import DatetimeConversion
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy import func, select, update

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.integrations.postgres.identifiers import bigint_parameter
from knowledge_hub.modules.documents.errors import (
    DocumentNotFound,
    DocumentOperationPending,
    DocumentPublishNotAllowed,
)
from knowledge_hub.modules.documents.models import (
    Document,
    DocumentDetail,
    DocumentMutation,
    DocumentPage,
    DocumentQuery,
    DocumentStatus,
    JsonValue,
    PublishedDocumentDetail,
)
from knowledge_hub.modules.documents.operations import DocumentLock, OperationJournal
from knowledge_hub.modules.documents.recovery import RecoveryService
from knowledge_hub.modules.documents.repositories import ContentRepository, MetadataRepository
from knowledge_hub.modules.documents.storage_models import (
    DocumentContentRecord,
    DocumentRow,
    RecoveryReport,
    as_utc,
    to_document,
    to_row,
)
from knowledge_hub.modules.documents.writes import WriteCoordinator


class PostgresMongoDocumentStore:
    """Document storage with journaled cross-database writes and explicit recovery."""

    def __init__(
        self, postgres: PostgresDatabase, collection: AsyncCollection[DocumentContentRecord]
    ) -> None:
        self.postgres = postgres
        self.metadata = MetadataRepository()
        self.contents = ContentRepository(collection)
        self.lock = DocumentLock(postgres.lock_engine)
        self.journal = OperationJournal(postgres.sessions)
        self.writer = WriteCoordinator(postgres, collection)
        self.recovery = RecoveryService(postgres, collection)

    async def create(self, draft: DocumentDetail) -> DocumentDetail:
        return await self.writer.create(draft)

    async def mutate(
        self,
        document_id: DocumentId,
        transform: Callable[[DocumentDetail], DocumentMutation],
        *,
        metadata_check: Callable[[Document], None] | None = None,
        provided_fields: frozenset[str] | None = None,
    ) -> DocumentDetail:
        return await self.writer.mutate(
            document_id, transform, metadata_check=metadata_check, provided_fields=provided_fields
        )

    async def soft_delete(
        self,
        document_id: DocumentId,
        *,
        before_delete: Callable[[Document], Awaitable[None]] | None = None,
    ) -> None:
        await self.writer.soft_delete(document_id, before_delete=before_delete)

    async def recover_pending(self, *, limit: int = 100) -> RecoveryReport:
        return await self.recovery.recover_pending(limit=limit)

    async def get(self, document_id: DocumentId) -> DocumentDetail | None:
        async with self.lock.acquire(document_id):
            if await self.journal.has_pending(document_id):
                raise DocumentOperationPending(document_id)
            async with self.postgres.sessions() as session:
                document = await self.metadata.get(session, document_id)
            if document is None:
                return None
            content = await self.contents.get(document.content_id) if document.content_id else None
            return DocumentDetail(document=document, content=content.content if content else "")

    async def page(self, query: DocumentQuery) -> DocumentPage:
        async with self.postgres.sessions() as session:
            return await self.metadata.page(session, query)

    async def get_metadata(self, document_id: DocumentId) -> Document | None:
        async with self.postgres.sessions() as session:
            row = await session.scalar(
                select(DocumentRow)
                .where(
                    DocumentRow.id == bigint_parameter(document_id),
                    DocumentRow.deleted.is_(False),
                )
                .limit(1)
            )
        if row is None:
            return None
        current = to_document(row, raw_status=True)
        return replace(
            current,
            created_at=_node_timestamp(current.created_at),
            updated_at=_node_timestamp(current.updated_at),
            publish_time=_node_timestamp(current.publish_time)
            if current.publish_time is not None
            else None,
        )

    async def save_metadata(self, current: Document, target: Document) -> Document:
        return await self._save_publication(current, target)

    async def load_publication_content(self, content_id: str) -> JsonValue:
        collection = self.contents.collection.with_options(
            codec_options=self.contents.collection.codec_options.with_options(
                datetime_conversion=DatetimeConversion.DATETIME_AUTO
            )
        )
        content = await collection.find_one({"_id": ObjectId(content_id), "deleted": False})
        body = content.get("content") if content is not None else None
        return cast(JsonValue, body) if body is not None else ""

    async def publish(
        self, document_id: DocumentId, transform: Callable[[Document], Document]
    ) -> PublishedDocumentDetail:
        # Publishing follows the original SQL commit -> Mongo read order and
        # deliberately does not enter the v1 mutation/recovery protocol.
        async with self.postgres.sessions() as session:
            row = await session.scalar(
                select(DocumentRow).where(
                    DocumentRow.id == bigint_parameter(document_id),
                    DocumentRow.deleted.is_(False),
                )
            )
            if row is None:
                raise DocumentNotFound(document_id)
            if row.status not in (DocumentStatus.DRAFT, DocumentStatus.PUBLISHED):
                raise DocumentPublishNotAllowed()
            current = to_document(row)
            current = replace(
                current,
                created_at=_node_timestamp(current.created_at),
                updated_at=_node_timestamp(current.updated_at),
                publish_time=_node_timestamp(current.publish_time)
                if current.publish_time is not None
                else None,
            )
        target = transform(current)
        saved = await self._save_publication(current, target)
        collection = self.contents.collection.with_options(
            codec_options=self.contents.collection.codec_options.with_options(
                datetime_conversion=DatetimeConversion.DATETIME_AUTO
            )
        )
        content = await collection.find_one(
            {
                "_id": ObjectId(saved.content_id),
                "deleted": False,
            }
        )
        body = content.get("content") if content is not None else None
        return PublishedDocumentDetail(
            document=saved, content=cast(JsonValue, body) if body is not None else ""
        )

    async def _save_publication(self, current: Document, target: Document) -> Document:
        # TypeORM save reloads before opening its write transaction, then diffs
        # the full supplied entity. This can restore a concurrent PATCH/DELETE.
        async with self.postgres.sessions() as session:
            loaded = await session.scalar(
                select(DocumentRow).where(DocumentRow.id == bigint_parameter(current.id))
            )
        changes = _publication_changes(target, loaded) if loaded is not None else {}
        if loaded is not None and not changes:
            return target
        async with self.postgres.sessions() as session:
            try:
                if loaded is None:
                    session.add(to_row(target))
                    await session.commit()
                    return target
                if "updated_at" not in changes:
                    changes["updated_at"] = func.current_timestamp()
                stamp = (
                    await session.execute(
                        update(DocumentRow)
                        .where(DocumentRow.id == bigint_parameter(current.id))
                        .values(**changes)
                        .returning(DocumentRow.updated_at)
                    )
                ).scalar_one()
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise
        return replace(target, updated_at=as_utc(stamp))


_PUBLICATION_IDS = frozenset({"category_id", "team_id", "author_id", "create_by", "update_by"})


def _node_timestamp(value: datetime) -> datetime:
    return as_utc(value).replace(microsecond=value.microsecond // 1000 * 1000)


def _publication_changes(target: Document, loaded: DocumentRow) -> dict[str, object]:
    changes: dict[str, object] = {}
    for field, value in asdict(target).items():
        if field == "id":
            continue
        previous = getattr(loaded, field)
        if field in _PUBLICATION_IDS and previous is not None:
            previous = str(previous)
        if isinstance(previous, datetime):
            previous = _node_timestamp(previous)
        if value == previous:
            continue
        if isinstance(value, datetime):
            value = value.astimezone(UTC).replace(tzinfo=None)
        elif field in _PUBLICATION_IDS and value is not None:
            value = bigint_parameter(value)
        changes[field] = value
    return changes
