from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from knowledge_hub.core.json_values import UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class AuthUser:
    permissions: list[str]
    user_id: str
    username: str
    roles: list[str]
    real_name: str | None = None
    email: str | None = None
    avatar: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UserRecord:
    id: str
    username: str
    password: str
    status: object
    created_at: datetime
    updated_at: datetime
    email: str | None = None
    real_name: str | None = None
    avatar: str | None = None
    last_login_at: datetime | None = None
    deleted: bool = False
    email_verified: int = 1


@dataclass(frozen=True, slots=True, kw_only=True)
class RoleRecord:
    id: str
    role_name: str
    role_code: str
    status: object
    description: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UserRoleRecord:
    id: str
    user_id: str
    role_id: str
    created_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class RegisterCommand:
    username: object = UNDEFINED
    password: object = UNDEFINED
    email: object = UNDEFINED
    real_name: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class NewUserValues:
    id: str
    username: object
    password: str
    email: object
    real_name: object
    status: object
    email_verified: int = 1
    avatar: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class NewLinkValues:
    id: str
    user_id: object
    role_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RegisteredUser:
    user_id: str
    email_verification_required: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class RegistrationResult:
    user_id: str
    message: str
    email_verification_required: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageResult:
    message: str


@dataclass(frozen=True, slots=True, kw_only=True)
class UserVO:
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


@dataclass(frozen=True, slots=True, kw_only=True)
class UserPage:
    items: list[UserVO]
    total: int
    page: object
    page_size: object


@dataclass(frozen=True, slots=True, kw_only=True)
class UserStatistics:
    document_count: int
    view_count: float
    like_count: float
    comment_count: float


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateUserCommand:
    username: object = UNDEFINED
    password: object = UNDEFINED
    email: object = UNDEFINED
    real_name: object = UNDEFINED
    avatar: object = UNDEFINED
    status: object = UNDEFINED
    role_codes: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateProfileCommand:
    email: object = UNDEFINED
    real_name: object = UNDEFINED
    avatar: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateUserCommand(UpdateProfileCommand):
    status: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class UserQuery:
    page: object = UNDEFINED
    page_size: object = UNDEFINED
    keyword: object = UNDEFINED
    status: object = UNDEFINED
    role_code: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateRoleCommand:
    role_name: object = UNDEFINED
    role_code: object = UNDEFINED
    description: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateRoleCommand:
    role_name: object = UNDEFINED
    description: object = UNDEFINED
    status: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginResult:
    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int | float
    user_info: AuthUser


class IdentityStore(Protocol):
    async def find_user_by_email(self, email: object) -> UserRecord | None: ...

    async def find_role_by_id(self, raw_id: object) -> RoleRecord | None: ...

    async def enabled_roles_by_codes(self, codes: object) -> list[RoleRecord]: ...

    async def list_enabled_roles(self) -> list[RoleRecord]: ...

    async def query_users(self, query: UserQuery) -> tuple[list[UserRecord], int]: ...

    async def save_user(self, user: UserRecord) -> UserRecord: ...

    async def save_role(self, role: RoleRecord) -> RoleRecord: ...

    async def delete_user_links(self, raw_id: object) -> None: ...

    async def count_role_links(self, raw_id: object) -> int: ...

    async def remove_role(self, role: RoleRecord) -> None: ...

    async def count_authored_documents(self, raw_id: object) -> int: ...

    async def sum_authored_document_metrics(self, raw_id: object) -> dict[str, object] | None: ...

    async def find_user_by_username(self, username: object) -> UserRecord | None: ...

    async def find_user_by_id(self, raw_id: object) -> UserRecord | None: ...

    async def role_codes(self, user_id: object) -> list[str]: ...

    async def save_new_user(self, values: NewUserValues) -> None: ...

    async def find_role_by_code(self, code: object) -> RoleRecord | None: ...

    async def find_user_role(self, user_id: object, role_id: object) -> UserRoleRecord | None: ...

    async def save_new_link(self, values: NewLinkValues) -> None: ...

    async def touch_last_login(self, raw_id: object, now: datetime) -> None: ...

    async def user_ids_by_role_code(self, code: object) -> list[str]: ...
