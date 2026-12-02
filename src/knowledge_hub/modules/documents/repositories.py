from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.postgres.identifiers import bigint_parameter
from knowledge_hub.modules.documents.errors import InvalidDocumentContent, OperationRecoveryError
from knowledge_hub.modules.documents.models import Document, DocumentPage, DocumentQuery
from knowledge_hub.modules.documents.storage_models import (
    ContentSnapshot,
    DocumentContentRecord,
    DocumentRow,
    MutationPlan,
    OperationRecord,
    as_utc,
    creation_tombstone,
    to_document,
)


class MetadataRepository:
    async def exists(self, session: AsyncSession, document_id: DocumentId) -> bool:
        return bool(
            await session.scalar(
                select(exists().where(DocumentRow.id == bigint_parameter(document_id)))
            )
        )

    async def get(
        self, session: AsyncSession, document_id: DocumentId, *, raw_status: bool = False
    ) -> Document | None:
        row = await session.scalar(
            select(DocumentRow).where(
                DocumentRow.id == bigint_parameter(document_id),
                DocumentRow.deleted.is_(False),
            )
        )
        return to_document(row, raw_status=raw_status) if row is not None else None

    async def page(self, session: AsyncSession, query: DocumentQuery) -> DocumentPage:
        filters = self._filters(query)
        total = await session.scalar(select(func.count()).select_from(DocumentRow).where(*filters))
        rows = await session.scalars(
            select(DocumentRow)
            .where(*filters)
            .order_by(DocumentRow.created_at.desc())
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return DocumentPage(
            items=tuple(to_document(row) for row in rows),
            total=total or 0,
            page=query.page,
            page_size=query.page_size,
        )

    @staticmethod
    def _filters(query: DocumentQuery) -> list[ColumnElement[bool]]:
        filters: list[ColumnElement[bool]] = [DocumentRow.deleted.is_(False)]
        if query.title:
            filters.append(DocumentRow.title.ilike(f"%{query.title}%"))
        for value, column in (
            (query.category_id, DocumentRow.category_id),
            (query.team_id, DocumentRow.team_id),
            (query.author_id, DocumentRow.author_id),
        ):
            if value:
                filters.append(column == bigint_parameter(value))
        if query.status is not None:
            filters.append(DocumentRow.status == query.status)
        return filters


class ContentRepository:
    def __init__(self, collection: AsyncCollection[DocumentContentRecord]) -> None:
        self.collection = collection

    async def insert_creation(self, record: DocumentContentRecord) -> None:
        # Mongoose required string rejects empty content on create, but updateOne
        # does not enable validators: do not apply this rule to later PATCH writes.
        if record["content"] == "":
            raise InvalidDocumentContent("Document content must not be empty on create")
        await self.collection.insert_one(record)

    async def has_document(self, document_id: DocumentId) -> bool:
        return (
            await self.collection.find_one({"documentId": str(document_id)}, {"_id": 1}) is not None
        )

    async def compensate_creation(self, operation: OperationRecord) -> None:
        tombstone = creation_tombstone(operation)
        # Keeping the unique _id reservation makes an already-sent, late insert fail.
        # Match operation/version too: a foreign or newer body must never be erased.
        await self.collection.replace_one(
            {
                "_id": tombstone["_id"],
                "documentId": str(operation.document_id),
                "operationId": operation.operation_id,
                "version": 1,
            },
            tombstone,
            upsert=True,
        )

    async def get(
        self, content_id: str, *, include_deleted: bool = False
    ) -> ContentSnapshot | None:
        selector: dict[str, object] = {"_id": ObjectId(content_id)}
        if not include_deleted:
            selector["deleted"] = False
        record = await self.collection.find_one(selector)
        if record is None:
            return None
        return ContentSnapshot(
            content_id=str(record["_id"]),
            document_id=DocumentId(record["documentId"]),
            content=record["content"],
            content_length=record["contentLength"],
            content_summary=record["contentSummary"],
            version=record["version"],
            deleted=record["deleted"],
            created_at=as_utc(record["createdAt"]),
            updated_at=as_utc(record["updatedAt"]),
            operation_id=record.get("operationId"),
        )


class ContentMutations:
    def __init__(self, collection: AsyncCollection[DocumentContentRecord]) -> None:
        self.collection = collection

    async def apply(self, plan: MutationPlan) -> None:
        operation = plan.operation
        before = operation.snapshot["before"]
        if not isinstance(before, dict):
            return
        changes = {**plan.changes, "operationId": operation.operation_id}
        result = await self.collection.update_one(
            {
                "_id": ObjectId(str(operation.snapshot["content_id"])),
                "documentId": str(operation.document_id),
                "version": operation.expected_version,
                "operationId": before["operationId"],
                "deleted": before["deleted"],
            },
            {"$set": changes},
        )
        if result.matched_count != 1:
            raise OperationRecoveryError("Document body changed outside the operation fence")
