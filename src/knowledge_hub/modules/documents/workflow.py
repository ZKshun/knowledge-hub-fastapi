"""The fixed v6 state checks and safe calls; no persistence or recovery decisions."""

import logging
from collections.abc import Mapping

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.errors import DocumentWorkflowRejected
from knowledge_hub.modules.documents.models import (
    Document,
    DocumentFieldValue,
    DocumentPipelinePublisher,
)

logger = logging.getLogger(__name__)


def status_is(value: object, expected: int) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value == expected


def check_creation(status: object, require_approval: bool) -> None:
    if not (status_is(status, 0) or status_is(status, 1)):
        raise DocumentWorkflowRejected("创建文档仅允许草稿或已发布状态")
    if status_is(status, 1) and require_approval:
        raise DocumentWorkflowRejected("开启审核时请先创建草稿，再提交发布/审核")


def check_update(document: Document, changes: Mapping[str, DocumentFieldValue]) -> None:
    if document.status == 3:
        if "content" in changes or "title" in changes:
            raise DocumentWorkflowRejected("审核中的文档不可编辑")
    elif document.status not in (0, 1, 2):
        raise DocumentWorkflowRejected("当前文档状态不允许编辑")
    if "status" in changes and not status_is(changes["status"], document.status):
        if not (status_is(changes["status"], 0) and document.status == 1):
            raise DocumentWorkflowRejected(
                "请使用 publish / archive / save-draft / 审核接口变更文档状态"
            )


async def safe_publish(
    publisher: DocumentPipelinePublisher, document: Document, content: object
) -> None:
    try:
        await publisher.after_publish(document, content)
    except Exception as error:
        logger.warning("索引投递失败（不影响文档状态）：documentId=%s, %s", document.id, error)


async def safe_unpublish(publisher: DocumentPipelinePublisher, document_id: DocumentId) -> None:
    try:
        await publisher.after_unpublish(document_id)
    except Exception as error:
        logger.warning("索引清理投递失败：documentId=%s, %s", document_id, error)


async def sync_after_update(
    publisher: DocumentPipelinePublisher,
    document: Document,
    old_status: int,
    content: object,
    *,
    content_changed: bool,
    require_approval: bool,
) -> None:
    if old_status == 1 and document.status != 1:
        await safe_unpublish(publisher, document.id)
        return
    if document.status == 1 and content_changed and not require_approval:
        await safe_publish(publisher, document, content)
