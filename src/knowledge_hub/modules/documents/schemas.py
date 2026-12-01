import math
import re
from collections.abc import Mapping
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Literal, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    field_serializer,
    model_validator,
)
from pydantic.alias_generators import to_camel

from knowledge_hub.modules.documents.errors import InvalidDocumentChange
from knowledge_hub.modules.documents.models import (
    CreateDocumentCommand,
    DocumentDetail,
    DocumentFieldValue,
    DocumentPage,
    DocumentQuery,
    DocumentStatus,
    JsonValue,
    PublishedDocumentDetail,
    UpdateDocumentCommand,
)
from knowledge_hub.modules.documents.publication_content import publication_content


class LegacyValidationError(Exception):
    def __init__(self, messages: list[str]) -> None:
        self.messages = messages
        super().__init__("Request validation failed")


BODY_FIELDS = (
    "title",
    "content",
    "summary",
    "categoryId",
    "teamId",
    "authorId",
    "coverImage",
    "tags",
    "status",
    "remark",
    "isPublic",
    "createBy",
)
ENUM_LABELS = ("Draft", "Published", "Archived")


def object_fields(value: object) -> dict[str, object]:
    if isinstance(value, Mapping):
        # class-transformer drops these prototype keys before whitelist validation.
        data = {
            str(key): item for key, item in value.items() if key not in ("__proto__", "constructor")
        }
        return {key: data[key] for key in sorted(data, key=_javascript_key_order)}
    if isinstance(value, list):
        return {str(index): item for index, item in enumerate(value)}
    return {}


def _javascript_key_order(key: str) -> tuple[int, int]:
    # JavaScript enumerates array-index keys first; the upper bound is exclusive.
    if key.isascii() and key.isdecimal() and (key == "0" or not key.startswith("0")):
        if len(key) <= 10:
            index = int(key)
            if index < 4_294_967_295:
                return 0, index
    return 1, 0


def validate_body(value: object, *, partial: bool) -> dict[str, object]:
    data = object_fields(value)
    fields = ("updateBy", *BODY_FIELDS[:-1]) if partial else BODY_FIELDS
    messages = [f"property {key} should not exist" for key in data if key not in fields]
    for field in fields:
        item = data.get(field)
        if item is None and (partial or field not in ("title", "content")):
            continue
        message = _field_error(field, item)
        if message:
            messages.append(message)
        elif field == "status" and isinstance(item, float):
            data[field] = int(item)
    if messages:
        raise LegacyValidationError(messages)
    return data


def _field_error(field: str, value: object) -> str | None:
    if field == "status":
        if type(value) in (int, float) and value in (0, 1, 2) or value in ENUM_LABELS:
            return None
        return "status must be one of the following values: 0, 1, 2"
    if field == "isPublic":
        return None if isinstance(value, bool) else "isPublic must be a boolean value"
    return None if isinstance(value, str) else f"{field} must be a string"


_SPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
    "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_RADIX = re.compile(r"0(?:[xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)\Z")
_QUERY_FIELDS = ("title", "categoryId", "teamId", "authorId", "status", "page", "pageSize")


def javascript_number(value: object) -> float:
    if not isinstance(value, str):
        return math.nan
    text = value.strip(_SPACE)
    if not text:
        return 0.0
    if text in ("Infinity", "+Infinity", "-Infinity"):
        return float(text)
    try:
        if _RADIX.fullmatch(text):
            return float(int(text, 0))
        return float(text) if _DECIMAL.fullmatch(text) else math.nan
    except (ValueError, OverflowError):
        return math.nan


def validate_query(value: object) -> dict[str, object]:
    data = object_fields(value)
    messages = [f"property {key} should not exist" for key in data if key not in _QUERY_FIELDS]
    for field in _QUERY_FIELDS:
        if field not in data or data[field] is None:
            continue
        if field in ("status", "page", "pageSize"):
            number = javascript_number(data[field])
            messages.extend(_number_errors(field, number))
            if math.isfinite(number) and number.is_integer():
                data[field] = int(number)
        elif not isinstance(data[field], str):
            messages.append(f"{field} must be a string")
    if messages:
        raise LegacyValidationError(messages)
    return data


def _number_errors(field: str, value: float) -> list[str]:
    errors = []
    if field == "pageSize" and not value <= 100:
        errors.append("pageSize must not be greater than 100")
    if field != "status" and not value >= 1:
        errors.append(f"{field} must not be less than 1")
    if not math.isfinite(value) or not value.is_integer():
        errors.append(f"{field} must be an integer number")
    return errors


def query_parameters() -> list[dict[str, object]]:
    properties = cast(
        dict[str, dict[str, object]], DocumentQueryRequest.model_json_schema()["properties"]
    )
    return [
        {"name": name, "in": "query", "required": False, "schema": schema}
        for name, schema in properties.items()
    ]


type StatusInput = StrictInt | Literal["Draft", "Published", "Archived"] | None


class DocumentFields(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    title: StrictStr | None = None
    content: StrictStr | None = None
    summary: StrictStr | None = None
    category_id: StrictStr | None = None
    team_id: StrictStr | None = None
    author_id: StrictStr | None = None
    cover_image: StrictStr | None = None
    tags: StrictStr | None = None
    status: StatusInput = None
    remark: StrictStr | None = None
    is_public: StrictBool | None = None


class CreateDocumentRequest(DocumentFields):
    title: StrictStr
    content: StrictStr
    create_by: StrictStr | None = None

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_body(value, partial=False)


class UpdateDocumentRequest(DocumentFields):
    update_by: StrictStr | None = None

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_body(value, partial=True)


class DocumentQueryRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    title: StrictStr | None = None
    category_id: StrictStr | None = None
    team_id: StrictStr | None = None
    author_id: StrictStr | None = None
    status: StrictInt | None = None
    page: StrictInt = Field(default=1, json_schema_extra={"minimum": 1})
    page_size: StrictInt = Field(default=20, json_schema_extra={"minimum": 1, "maximum": 100})

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_query(value)


class WireModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class DocumentMetadataResponse(WireModel):
    id: str
    title: str
    content_id: str
    summary: str | None
    category_id: str | None
    team_id: str | None
    author_id: str | None
    cover_image: str | None
    tags: str | None
    status: int
    remark: str | None
    view_count: int
    like_count: int
    comment_count: int
    favourite_count: int
    word_count: int
    publish_time: datetime | None
    is_public: bool
    created_at: datetime
    updated_at: datetime
    create_by: str | None
    update_by: str | None
    deleted: bool

    @field_serializer("created_at", "updated_at", "publish_time", when_used="json")
    def serialize_time(self, value: datetime | None) -> str | None:
        return (
            value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            if value
            else None
        )


class DocumentResponse(DocumentMetadataResponse):
    content: str


class PublishedDocumentResponse(DocumentMetadataResponse):
    content: JsonValue


class DocumentPageResponse(WireModel):
    items: list[DocumentMetadataResponse]
    total: int
    page: int
    page_size: int


class DeleteDocumentResponse(WireModel):
    id: str
    deleted: bool


class ErrorResponse(WireModel):
    status_code: int
    message: str | list[str]
    error: str | None = None


def create_command(request: CreateDocumentRequest) -> CreateDocumentCommand:
    status = request.status
    if isinstance(status, str):
        # Numeric TypeScript enums also validate their labels; legacy SQL then fails.
        raise InvalidDocumentChange("Document status label cannot be persisted")
    return CreateDocumentCommand(
        title=request.title,
        content=request.content,
        summary=request.summary,
        category_id=request.category_id,
        team_id=request.team_id,
        author_id=request.author_id,
        cover_image=request.cover_image,
        tags=request.tags,
        remark=request.remark,
        status=DocumentStatus(status) if status is not None else None,
        is_public=request.is_public,
        create_by=request.create_by,
    )


def update_command(request: UpdateDocumentRequest) -> UpdateDocumentCommand:
    return UpdateDocumentCommand(
        changes=cast(
            dict[str, DocumentFieldValue],
            request.model_dump(exclude_unset=True),
        )
    )


def document_query(request: DocumentQueryRequest) -> DocumentQuery:
    return DocumentQuery(
        title=request.title,
        category_id=request.category_id,
        team_id=request.team_id,
        author_id=request.author_id,
        status=request.status,
        page=request.page,
        page_size=request.page_size,
    )


def document_response(detail: DocumentDetail) -> DocumentResponse:
    return DocumentResponse.model_validate({**asdict(detail.document), "content": detail.content})


def published_document_response(detail: PublishedDocumentDetail) -> PublishedDocumentResponse:
    return PublishedDocumentResponse.model_validate(
        {**asdict(detail.document), "content": publication_content(detail.content)}
    )


def page_response(page: DocumentPage) -> DocumentPageResponse:
    return DocumentPageResponse(
        items=[
            DocumentMetadataResponse.model_validate(asdict(document)) for document in page.items
        ],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )
