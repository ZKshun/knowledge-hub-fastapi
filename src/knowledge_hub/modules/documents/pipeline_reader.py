from typing import cast

from bson import ObjectId
from bson.codec_options import DatetimeConversion
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy import select

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.json_values import encode_json, number_text
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.integrations.postgres.identifiers import bigint_parameter
from knowledge_hub.modules.documents.models import JsonValue
from knowledge_hub.modules.documents.storage_models import (
    DocumentContentRecord,
    DocumentRow,
    as_utc,
    optional_id,
)
from knowledge_hub.modules.pipeline.models import PipelineDocument


class PostgresMongoDocumentReader:
    """Read the original pipeline's loose PG/Mongo shape without CRUD recovery fences."""

    def __init__(
        self, postgres: PostgresDatabase, collection: AsyncCollection[DocumentContentRecord]
    ) -> None:
        self.postgres = postgres
        self.collection = collection

    async def get_document(self, document_id: JsonValue) -> PipelineDocument | None:
        query = select(DocumentRow).where(DocumentRow.deleted.is_(False)).limit(1)
        # TypeORM's default null where behavior omits this predicate entirely.
        if document_id is not None:
            query = query.where(DocumentRow.id == bigint_parameter(_pg_parameter(document_id)))
        async with self.postgres.sessions() as session:
            row = await session.scalar(query)
        if row is None:
            return None
        collection = self.collection.with_options(
            codec_options=self.collection.codec_options.with_options(
                datetime_conversion=DatetimeConversion.DATETIME_AUTO
            )
        )
        content = await collection.find_one({"_id": ObjectId(row.content_id), "deleted": False})
        body = content.get("content") if content is not None else None
        return PipelineDocument(
            id=DocumentId(str(row.id)),
            title=row.title,
            content=cast(JsonValue, body) if body is not None else "",
            summary=row.summary,
            category_id=optional_id(row.category_id),
            author_id=optional_id(row.author_id),
            team_id=optional_id(row.team_id),
            status=row.status,
            tags=row.tags,
            is_public=row.is_public,
            view_count=row.view_count,
            like_count=row.like_count,
            comment_count=row.comment_count,
            publish_time=as_utc(row.publish_time) if row.publish_time is not None else None,
            created_at=as_utc(row.created_at),
            updated_at=as_utc(row.updated_at),
        )

    async def list_published_documents(self) -> list[PipelineDocument]:
        query = select(DocumentRow).where(DocumentRow.deleted.is_(False), DocumentRow.status == 1)
        async with self.postgres.sessions() as session:
            rows = (await session.scalars(query)).all()
        collection = self.collection.with_options(
            codec_options=self.collection.codec_options.with_options(
                datetime_conversion=DatetimeConversion.DATETIME_AUTO
            )
        )
        documents = []
        for row in rows:
            content = await collection.find_one({"_id": ObjectId(row.content_id), "deleted": False})
            body = content.get("content") if content is not None else None
            documents.append(
                PipelineDocument(
                    id=DocumentId(str(row.id)),
                    title=row.title,
                    content=cast(JsonValue, body) if body is not None else "",
                    summary=row.summary,
                    category_id=optional_id(row.category_id),
                    author_id=optional_id(row.author_id),
                    team_id=optional_id(row.team_id),
                    status=row.status,
                    tags=row.tags,
                    is_public=row.is_public,
                    view_count=row.view_count,
                    like_count=row.like_count,
                    comment_count=row.comment_count,
                    publish_time=as_utc(row.publish_time) if row.publish_time is not None else None,
                    created_at=as_utc(row.created_at),
                    updated_at=as_utc(row.updated_at),
                )
            )
        return documents


def _pg_parameter(value: JsonValue) -> str:
    """node-postgres prepareValue for the JSON shapes delivered by the consumer."""
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return number_text(value)
    if isinstance(value, list):
        return "{" + ",".join(_pg_array_element(item) for item in value) + "}"
    return encode_json(value).decode("utf-8")


def _pg_array_element(value: JsonValue) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, list):
        return _pg_parameter(value)
    text = _pg_parameter(value).replace("\\", "\\\\").replace('"', '\\"')
    return '"' + text + '"'
