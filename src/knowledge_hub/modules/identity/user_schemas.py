"""The fixed user DTO and ten-field UserVO boundary, separate from AuthUser."""

from dataclasses import asdict
from datetime import UTC, datetime

from pydantic import StrictStr, field_serializer

from knowledge_hub.modules.documents.schemas import WireModel
from knowledge_hub.modules.identity.models import (
    CreateUserCommand,
    UpdateProfileCommand,
    UpdateUserCommand,
    UserPage,
    UserQuery,
    UserStatistics,
    UserVO,
)
from knowledge_hub.modules.identity.schemas import IdentityRequest, command_fields, wire_number


class CreateUserRequest(IdentityRequest):
    dto_name = "CreateUserDto"
    username: StrictStr
    password: StrictStr
    email: StrictStr | None = None
    real_name: StrictStr | None = None
    avatar: StrictStr | None = None
    status: object = None
    role_codes: list[StrictStr] | None = None


class UpdateProfileRequest(IdentityRequest):
    dto_name = "UpdateProfileDto"
    email: StrictStr | None = None
    real_name: StrictStr | None = None
    avatar: StrictStr | None = None


class UpdateUserRequest(UpdateProfileRequest):
    dto_name = "UpdateUserDto"
    status: object = None


class UserQueryRequest(IdentityRequest):
    dto_name = "QueryUserDto"
    keyword: StrictStr | None = None
    role_code: StrictStr | None = None
    status: object = None
    page: object = 1
    page_size: object = 20


class AssignRolesRequest(IdentityRequest):
    dto_name = "AssignRolesDto"
    role_codes: list[StrictStr]


class ChangePasswordRequest(IdentityRequest):
    dto_name = "ChangePasswordDto"
    old_password: StrictStr
    new_password: StrictStr


class ResetPasswordRequest(IdentityRequest):
    dto_name = "ResetPasswordDto"
    new_password: StrictStr


class UserResponse(WireModel):
    id: str
    username: str
    email: str | None
    real_name: str | None
    avatar: str | None
    status: object
    last_login_at: datetime | None
    created_at: datetime
    updated_at: datetime
    role_codes: list[str]

    @field_serializer("last_login_at", "created_at", "updated_at", when_used="json")
    def serialize_time(self, value: datetime | None) -> str | None:
        return (
            value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            if value is not None
            else None
        )

    @field_serializer("status", when_used="json")
    def serialize_status(self, value: object) -> object:
        return wire_number(value)


class UserPageResponse(WireModel):
    items: list[UserResponse]
    total: int
    page: object
    page_size: object

    @field_serializer("page", "page_size", when_used="json")
    def serialize_page(self, value: object) -> object:
        return wire_number(value)


class UserStatisticsResponse(WireModel):
    document_count: int
    view_count: float
    like_count: float
    comment_count: float

    @field_serializer(
        "document_count", "view_count", "like_count", "comment_count", when_used="json"
    )
    def serialize_number(self, value: int | float) -> object:
        return wire_number(value)


class UserRolesResponse(WireModel):
    user_id: str
    role_codes: object


def create_user_command(request: CreateUserRequest) -> CreateUserCommand:
    return CreateUserCommand(**command_fields(request))


def update_user_command(request: UpdateUserRequest) -> UpdateUserCommand:
    return UpdateUserCommand(**command_fields(request))


def update_profile_command(request: UpdateProfileRequest) -> UpdateProfileCommand:
    return UpdateProfileCommand(**command_fields(request))


def user_query(request: UserQueryRequest) -> UserQuery:
    return UserQuery(**command_fields(request))


def user_response(user: UserVO) -> UserResponse:
    return UserResponse.model_validate(asdict(user))


def user_page_response(page: UserPage) -> UserPageResponse:
    return UserPageResponse(
        items=[user_response(user) for user in page.items],
        total=page.total,
        page=page.page,
        page_size=page.page_size,
    )


def statistics_response(result: UserStatistics) -> UserStatisticsResponse:
    return UserStatisticsResponse.model_validate(asdict(result))
