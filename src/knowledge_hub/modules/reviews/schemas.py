"""The fixed Nest review DTO rules, preserving whitelist and decorator error order."""

import math
from dataclasses import asdict
from datetime import UTC, datetime
from typing import cast

from pydantic import BaseModel, ConfigDict, StrictInt, StrictStr, field_serializer, model_validator
from pydantic.alias_generators import to_camel

from knowledge_hub.modules.documents.schemas import (
    LegacyValidationError,
    WireModel,
    javascript_number,
    object_fields,
    query_number_errors,
)
from knowledge_hub.modules.reviews.models import ReviewPage, ReviewRecord, ReviewTaskQuery

_DECISION_FIELDS = ("reviewComment", "reviewerId", "reviewerName")
_QUERY_FIELDS = ("status", "page", "pageSize")


def validate_decision(value: object) -> dict[str, object]:
    data = object_fields(value)
    messages = [f"property {key} should not exist" for key in data if key not in _DECISION_FIELDS]
    for field in _DECISION_FIELDS:
        item = data.get(field)
        if item is not None and not isinstance(item, str):
            messages.append(f"{field} must be a string")
    if messages:
        raise LegacyValidationError(messages)
    return data


def validate_review_query(value: object) -> dict[str, object]:
    data = object_fields(value)
    messages = [f"property {key} should not exist" for key in data if key not in _QUERY_FIELDS]
    status = data.get("status")
    if status is not None and not isinstance(status, str):
        messages.append("status must be a string")
    for field in ("page", "pageSize"):
        if field not in data or data[field] is None:
            continue
        number = javascript_number(data[field])
        messages.extend(query_number_errors(field, number))
        if math.isfinite(number) and number.is_integer():
            data[field] = int(number)
    if messages:
        raise LegacyValidationError(messages)
    return data


class ReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    review_comment: StrictStr | None = None
    reviewer_id: StrictStr | None = None
    reviewer_name: StrictStr | None = None

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_decision(value)


class ReviewTasksQueryRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    status: StrictStr | None = None
    page: StrictInt = 1
    page_size: StrictInt = 20

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_review_query(value)


class ReviewResponse(WireModel):
    id: str
    document_id: str
    reviewer_id: str | None
    reviewer_name: str | None
    review_result: int | None
    review_comment: str | None
    before_status: int
    reviewed_at: datetime | None
    created_at: datetime

    @field_serializer("created_at", "reviewed_at", when_used="json")
    def serialize_time(self, value: datetime | None) -> str | None:
        return (
            value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            if value
            else None
        )


class ReviewPageResponse(WireModel):
    items: list[ReviewResponse]
    total: int
    page: int
    page_size: int


def review_query(request: ReviewTasksQueryRequest) -> ReviewTaskQuery:
    return ReviewTaskQuery(status=request.status, page=request.page, page_size=request.page_size)


def review_response(record: ReviewRecord) -> ReviewResponse:
    return ReviewResponse.model_validate(asdict(record))


def review_page_response(page: ReviewPage) -> ReviewPageResponse:
    return ReviewPageResponse(
        items=[review_response(record) for record in page.items],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )


def review_query_parameters() -> list[dict[str, object]]:
    properties = cast(
        dict[str, dict[str, object]], ReviewTasksQueryRequest.model_json_schema()["properties"]
    )
    return [
        {"name": name, "in": "query", "required": False, "schema": schema}
        for name, schema in properties.items()
    ]
