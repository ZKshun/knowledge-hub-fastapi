from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr, model_validator
from pydantic.alias_generators import to_camel

from knowledge_hub.modules.documents.schemas import LegacyValidationError, object_fields

_FIELDS = ("categoryId", "teamId", "authorId", "tags", "remark", "createBy", "isPublic")


class UploadParseRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")

    category_id: StrictStr | None = None
    team_id: StrictStr | None = None
    author_id: StrictStr | None = None
    tags: StrictStr | None = None
    remark: StrictStr | None = None
    create_by: StrictStr | None = None
    is_public: StrictBool | None = None

    @model_validator(mode="before")
    @classmethod
    def original_validation(cls, value: object) -> dict[str, object]:
        fields = object_fields(value)
        messages = [f"property {key} should not exist" for key in fields if key not in _FIELDS]
        for name in _FIELDS:
            item = fields.get(name)
            if item is None:
                continue
            if name != "isPublic":
                if not isinstance(item, str):
                    messages.append(f"{name} must be a string")
            else:
                if isinstance(item, str) and item in ("true", "1", "false", "0"):
                    item = fields[name] = item in ("true", "1")
                if not isinstance(item, bool):
                    messages.append("isPublic must be a boolean value")
        if messages:
            raise LegacyValidationError(messages)
        return fields


class UploadResult(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    document_id: str
    title: str
    file_url: str | None
    file_size: int
    file_extension: str
    content_length: int
    content_preview: str
    status: int
