from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime

from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy.ext.asyncio import AsyncSession

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.text import content_length
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.documents.errors import (
    DocumentAlreadyExists,
    DocumentContentNotFound,
    DocumentNotFound,
    DocumentOperationPending,
)
from knowledge_hub.modules.documents.models import (
    Document,
    DocumentDetail,
    DocumentMutation,
    build_content_summary,
)
from knowledge_hub.modules.documents.operations import (
    DocumentLock,
    OperationJournal,
    lock_operation,
)
from knowledge_hub.modules.documents.recovery import RecoveryService
from knowledge_hub.modules.documents.repositories import (
    ContentMutations,
    ContentRepository,
    MetadataRepository,
)
from knowledge_hub.modules.documents.storage_models import (
    ContentSnapshot,
    CreationPlan,
    DocumentContentRecord,
    MutationPlan,
    node_utf8_string,
    plan_creation,
    plan_mutation,
    to_row,
)


def plan_update(
    current: DocumentDetail, mutation: DocumentMutation, content: ContentSnapshot | None
) -> MutationPlan:
    if content is not None and content.deleted:
        content = None
    changes: dict[str, object] = {}
    fields, target = mutation.provided_fields, mutation.target
    if "content" in fields:
        if content is None:
            raise DocumentContentNotFound(current.document.content_id or "")
        summary = target.document.summary if "summary" in fields else None
        changes.update(
            content=node_utf8_string(target.content),
            contentLength=content_length(target.content),
            contentSummary=node_utf8_string(
                summary if summary is not None else build_content_summary(target.content)
            ),
            version=content.version + 1,
        )
    elif "summary" in fields and content is not None:
        summary = target.document.summary
        changes["contentSummary"] = node_utf8_string(summary) if summary is not None else None
    if changes:
        now = datetime.now(UTC)
        changes["updatedAt"] = now.replace(microsecond=now.microsecond // 1000 * 1000)
    return plan_mutation("update", current, target, content, changes)


def plan_delete(current: DocumentDetail, content: ContentSnapshot | None) -> MutationPlan:
    now = datetime.now(UTC)
    target = replace(current, document=replace(current.document, deleted=True, updated_at=now))
    changes: dict[str, object] = {}
    if content is not None:
        changes = {
            "deleted": True,
            "updatedAt": now.replace(microsecond=now.microsecond // 1000 * 1000),
        }
    return plan_mutation("delete", current, target, content, changes)


type BuildMutation = Callable[[DocumentDetail, ContentSnapshot | None], MutationPlan]
type Commit = Callable[[AsyncSession], Awaitable[None]]


class MutationWriter:
    def __init__(
        self, postgres: PostgresDatabase, collection: AsyncCollection[DocumentContentRecord]
    ) -> None:
        self.postgres = postgres
        self.contents = ContentRepository(collection)
        self.mutations = ContentMutations(collection)
        self.metadata = MetadataRepository()
        self.journal = OperationJournal(postgres.sessions)
        self.lock = DocumentLock(postgres.lock_engine)
        self.recovery = RecoveryService(postgres, collection)

    async def run(
        self,
        document_id: DocumentId,
        build: BuildMutation,
        *,
        commit: Commit,
        metadata_check: Callable[[Document], None] | None = None,
        provided_fields: frozenset[str] | None = None,
        before_delete: Callable[[Document], Awaitable[None]] | None = None,
    ) -> DocumentDetail:
        plan, prepared = None, False
        try:
            async with self.lock.acquire(document_id):
                if await self.journal.has_pending(document_id):
                    raise DocumentOperationPending(document_id)
                async with self.postgres.sessions() as session:
                    document = await self.metadata.get(
                        session,
                        document_id,
                        raw_status=metadata_check is not None or before_delete is not None,
                    )
                if document is None:
                    raise DocumentNotFound(document_id)
                if metadata_check is not None:
                    metadata_check(document)
                if before_delete is not None:
                    await before_delete(document)
                needs_content = provided_fields is None or bool(
                    provided_fields & {"content", "summary"}
                )
                body = (
                    await self.contents.get(document.content_id, include_deleted=True)
                    if document.content_id and needs_content
                    else None
                )
                current = DocumentDetail(
                    document=document, content=body.content if body and not body.deleted else ""
                )
                plan = build(current, body)
                await self.journal.prepare(plan.operation)
                prepared = True
                await self._execute(plan, commit)
                return plan.detail
        except Exception:
            if prepared and plan is not None:
                await self.recovery.recover_one(plan.operation.operation_id)
            raise

    async def _execute(self, plan: MutationPlan, commit: Commit) -> None:
        async with self.postgres.sessions() as session:
            try:
                row = await lock_operation(session, plan.operation.operation_id)
                if row is None or row.state != "prepared":
                    raise DocumentOperationPending(plan.operation.document_id)
                await self.mutations.apply(plan)
                await session.merge(to_row(plan.detail.document))
                await self.journal.mark_completed(session, plan.operation.operation_id)
                await commit(session)
            except BaseException:
                await session.invalidate()
                raise


async def commit_business(session: AsyncSession) -> None:
    await session.commit()


class WriteCoordinator:
    def __init__(
        self, postgres: PostgresDatabase, collection: AsyncCollection[DocumentContentRecord]
    ) -> None:
        self.postgres = postgres
        self.contents = ContentRepository(collection)
        self.metadata = MetadataRepository()
        self.journal = OperationJournal(postgres.sessions)
        self.lock = DocumentLock(postgres.lock_engine)
        self.recovery = RecoveryService(postgres, collection)
        self.mutations = MutationWriter(postgres, collection)

    async def mutate(
        self,
        document_id: DocumentId,
        transform: Callable[[DocumentDetail], DocumentMutation],
        *,
        metadata_check: Callable[[Document], None] | None = None,
        provided_fields: frozenset[str] | None = None,
    ) -> DocumentDetail:
        return await self.mutations.run(
            document_id,
            lambda current, body: plan_update(current, transform(current), body),
            commit=commit_business,
            metadata_check=metadata_check,
            provided_fields=provided_fields,
        )

    async def soft_delete(
        self,
        document_id: DocumentId,
        *,
        before_delete: Callable[[Document], Awaitable[None]] | None = None,
    ) -> None:
        await self.mutations.run(
            document_id, plan_delete, commit=commit_business, before_delete=before_delete
        )

    async def create(self, draft: DocumentDetail) -> DocumentDetail:
        plan = plan_creation(draft)
        prepared = False
        try:
            async with self.lock.acquire(draft.document.id):
                if await self.journal.has_pending(draft.document.id):
                    raise DocumentOperationPending(draft.document.id)
                async with self.postgres.sessions() as session:
                    exists = await self.metadata.exists(session, draft.document.id)
                if exists or await self.contents.has_document(draft.document.id):
                    raise DocumentAlreadyExists(draft.document.id)
                await self.journal.prepare(plan.operation)
                prepared = True
                await self._execute(plan)
                return plan.detail
        except Exception:
            if prepared:
                await self.recovery.recover_one(plan.operation.operation_id)
            raise

    async def _execute(self, plan: CreationPlan) -> None:
        async with self.postgres.sessions() as session:
            try:
                row = await lock_operation(session, plan.operation.operation_id)
                if row is None or row.state != "prepared":
                    raise DocumentOperationPending(plan.operation.document_id)
                await self.contents.insert_creation(plan.content)
                session.add(to_row(plan.detail.document))
                await self.journal.mark_completed(session, plan.operation.operation_id)
                await commit_business(session)
            except BaseException:
                # Never return a connection with unknown COMMIT/transaction state to the pool.
                await session.invalidate()
                raise
