import logging
from dataclasses import replace

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.security import js_truthy
from knowledge_hub.modules.documents.errors import (
    DocumentNotFound,
    DocumentPublishNotAllowed,
    DocumentWorkflowRejected,
    InvalidDocumentChange,
)
from knowledge_hub.modules.documents.models import (
    CreateDocumentCommand,
    DeleteDocumentResult,
    Document,
    DocumentDetail,
    DocumentFieldValue,
    DocumentMetadataStore,
    DocumentMutation,
    DocumentPage,
    DocumentPipelinePublisher,
    DocumentQuery,
    DocumentStatus,
    DocumentStore,
    JsonValue,
    PublishedDocumentDetail,
    ReviewSubmitter,
    UpdateDocumentCommand,
    count_words,
)
from knowledge_hub.modules.documents.workflow import (
    check_creation,
    check_update,
    safe_publish,
    safe_unpublish,
    sync_after_update,
)
from knowledge_hub.modules.identity.models import AuthUser

logger = logging.getLogger(__name__)


async def create_document(
    command: CreateDocumentCommand,
    *,
    store: DocumentStore,
    ids: IdGenerator,
    clock: Clock,
    publisher: DocumentPipelinePublisher,
    require_approval: bool,
    actor: AuthUser | None = None,
) -> DocumentDetail:
    status = command.status if command.status is not None else DocumentStatus.DRAFT
    check_creation(status, require_approval)
    actor_id = _actor_id(actor)
    now = clock.now()
    document = Document(
        id=ids.next_id(),
        title=command.title,
        summary=command.summary,
        category_id=command.category_id,
        team_id=command.team_id,
        author_id=command.author_id if command.author_id is not None else actor_id,
        cover_image=command.cover_image,
        tags=command.tags,
        status=int(status),
        remark=command.remark,
        is_public=command.is_public if command.is_public is not None else False,
        word_count=count_words(command.content),
        publish_time=now.replace(microsecond=now.microsecond // 1000 * 1000)
        if status == DocumentStatus.PUBLISHED
        else None,
        create_by=command.create_by if command.create_by is not None else actor_id,
        update_by=command.create_by if command.create_by is not None else actor_id,
        created_at=now,
        updated_at=now,
    )
    detail = await store.create(DocumentDetail(document=document, content=command.content))
    if status == DocumentStatus.PUBLISHED:
        await safe_publish(publisher, detail.document, command.content)
    return detail


async def update_document(
    document_id: DocumentId,
    command: UpdateDocumentCommand,
    *,
    store: DocumentStore,
    clock: Clock,
    publisher: DocumentPipelinePublisher,
    require_approval: bool,
    actor: AuthUser | None = None,
) -> PublishedDocumentDetail:
    actor_id = _actor_id(actor)
    use_actor = "update_by" not in command.changes and js_truthy(actor_id)
    provided_fields = frozenset(command.changes) | ({"update_by"} if use_actor else set())
    old_status = 0

    def metadata_check(current: Document) -> None:
        nonlocal old_status
        check_update(current, command.changes)
        old_status = current.status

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
        if use_actor:
            document = replace(document, update_by=actor_id)
        if "content" in changes:
            document = replace(document, word_count=count_words(content))
        if document != current.document:
            document = replace(document, updated_at=clock.now())
        return DocumentMutation(
            target=DocumentDetail(document=document, content=content),
            provided_fields=provided_fields,
        )

    detail = await store.mutate(
        document_id,
        transform,
        metadata_check=metadata_check,
        provided_fields=provided_fields,
    )
    content: JsonValue = command.changes.get("content")
    if content is None:
        assert detail.document.content_id is not None
        content = await store.load_publication_content(detail.document.content_id)
    await sync_after_update(
        publisher,
        detail.document,
        old_status,
        content,
        content_changed="content" in command.changes,
        require_approval=require_approval,
    )
    return PublishedDocumentDetail(document=detail.document, content=content)


def _actor_id(actor: AuthUser | None) -> str | None:
    value = actor.user_id if actor is not None else None
    return None if value is UNDEFINED else value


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
    async def before_delete(document: Document) -> None:
        if document.status == DocumentStatus.PUBLISHED:
            await safe_unpublish(publisher, document_id)

    await store.soft_delete(document_id, before_delete=before_delete)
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
    store: DocumentMetadataStore,
    publisher: DocumentPipelinePublisher,
    clock: Clock,
    review: ReviewSubmitter,
    require_approval: bool,
) -> PublishedDocumentDetail:
    logger.info("发布文档：documentId=%s", document_id)
    current = await _metadata_or_throw(store, document_id)
    if current.status not in (0, 1, 2, 3):
        raise DocumentPublishNotAllowed()
    if current.status == 3:
        raise DocumentWorkflowRejected("文档审核中，请等待审核结果")
    if require_approval and current.status in (0, 1):
        saved = await review.submit_for_review(document_id)
        assert saved.content_id is not None
        content = await store.load_publication_content(saved.content_id)
        return PublishedDocumentDetail(document=saved, content=content)
    current = await _metadata_or_throw(store, document_id)
    if current.status not in (0, 1, 2, 3):
        raise DocumentPublishNotAllowed()
    now = clock.now()
    target = replace(
        current,
        status=DocumentStatus.PUBLISHED,
        publish_time=now.replace(microsecond=now.microsecond // 1000 * 1000),
    )
    saved = await store.save_metadata(current, target)
    assert saved.content_id is not None
    content = await store.load_publication_content(saved.content_id)
    await safe_publish(publisher, saved, content)
    logger.info("文档发布成功：documentId=%s", document_id)
    return PublishedDocumentDetail(document=saved, content=content)


async def _metadata_or_throw(store: DocumentMetadataStore, identity: DocumentId) -> Document:
    document = await store.get_metadata(identity)
    if document is None:
        raise DocumentNotFound(identity)
    return document


async def archive_document(
    document_id: DocumentId, *, store: DocumentMetadataStore, publisher: DocumentPipelinePublisher
) -> Document:
    current = await _metadata_or_throw(store, document_id)
    if current.status != DocumentStatus.PUBLISHED:
        raise DocumentWorkflowRejected("只有已发布文档可以归档")
    saved = await store.save_metadata(current, replace(current, status=DocumentStatus.ARCHIVED))
    await safe_unpublish(publisher, document_id)
    logger.info("文档已归档：documentId=%s", document_id)
    return saved


async def save_document_as_draft(
    document_id: DocumentId, *, store: DocumentMetadataStore, publisher: DocumentPipelinePublisher
) -> Document:
    current = await _metadata_or_throw(store, document_id)
    if current.status != DocumentStatus.PUBLISHED:
        raise DocumentWorkflowRejected("只有已发布文档可以保存为草稿")
    saved = await store.save_metadata(current, replace(current, status=DocumentStatus.DRAFT))
    await safe_unpublish(publisher, document_id)
    logger.info("文档已保存为草稿：documentId=%s", document_id)
    return saved
