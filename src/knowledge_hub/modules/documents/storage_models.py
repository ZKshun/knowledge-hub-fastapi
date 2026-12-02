from base64 import b64decode, b64encode
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Literal, NotRequired, TypedDict, cast
from uuid import uuid4

from bson import ObjectId
from sqlalchemy import BigInteger, Boolean, DateTime, Integer, SmallInteger, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.elements import Cast

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.text import content_length
from knowledge_hub.core.text import node_utf8_string as node_utf8_string
from knowledge_hub.integrations.postgres.database import Base
from knowledge_hub.integrations.postgres.identifiers import bigint_parameter
from knowledge_hub.modules.documents.errors import OperationRecoveryError
from knowledge_hub.modules.documents.models import (
    Document,
    DocumentDetail,
    DocumentStatus,
    build_content_summary,
)

type OperationKind = Literal["create", "update", "delete"]
type OperationState = Literal["prepared", "completed", "compensation_pending", "compensated"]
type JsonValue = str | int | float | bool | None | list[JsonValue] | dict[str, JsonValue]


@dataclass(frozen=True, slots=True, kw_only=True)
class OperationRecord:
    operation_id: str
    document_id: DocumentId
    operation_type: OperationKind
    state: OperationState
    expected_version: int | None
    snapshot: dict[str, JsonValue]
    last_error: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class RecoveryReport:
    completed: int = 0
    compensated: int = 0
    failed: int = 0


class DocumentContentRecord(TypedDict):
    _id: ObjectId
    documentId: str
    content: str
    contentLength: int
    contentSummary: str | None
    version: int
    deleted: bool
    createdAt: datetime
    updatedAt: datetime
    operationId: NotRequired[str]
    creationFence: NotRequired[bool]


@dataclass(frozen=True, slots=True, kw_only=True)
class ContentSnapshot:
    content_id: str
    document_id: DocumentId
    content: str
    content_length: int
    content_summary: str | None
    version: int
    deleted: bool
    created_at: datetime
    updated_at: datetime
    operation_id: str | None


class DocumentRow(Base):
    __tablename__ = "kh_document"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(String)
    content_id: Mapped[str] = mapped_column(String, unique=True)
    summary: Mapped[str | None] = mapped_column(String)
    category_id: Mapped[int | None] = mapped_column(BigInteger)
    team_id: Mapped[int | None] = mapped_column(BigInteger)
    author_id: Mapped[int | None] = mapped_column(BigInteger)
    cover_image: Mapped[str | None] = mapped_column(String)
    tags: Mapped[str | None] = mapped_column(String)
    status: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    remark: Mapped[str | None] = mapped_column(String)
    view_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    like_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    comment_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    favourite_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    word_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    publish_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    is_public: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    create_by: Mapped[int | None] = mapped_column(BigInteger)
    update_by: Mapped[int | None] = mapped_column(BigInteger)
    deleted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class OperationRow(Base):
    __tablename__ = "kh_document_operation"

    operation_id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True)
    document_id: Mapped[int] = mapped_column(BigInteger)
    operation_type: Mapped[OperationKind] = mapped_column(String)
    state: Mapped[OperationState] = mapped_column(String)
    expected_version: Mapped[int | None] = mapped_column(Integer)
    snapshot: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def optional_id(value: int | None) -> str | None:
    return str(value) if value is not None else None


def to_operation_record(row: OperationRow) -> OperationRecord:
    return OperationRecord(
        operation_id=row.operation_id,
        document_id=DocumentId(str(row.document_id)),
        operation_type=row.operation_type,
        state=row.state,
        expected_version=row.expected_version,
        snapshot=row.snapshot,
        last_error=row.last_error,
        created_at=as_utc(row.created_at),
        updated_at=as_utc(row.updated_at),
    )


def to_document(row: DocumentRow, *, raw_status: bool = False) -> Document:
    return Document(
        id=DocumentId(str(row.id)),
        title=row.title,
        content_id=row.content_id,
        summary=row.summary,
        category_id=optional_id(row.category_id),
        team_id=optional_id(row.team_id),
        author_id=optional_id(row.author_id),
        cover_image=row.cover_image,
        tags=row.tags,
        status=row.status if raw_status else DocumentStatus(row.status),
        remark=row.remark,
        view_count=row.view_count,
        like_count=row.like_count,
        comment_count=row.comment_count,
        favourite_count=row.favourite_count,
        word_count=row.word_count,
        publish_time=as_utc(row.publish_time) if row.publish_time else None,
        is_public=row.is_public,
        created_at=as_utc(row.created_at),
        updated_at=as_utc(row.updated_at),
        create_by=optional_id(row.create_by),
        update_by=optional_id(row.update_by),
        deleted=row.deleted,
    )


def _bigint(value: str | int | float | None) -> Cast[int] | None:
    # The source pg SDK stringifies Number at binding time, preserving the raw
    # numeric actor on the business entity and its immediate response/publisher.
    if isinstance(value, int | float) and not isinstance(value, bool):
        value = js_string(value)
    return bigint_parameter(cast(str, value)) if value is not None else None


def _text(value: str | None) -> str | None:
    return node_utf8_string(value) if value is not None else None


