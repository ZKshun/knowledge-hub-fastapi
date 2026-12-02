from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, Index, SmallInteger, String, text
from sqlalchemy.orm import Mapped, mapped_column

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.integrations.postgres.database import Base
from knowledge_hub.modules.reviews.models import ReviewRecord


class ReviewRow(Base):
    __tablename__ = "kh_document_review"
    __table_args__ = (
        Index("idx_kh_document_review_document_id", "document_id"),
        Index(
            "idx_kh_document_review_pending",
            "review_result",
            postgresql_where=text("review_result IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    document_id: Mapped[int] = mapped_column(BigInteger)
    reviewer_id: Mapped[int | None] = mapped_column(BigInteger)
    reviewer_name: Mapped[str | None] = mapped_column(String)
    review_result: Mapped[int | None] = mapped_column(SmallInteger)
    review_comment: Mapped[str | None] = mapped_column(String)
    before_status: Mapped[int] = mapped_column(SmallInteger)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )


def node_date(value: datetime) -> datetime:
    value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def to_record(row: ReviewRow) -> ReviewRecord:
    return ReviewRecord(
        id=str(row.id),
        document_id=DocumentId(str(row.document_id)),
        reviewer_id=str(row.reviewer_id) if row.reviewer_id is not None else None,
        reviewer_name=row.reviewer_name,
        review_result=row.review_result,
        review_comment=row.review_comment,
        before_status=row.before_status,
        reviewed_at=node_date(row.reviewed_at) if row.reviewed_at is not None else None,
        created_at=node_date(row.created_at),
    )
