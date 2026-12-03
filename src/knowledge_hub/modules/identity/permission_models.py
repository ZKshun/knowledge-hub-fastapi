"""Permission ports for fixed Nest v9; raw DTO values retain missing/null identity."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.models import RoleRecord


@dataclass(frozen=True, slots=True, kw_only=True)
class CreatePermissionCommand:
    parent_id: object = UNDEFINED
    permission_name: object = UNDEFINED
    permission_code: object = UNDEFINED
    permission_type: object = UNDEFINED
    menu_url: object = UNDEFINED
    api_url: object = UNDEFINED
    method: object = UNDEFINED
    icon: object = UNDEFINED
    sort: object = UNDEFINED
    status: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdatePermissionCommand(CreatePermissionCommand):
    pass


@dataclass(frozen=True, slots=True, kw_only=True)
class AssignPermissionIdsCommand:
    permission_ids: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class PermissionQuery:
    keyword: object = UNDEFINED
    page: object = UNDEFINED
    page_size: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class NewPermissionValues:
    id: str
    parent_id: object
    permission_name: object
    permission_code: object
    permission_type: object
    menu_url: object
    api_url: object
    method: object
    icon: object
    sort: object
    status: object


@dataclass(frozen=True, slots=True, kw_only=True)
class PermissionRecord(NewPermissionValues):
    created_at: datetime
    updated_at: datetime
    deleted: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class NewRolePermissionValues:
    id: str
    role_id: object
    permission_id: object


@dataclass(frozen=True, slots=True, kw_only=True)
class NewUserPermissionValues:
    id: str
    user_id: object
    permission_id: object


@dataclass(frozen=True, slots=True, kw_only=True)
class PermissionPage:
    items: list[PermissionRecord]
    total: int
    page: object
    page_size: object


@dataclass(frozen=True, slots=True, kw_only=True)
class PermissionTreeNode:
    permission: PermissionRecord
    children: list["PermissionTreeNode"]


class PermissionReader(Protocol):
    async def get_user_permission_codes(self, raw_user_id: object) -> list[str]: ...


class PermissionStore(Protocol):
    async def list_enabled_permissions(self) -> list[PermissionRecord]: ...
    async def find_permission_by_id(self, raw_id: object) -> PermissionRecord | None: ...
    async def find_permission_by_code(self, code: object) -> PermissionRecord | None: ...
    async def list_enabled_children(self, raw_parent_id: object) -> list[PermissionRecord]: ...
    async def save_new_permission(self, values: NewPermissionValues) -> PermissionRecord: ...
    async def save_permission(self, permission: PermissionRecord) -> PermissionRecord: ...
    async def count_existing_children(self, raw_parent_id: object) -> int: ...
    async def count_role_permission_links(self, raw_permission_id: object) -> int: ...
    async def count_user_permission_links(self, raw_permission_id: object) -> int: ...
    async def query_permissions(
        self, query: PermissionQuery
    ) -> tuple[list[PermissionRecord], int]: ...
    async def find_role_by_id(self, raw_role_id: object) -> RoleRecord | None: ...
    async def find_enabled_permissions_by_ids(self, raw_ids: object) -> list[PermissionRecord]: ...
    async def get_role_permission_ids(self, raw_role_id: object) -> list[str]: ...
    async def delete_role_permission_links(self, raw_role_id: object) -> None: ...
    async def save_role_permission_link(self, values: NewRolePermissionValues) -> None: ...
    async def get_user_direct_permission_ids(self, raw_user_id: object) -> list[str]: ...
    async def delete_user_permission_links(self, raw_user_id: object) -> None: ...
    async def save_user_permission_link(self, values: NewUserPermissionValues) -> None: ...
    async def direct_permission_codes(self, raw_user_id: object) -> list[str]: ...
    async def role_permission_codes(self, raw_user_id: object) -> list[str]: ...
    async def enabled_role_codes(self, raw_user_id: object) -> list[str]: ...