def to_row(document: Document) -> DocumentRow:
    if document.content_id is None:
        raise ValueError("Persisted documents require a content ID")
    return DocumentRow(
        id=int(document.id),
        title=node_utf8_string(document.title),
        content_id=document.content_id,
        summary=_text(document.summary),
        category_id=_bigint(document.category_id),
        team_id=_bigint(document.team_id),
        author_id=_bigint(document.author_id),
        cover_image=_text(document.cover_image),
        tags=_text(document.tags),
        status=int(document.status),
        remark=_text(document.remark),
        view_count=document.view_count,
        like_count=document.like_count,
        comment_count=document.comment_count,
        favourite_count=document.favourite_count,
        word_count=document.word_count,
        publish_time=as_utc(document.publish_time).replace(tzinfo=None)
        if document.publish_time
        else None,
        is_public=document.is_public,
        created_at=as_utc(document.created_at).replace(tzinfo=None),
        updated_at=as_utc(document.updated_at).replace(tzinfo=None),
        create_by=_bigint(document.create_by),
        update_by=_bigint(document.update_by),
        deleted=document.deleted,
    )


def make_content_record(
    document_id: DocumentId,
    content: str,
    *,
    now: datetime,
    summary: str | None = None,
    operation_id: str | None = None,
) -> DocumentContentRecord:
    record: DocumentContentRecord = {
        "_id": ObjectId(),
        "documentId": str(document_id),
        "content": node_utf8_string(content),
        "contentLength": content_length(content),
        "contentSummary": node_utf8_string(
            summary if summary is not None else build_content_summary(content)
        ),
        "version": 1,
        "deleted": False,
        "createdAt": as_utc(now),
        "updatedAt": as_utc(now),
    }
    if operation_id is not None:
        record["operationId"] = operation_id
    return record


def encode_snapshot_text(value: str) -> str:
    # BSON permits NUL in strings; PostgreSQL JSONB does not. Encoding is lossless,
    # not encryption: private snapshots still require database access control.
    return b64encode(value.encode("utf-8")).decode("ascii")


def decode_snapshot_text(value: JsonValue) -> str:
    if not isinstance(value, str):
        raise OperationRecoveryError("Invalid encoded recovery text")
    return b64decode(value, validate=True).decode("utf-8")


@dataclass(frozen=True, slots=True)
class CreationPlan:
    operation: OperationRecord
    content: DocumentContentRecord
    detail: DocumentDetail


def plan_creation(draft: DocumentDetail) -> CreationPlan:
    operation_id = str(uuid4())
    content = make_content_record(
        draft.document.id,
        draft.content,
        now=draft.document.created_at,
        summary=draft.document.summary,
        operation_id=operation_id,
    )
    content_id = str(content["_id"])
    operation = OperationRecord(
        operation_id=operation_id,
        document_id=draft.document.id,
        operation_type="create",
        state="prepared",
        expected_version=None,
        snapshot={"content_id": content_id},
        last_error=None,
        created_at=draft.document.created_at,
        updated_at=draft.document.updated_at,
    )
    detail = replace(draft, document=replace(draft.document, content_id=content_id))
    return CreationPlan(operation, content, detail)


def creation_tombstone(operation: OperationRecord) -> DocumentContentRecord:
    content_id = operation.snapshot.get("content_id")
    if not isinstance(content_id, str):
        raise OperationRecoveryError("Create recovery snapshot lacks a content ID")
    return {
        "_id": ObjectId(content_id),
        "documentId": str(operation.document_id),
        "content": "",
        "contentLength": 0,
        "contentSummary": "",
        "version": 1,
        "deleted": True,
        "createdAt": operation.created_at,
        "updatedAt": datetime.now(UTC),
        "operationId": operation.operation_id,
        "creationFence": True,
    }


@dataclass(frozen=True, slots=True)
class MutationPlan:
    operation: OperationRecord
    detail: DocumentDetail
    changes: dict[str, object]


def plan_mutation(
    kind: OperationKind,
    current: DocumentDetail,
    target: DocumentDetail,
    content: ContentSnapshot | None,
    changes: dict[str, object],
) -> MutationPlan:
    now = datetime.now(UTC)
    before: JsonValue = None
    if content is not None and changes:
        before = {
            "content_base64": encode_snapshot_text(content.content),
            "contentLength": content.content_length,
            "summary_base64": encode_snapshot_text(content.content_summary)
            if content.content_summary is not None
            else None,
            "version": content.version,
            "deleted": content.deleted,
            "updatedAt": content.updated_at.isoformat(),
            "operationId": content.operation_id,
        }
    version = changes.get("version", content.version if content else None)
    operation = OperationRecord(
        operation_id=str(uuid4()),
        document_id=current.document.id,
        operation_type=kind,
        state="prepared",
        expected_version=content.version if before is not None and content else None,
        snapshot={
            "content_id": current.document.content_id,
            "metadata_updated_at": current.document.updated_at.isoformat(),
            "before": before,
            "applied_version": version if isinstance(version, int) else None,
        },
        last_error=None,
        created_at=now,
        updated_at=now,
    )
    return MutationPlan(operation=operation, detail=target, changes=changes)
