from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from knowledge_hub.core.json_values import UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class AuthUser:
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
    status: int
    created_at: datetime
    updated_at: datetime
    email: str | None = None
    real_name: str | None = None
    avatar: str | None = None
    last_login_at: datetime | None = None
    deleted: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class RoleRecord:
    id: str
    role_name: str
    role_code: str
    status: int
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
    status: int


@dataclass(frozen=True, slots=True, kw_only=True)
class NewLinkValues:
    id: str
    user_id: object
    role_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RegisteredUser:
    user_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RegistrationResult:
    user_id: str
    message: str


@dataclass(frozen=True, slots=True, kw_only=True)
class LoginResult:
    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int | float
    user_info: AuthUser


class IdentityStore(Protocol):
    async def find_user_by_username(self, username: object) -> UserRecord | None: ...

    async def find_user_by_id(self, raw_id: object) -> UserRecord | None: ...

    async def role_codes(self, user_id: object) -> list[str]: ...

    async def save_new_user(self, values: NewUserValues) -> None: ...

    async def find_role_by_code(self, code: object) -> RoleRecord | None: ...

    async def find_user_role(self, user_id: object, role_id: object) -> UserRoleRecord | None: ...

    async def save_new_link(self, values: NewLinkValues) -> None: ...

    async def touch_last_login(self, raw_id: object, now: datetime) -> None: ...

    async def user_ids_by_role_code(self, code: object) -> list[str]: ...
