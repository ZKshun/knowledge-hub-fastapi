"""Fixed v9 PermissionService, preserving each repository await and partial commit."""

from dataclasses import replace
from typing import cast

from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.js_values import js_property
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.security import js_truthy
from knowledge_hub.modules.identity.errors import (
    IdentityBadRequest,
    IdentityConflict,
    IdentityNotFound,
)
from knowledge_hub.modules.identity.permission_models import (
    AssignPermissionIdsCommand,
    CreatePermissionCommand,
    NewPermissionValues,
    NewRolePermissionValues,
    NewUserPermissionValues,
    PermissionPage,
    PermissionQuery,
    PermissionRecord,
    PermissionStore,
    PermissionTreeNode,
    UpdatePermissionCommand,
)

ADMIN_OPERATION_PERMISSIONS = (
    "document:list",
    "document:create",
    "document:edit",
    "document:delete",
    "document:review",
    "document:category",
    "document:category:query",
    "document:tag",
    "document:version",
    "system:user",
    "system:role",
    "system:permission",
    "system:permission:create",
    "system:permission:edit",
    "system:permission:delete",
    "system:team",
    "system:statistics",
    "system:settings",
)


class PermissionService:
    def __init__(self, *, store: PermissionStore, ids: IdGenerator) -> None:
        self.store = store
        self.ids = ids

    async def list_all(self) -> list[PermissionRecord]:
        return await self.store.list_enabled_permissions()

    async def get_by_id(self, raw_id: object) -> PermissionRecord:
        permission = await self.store.find_permission_by_id(raw_id)
        if permission is None:
            raise IdentityNotFound("权限不存在")
        return permission

    async def get_children(self, raw_parent_id: object) -> list[PermissionRecord]:
        return await self.store.list_enabled_children(raw_parent_id)

    async def create(self, command: CreatePermissionCommand) -> PermissionRecord:
        code = _field(command, "permission_code")
        if await self.store.find_permission_by_code(code) is not None:
            raise IdentityConflict("权限编码已存在")
        return await self.store.save_new_permission(
            NewPermissionValues(
                id=self.ids.next_id(),
                parent_id=_nullish(_field(command, "parent_id"), "0"),
                permission_name=_field(command, "permission_name"),
                permission_code=code,
                permission_type=_field(command, "permission_type"),
                menu_url=_nullish(_field(command, "menu_url"), None),
                api_url=_nullish(_field(command, "api_url"), None),
                method=_nullish(_field(command, "method"), None),
                icon=_nullish(_field(command, "icon"), None),
                sort=_nullish(_field(command, "sort"), 0),
                status=_nullish(_field(command, "status"), 1),
            )
        )

    async def update(self, raw_id: object, command: UpdatePermissionCommand) -> PermissionRecord:
        permission = await self.get_by_id(raw_id)
        changes: dict[str, object] = {}
        code = _field(command, "permission_code")
        if js_truthy(code) and not _same(code, permission.permission_code):
            if await self.store.find_permission_by_code(code) is not None:
                raise IdentityConflict("权限编码已存在")
            changes["permission_code"] = code
        for name in (
            "permission_name",
            "permission_type",
            "parent_id",
            "menu_url",
            "api_url",
            "method",
            "icon",
            "sort",
            "status",
        ):
            value = _field(command, name)
            if value is not UNDEFINED:
                if name == "parent_id" and _same(value, raw_id):
                    raise IdentityBadRequest("父权限不能是自己")
                changes[name] = value
        return await self.store.save_permission(
            replace(
                permission,
                parent_id=changes.get("parent_id", permission.parent_id),
                permission_code=changes.get("permission_code", permission.permission_code),
                permission_name=changes.get("permission_name", permission.permission_name),
                permission_type=changes.get("permission_type", permission.permission_type),
                menu_url=changes.get("menu_url", permission.menu_url),
                api_url=changes.get("api_url", permission.api_url),
                method=changes.get("method", permission.method),
                icon=changes.get("icon", permission.icon),
                sort=changes.get("sort", permission.sort),
                status=changes.get("status", permission.status),
            )
        )

    async def delete(self, raw_id: object) -> None:
        permission = await self.get_by_id(raw_id)
        if await self.store.count_existing_children(raw_id) > 0:
            raise IdentityBadRequest("存在子权限，无法删除")
        role_bound = await self.store.count_role_permission_links(raw_id)
        user_bound = await self.store.count_user_permission_links(raw_id)
        if role_bound > 0 or user_bound > 0:
            raise IdentityBadRequest("权限仍有关联角色或用户，无法删除")
        await self.store.save_permission(replace(permission, deleted=True))

    async def page(self, query: PermissionQuery) -> PermissionPage:
        # Access before repository entry mirrors query.page/query.pageSize in Nest.
        page = _nullish(_field(query, "page"), 1)
        size = _nullish(_field(query, "page_size"), 20)
        items, total = await self.store.query_permissions(
            PermissionQuery(page=page, page_size=size, keyword=_field(query, "keyword"))
        )
        return PermissionPage(items=items, total=total, page=page, page_size=size)

    async def get_tree(self) -> list[PermissionTreeNode]:
        permissions = await self.store.list_enabled_permissions()

        def build(parent: str) -> list[PermissionTreeNode]:
            return [
                PermissionTreeNode(permission=p, children=build(p.id))
                for p in permissions
                if _same(p.parent_id, parent)
            ]

        return build("0")

    async def get_role_permission_ids(self, raw_role_id: object) -> list[str]:
        await self._ensure_role_exists(raw_role_id)
        return await self.store.get_role_permission_ids(raw_role_id)

    async def assign_role_permissions(
        self, raw_role_id: object, command: AssignPermissionIdsCommand
    ) -> object:
        await self._ensure_role_exists(raw_role_id)
        ids = _field(command, "permission_ids")
        await self._validate_permission_ids(ids)
        await self.store.delete_role_permission_links(raw_role_id)
        for permission_id in _iter_ids(ids):
            await self.store.save_role_permission_link(
                NewRolePermissionValues(
                    id=self.ids.next_id(), role_id=raw_role_id, permission_id=permission_id
                )
            )
        return ids

    async def get_user_direct_permission_ids(self, raw_user_id: object) -> list[str]:
        return await self.store.get_user_direct_permission_ids(raw_user_id)

    async def assign_user_permissions(
        self, raw_user_id: object, command: AssignPermissionIdsCommand
    ) -> object:
        ids = _field(command, "permission_ids")
        await self._validate_permission_ids(ids)
        await self.store.delete_user_permission_links(raw_user_id)
        for permission_id in _iter_ids(ids):
            await self.store.save_user_permission_link(
                NewUserPermissionValues(
                    id=self.ids.next_id(), user_id=raw_user_id, permission_id=permission_id
                )
            )
        return ids

    async def get_user_permission_codes(self, raw_user_id: object) -> list[str]:
        direct = await self.store.direct_permission_codes(raw_user_id)
        via_role = await self.store.role_permission_codes(raw_user_id)
        codes = dict.fromkeys([*direct, *via_role])
        role_codes = await self.store.enabled_role_codes(raw_user_id)
        if "ROLE_ADMIN" in role_codes:
            codes.update(dict.fromkeys(ADMIN_OPERATION_PERMISSIONS))
        return list(codes)

    async def _ensure_role_exists(self, raw_role_id: object) -> None:
        if await self.store.find_role_by_id(raw_role_id) is None:
            raise IdentityNotFound("角色不存在")

    async def _validate_permission_ids(self, ids: object) -> None:
        length = (
            len(ids.encode("utf-16-le", errors="surrogatepass")) // 2
            if isinstance(ids, str)
            else len(ids)
            if isinstance(ids, list)
            else js_property(ids, "length")
        )
        if not js_truthy(length):
            return
        found = await self.store.find_enabled_permissions_by_ids(ids)
        if not _same(len(found), length):
            raise IdentityNotFound("部分权限不存在或已禁用")


def _field(command: object, name: str) -> object:
    if isinstance(command, list) and name == "sort":
        return list.sort  # Array.prototype.sort is visible on a raw array DTO.
    if isinstance(command, (CreatePermissionCommand, AssignPermissionIdsCommand, PermissionQuery)):
        return getattr(command, name)
    head, *tail = name.split("_")
    return js_property(command, head + "".join(part.title() for part in tail))


def _nullish(value: object, fallback: object) -> object:
    return fallback if value is None or value is UNDEFINED else value


def _same(left: object, right: object) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    if isinstance(left, list | dict) or isinstance(right, list | dict):
        return left is right
    return type(left) is type(right) and left == right


def _iter_ids(ids: object) -> list[object] | str:
    if not isinstance(ids, list | str):
        raise TypeError("dto.permissionIds is not iterable")
    return cast(list[object] | str, ids)
