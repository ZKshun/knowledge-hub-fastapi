from dataclasses import replace
from typing import cast

from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.errors import (
    IdentityBadRequest,
    IdentityConflict,
    IdentityNotFound,
)
from knowledge_hub.modules.identity.models import (
    CreateRoleCommand,
    IdentityStore,
    RoleRecord,
    UpdateRoleCommand,
)


class RoleService:
    def __init__(self, *, store: IdentityStore, ids: IdGenerator) -> None:
        self.store = store
        self.ids = ids

    async def list_all(self) -> list[RoleRecord]:
        return await self.store.list_enabled_roles()

    async def get_by_id(self, raw_id: object) -> RoleRecord:
        role = await self.store.find_role_by_id(raw_id)
        if role is None:
            raise IdentityNotFound("角色不存在")
        return role

    async def create(self, command: CreateRoleCommand) -> RoleRecord:
        if await self.store.find_role_by_code(command.role_code) is not None:
            raise IdentityConflict("角色编码已存在")
        return await self.store.save_role(
            RoleRecord(
                id=self.ids.next_id(),
                role_name=cast(str, command.role_name),
                role_code=cast(str, command.role_code),
                description=cast(
                    str | None, None if command.description is UNDEFINED else command.description
                ),
                status=1,
            )
        )

    async def update(self, raw_id: object, command: UpdateRoleCommand) -> RoleRecord:
        role = await self.get_by_id(raw_id)
        return await self.store.save_role(
            replace(
                role,
                **{
                    key: getattr(command, key)
                    for key in ("role_name", "description", "status")
                    if getattr(command, key) is not UNDEFINED
                },
            )
        )

    async def delete(self, raw_id: object) -> None:
        role = await self.get_by_id(raw_id)
        if await self.store.count_role_links(raw_id) > 0:
            raise IdentityBadRequest("角色仍有关联用户，无法删除")
        await self.store.remove_role(role)
