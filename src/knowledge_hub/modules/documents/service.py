import logging
from dataclasses import replace

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.modules.documents.errors import (
    DocumentNotFound,
    DocumentPublishNotAllowed,
    InvalidDocumentChange,
)
from knowledge_hub.modules.documents.models import (
    CreateDocumentCommand,
    DeleteDocumentResult,
    Document,
    DocumentDetail,
    DocumentFieldValue,
    DocumentMutation,
    DocumentPage,
    DocumentPipelinePublisher,
    DocumentQuery,
    DocumentStatus,
    DocumentStore,
    PublishedDocumentDetail,
    UpdateDocumentCommand,
    count_words,
)


async def create_document(
    command: CreateDocumentCommand, *, store: DocumentStore, ids: IdGenerator, clock: Clock
) -> DocumentDetail:
    now = clock.now()
    status = command.status if command.status is not None else DocumentStatus.DRAFT
    document = Document(
        id=ids.next_id(),
        title=command.title,
        summary=command.summary,
        category_id=command.category_id,
        team_id=command.team_id,
        author_id=command.author_id,
        cover_image=command.cover_image,
        tags=command.tags,
        status=status,
        remark=command.remark,
        is_public=command.is_public if command.is_public is not None else False,
        word_count=count_words(command.content),
        publish_time=now.replace(microsecond=now.microsecond // 1000 * 1000)
        if status == DocumentStatus.PUBLISHED
        else None,
        create_by=command.create_by,
        update_by=command.create_by,
        created_at=now,
        updated_at=now,
    )
    return await store.create(DocumentDetail(document=document, content=command.content))


async def update_document(
    document_id: DocumentId,
    command: UpdateDocumentCommand,
    *,
    store: DocumentStore,
    clock: Clock,
) -> DocumentDetail:
    def transform(current: DocumentDetail) -> DocumentMutation:
        changes = command.changes
        for field in ("title", "content", "status", "is_public"):
            if field in changes and changes[field] is None:
                # Legacy optional DTO accepts null; its service/storage then fails (HTTP 500).
                raise InvalidDocumentChange(f"Document {field} cannot be null")
        content = changes.get("content", current.content)
        if not isinstance(content, str):
            raise InvalidDocumentChange("Document content must be a string")
        document = _metadata(current.document, command)
        if "content" in changes:
            document = replace(document, word_count=count_words(content))
        if (
            document.status == DocumentStatus.PUBLISHED
            and current.document.status != document.status
        ):
            now = clock.now()
            document = replace(
                document, publish_time=now.replace(microsecond=now.microsecond // 1000 * 1000)
            )
        if document != current.document:
            document = replace(document, updated_at=clock.now())
        return DocumentMutation(
            target=DocumentDetail(document=document, content=content),
            provided_fields=frozenset(command.changes),
        )

    return await store.mutate(document_id, transform)


def _text(value: DocumentFieldValue) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise InvalidDocumentChange("Document text fields must contain strings or null")


def _metadata(document: Document, command: UpdateDocumentCommand) -> Document:
    changes = command.changes
    title = changes.get("title", document.title)
    status = changes.get("status", document.status)
    is_public = changes.get("is_public", document.is_public)
    if not isinstance(title, str) or not isinstance(status, int) or not isinstance(is_public, bool):
        raise InvalidDocumentChange("Invalid required document metadata")
    return replace(
        document,
        title=title,
        status=DocumentStatus(status),
        is_public=is_public,
        summary=_text(changes.get("summary", document.summary)),
        category_id=_text(changes.get("category_id", document.category_id)),
        team_id=_text(changes.get("team_id", document.team_id)),
        author_id=_text(changes.get("author_id", document.author_id)),
        cover_image=_text(changes.get("cover_image", document.cover_image)),
        tags=_text(changes.get("tags", document.tags)),
        remark=_text(changes.get("remark", document.remark)),
        update_by=_text(changes.get("update_by", document.update_by)),
    )


async def delete_document(
    document_id: DocumentId, *, store: DocumentStore, publisher: DocumentPipelinePublisher
) -> DeleteDocumentResult:
    await store.soft_delete(document_id)
    try:
        await publisher.after_unpublish(document_id)
    except Exception as error:
        logging.getLogger(__name__).warning("Deletion delivery failed: %s", type(error).__name__)
    return DeleteDocumentResult(document_id=document_id, deleted=True)


async def get_document(document_id: DocumentId, *, store: DocumentStore) -> DocumentDetail:
    detail = await store.get(document_id)
    if detail is None:
        raise DocumentNotFound(document_id)
    return detail


async def list_documents(query: DocumentQuery, *, store: DocumentStore) -> DocumentPage:
    return await store.page(query)


async def publish_document(
    document_id: DocumentId,
    *,
    store: DocumentStore,
    publisher: DocumentPipelinePublisher,
    clock: Clock,
) -> PublishedDocumentDetail:
    def transform(current: Document) -> Document:
        if current.status not in (DocumentStatus.DRAFT, DocumentStatus.PUBLISHED):
            raise DocumentPublishNotAllowed()
        now = clock.now()
        return replace(
            current,
            status=DocumentStatus.PUBLISHED,
            publish_time=now.replace(microsecond=now.microsecond // 1000 * 1000),
        )

    detail = await store.publish(document_id, transform)
    try:
        await publisher.after_publish(detail.document, detail.content)
    except Exception as error:
        logging.getLogger(__name__).warning("Publication delivery failed: %s", type(error).__name__)
    return detail
