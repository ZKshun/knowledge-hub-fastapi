from __future__ import annotations

import logging
from dataclasses import fields, replace
from datetime import datetime
from typing import cast

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.text import JS_WHITESPACE
from knowledge_hub.modules.documents.errors import DocumentNotFound
from knowledge_hub.modules.documents.models import (
    Document,
    DocumentMetadataStore,
    DocumentPipelinePublisher,
    DocumentStatus,
)
from knowledge_hub.modules.reviews.errors import ReviewNotAllowed, ReviewNotFound
from knowledge_hub.modules.reviews.models import (
    ReviewPage,
    ReviewRecord,
    ReviewStore,
    ReviewTaskQuery,
)

logger = logging.getLogger(__name__)


class ReviewService:
    def __init__(
        self,
        *,
        store: ReviewStore,
        documents: DocumentMetadataStore,
        publisher: DocumentPipelinePublisher,
        ids: IdGenerator,
        clock: Clock,
    ) -> None:
        self.store = store
        self.documents = documents
        self.publisher = publisher
        self.ids = ids
        self.clock = clock

    def _now(self) -> datetime:
        now = self.clock.now()
        return now.replace(microsecond=now.microsecond // 1000 * 1000)

    async def _document(self, document_id: DocumentId) -> Document:
        document = await self.documents.get_metadata(document_id)
        if document is None:
            raise DocumentNotFound(document_id)
        return document

    async def _pending(self, review_id: str) -> ReviewRecord:
        review = await self.store.find_review(review_id)
        if review is None:
            raise ReviewNotFound(review_id)
        if review.review_result is not None:
            raise ReviewNotAllowed("该审核任务已处理")
        return review

    async def submit_for_review(self, document_id: DocumentId) -> Document:
        document = await self._document(document_id)
        if document.status not in (DocumentStatus.DRAFT, DocumentStatus.PUBLISHED):
            raise ReviewNotAllowed("只有草稿或已发布状态的文档才能提交审核")
        if await self.store.find_pending(document_id) is not None:
            raise ReviewNotAllowed("该文档已有待审核任务")
        before_status = document.status
        review_id = self.ids.next_id()
        await self.store.insert_pending(review_id, document_id, before_status)
        saved = await self.documents.save_metadata(
            document, replace(document, status=DocumentStatus.PENDING_REVIEW)
        )
        if before_status == DocumentStatus.PUBLISHED:
            await self._unpublish(document_id)
        logger.info(
            "文档已提交审核：documentId=%s, reviewId=%s, beforeStatus=%s",
            document_id,
            review_id,
            before_status,
        )
        return saved

    async def approve(
        self,
        review_id: str,
        reviewer_id: object = UNDEFINED,
        reviewer_name: object = UNDEFINED,
        review_comment: str | None = None,
    ) -> Document:
        review = await self._pending(review_id)
        await self._save_decision(
            review,
            replace(
                review,
                review_result=1,
                reviewer_id=review.reviewer_id
                if reviewer_id is UNDEFINED
                else cast(str | None, reviewer_id),
                reviewer_name=review.reviewer_name
                if reviewer_name is UNDEFINED
                else cast(str | None, reviewer_name),
                review_comment=review_comment,
                reviewed_at=self._now(),
            ),
            reviewer_id,
            reviewer_name,
        )
        document = await self._document(review.document_id)
        saved = await self.documents.save_metadata(
            document,
            replace(document, status=DocumentStatus.PUBLISHED, publish_time=self._now()),
        )
        content = await self.documents.load_publication_content(cast(str, document.content_id))
        try:
            await self.publisher.after_publish(saved, content)
        except Exception as error:
            logger.warning("审核通过后索引投递失败：documentId=%s, %s", document.id, error)
        logger.info("审核通过：reviewId=%s, documentId=%s", review_id, document.id)
        return saved

    async def reject(
        self,
        review_id: str,
        review_comment: str,
        reviewer_id: object = UNDEFINED,
        reviewer_name: object = UNDEFINED,
    ) -> Document:
        if review_comment is None or not review_comment.strip(JS_WHITESPACE):
            raise ReviewNotAllowed("驳回意见不能为空")
        review = await self._pending(review_id)
        await self._save_decision(
            review,
            replace(
                review,
                review_result=2,
                reviewer_id=review.reviewer_id
                if reviewer_id is UNDEFINED
                else cast(str | None, reviewer_id),
                reviewer_name=review.reviewer_name
                if reviewer_name is UNDEFINED
                else cast(str | None, reviewer_name),
                review_comment=review_comment.strip(JS_WHITESPACE),
                reviewed_at=self._now(),
            ),
            reviewer_id,
            reviewer_name,
        )
        document = await self._document(review.document_id)
        saved = await self.documents.save_metadata(
            document, replace(document, status=DocumentStatus.DRAFT)
        )
        logger.info("审核驳回：reviewId=%s, documentId=%s", review_id, document.id)
        return saved

    async def _save_decision(
        self,
        current: ReviewRecord,
        target: ReviewRecord,
        reviewer_id: object,
        reviewer_name: object,
    ) -> None:
        omitted = {
            name
            for name, value in (("reviewer_id", reviewer_id), ("reviewer_name", reviewer_name))
            if value is UNDEFINED
        }
        if omitted:
            await self.store.save_review(
                current,
                target,
                provided_fields=frozenset(field.name for field in fields(target)) - omitted,
            )
        else:
            await self.store.save_review(current, target)

    async def _unpublish(self, document_id: DocumentId) -> None:
        try:
            await self.publisher.after_unpublish(document_id)
        except Exception as error:
            logger.warning("提交审核后索引清理失败：documentId=%s, %s", document_id, error)

    async def list_tasks(self, query: ReviewTaskQuery) -> ReviewPage:
        return await self.store.page_tasks(query)

    async def count_pending(self) -> int:
        return await self.store.count_pending()

    async def current_pending_for_document(self, document_id: DocumentId) -> ReviewRecord | None:
        return await self.store.find_pending(document_id, latest=True)

    async def history_for_document(self, document_id: DocumentId) -> tuple[ReviewRecord, ...]:
        return await self.store.history(document_id)
