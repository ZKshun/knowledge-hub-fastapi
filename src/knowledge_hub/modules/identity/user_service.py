import asyncio
from dataclasses import replace
from typing import cast

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.js_values import js_property, js_string
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.core.security import PasswordCodec, js_truthy
from knowledge_hub.modules.identity.errors import (
    IdentityBadRequest,
    IdentityConflict,
    IdentityNotFound,
    IdentityUnauthorized,
)
from knowledge_hub.modules.identity.models import (
    AuthUser,
    CreateUserCommand,
    IdentityStore,
    NewLinkValues,
    NewUserValues,
    RegisterCommand,
    RegisteredUser,
    RoleRecord,
    UpdateProfileCommand,
    UpdateUserCommand,
    UserPage,
    UserQuery,
    UserRecord,
    UserStatistics,
    UserVO,
)
from knowledge_hub.modules.identity.permission_models import PermissionReader


class UserService:
    def __init__(
        self,
        *,
        store: IdentityStore,
        passwords: PasswordCodec,
        ids: IdGenerator,
        clock: Clock,
        permissions: PermissionReader,
    ) -> None:
        self.store = store
        self.passwords = passwords
        self.ids = ids
        self.clock = clock
        self.permissions = permissions

    async def find_by_username(self, username: object) -> UserRecord | None:
        return await self.store.find_user_by_username(username)

    async def find_by_email(self, email: object) -> UserRecord | None:
        return await self.store.find_user_by_email(email)

    async def find_by_id_or_throw(self, raw_id: object) -> UserRecord:
        user = await self.store.find_user_by_id(raw_id)
        if user is None:
            raise IdentityNotFound("用户不存在")
        return user

    @staticmethod
    def to_auth_user(user: UserRecord, roles: list[str], permissions: list[str]) -> AuthUser:
        return AuthUser(
            user_id=user.id,
            username=user.username,
            real_name=user.real_name,
            email=user.email,
            avatar=user.avatar,
            roles=roles,
            permissions=permissions,
        )

    async def build_auth_user(self, raw_id: object) -> AuthUser:
        user = await self.find_by_id_or_throw(raw_id)
        if user.status != 1:
            raise IdentityUnauthorized("账户已禁用")
        roles = await self.store.role_codes(raw_id)
        permissions = await self.permissions.get_user_permission_codes(raw_id)
        return self.to_auth_user(user, roles, permissions)

    async def validate_credentials(self, username: object, password: object) -> AuthUser:
        user = await self.find_by_username(username)
        if user is None:
            raise IdentityUnauthorized("用户名或密码错误")
        if user.status != 1:
            raise IdentityUnauthorized("账户已禁用")
        if user.email_verified == 0:
            raise IdentityUnauthorized("账户未激活，请先验证邮箱")
        if not await self.passwords.compare(cast(str, password), user.password):
            raise IdentityUnauthorized("用户名或密码错误")
        roles = await self.store.role_codes(user.id)
        permissions = await self.permissions.get_user_permission_codes(user.id)
        return self.to_auth_user(user, roles, permissions)

    async def register(
        self, command: RegisterCommand, *, require_email_verification: object = UNDEFINED
    ) -> RegisteredUser:
        if await self.find_by_username(command.username) is not None:
            raise IdentityConflict("用户名已存在")
        if js_truthy(command.email) and await self.find_by_email(command.email) is not None:
            raise IdentityConflict("邮箱已被使用")
        user_id = self.ids.next_id()
        need_verify = (
            js_truthy(command.email)
            if js_truthy(require_email_verification)
            else require_email_verification
        )
        encoded = await self.passwords.hash(cast(str, command.password), 10)
        await self.store.save_new_user(
            NewUserValues(
                id=user_id,
                username=command.username,
                password=encoded,
                email=None if command.email is UNDEFINED else command.email,
                real_name=None if command.real_name is UNDEFINED else command.real_name,
                status=0 if js_truthy(need_verify) else 1,
                email_verified=0 if js_truthy(need_verify) else 1,
            )
        )
        await self.assign_role(user_id, "ROLE_USER")
        return RegisteredUser(user_id=user_id, email_verification_required=need_verify)

    async def to_user_vo(self, user: UserRecord) -> UserVO:
        roles = await self.store.role_codes(user.id)
        return UserVO(
            id=user.id,
            username=user.username,
            email=user.email,
            real_name=user.real_name,
            avatar=user.avatar,
            status=user.status,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
            updated_at=user.updated_at,
            role_codes=roles,
        )

    async def get_user_vo(self, raw_id: object) -> UserVO:
        return await self.to_user_vo(await self.find_by_id_or_throw(raw_id))

    async def get_user_role_codes(self, raw_id: object) -> list[str]:
        await self.find_by_id_or_throw(raw_id)
        return await self.store.role_codes(raw_id)

    async def create_user(self, command: CreateUserCommand) -> str:
        if await self.find_by_username(command.username) is not None:
            raise IdentityConflict("用户名已存在")
        user_id = self.ids.next_id()
        encoded = await self.passwords.hash(cast(str, command.password), 10)
        await self.store.save_new_user(
            NewUserValues(
                id=user_id,
                username=command.username,
                password=encoded,
                email=_nullish(command.email, None),
                real_name=_nullish(command.real_name, None),
                avatar=_nullish(command.avatar, None),
                status=_nullish(command.status, 1),
                email_verified=1,
            )
        )
        codes = command.role_codes
        length = (
            len(codes)
            if isinstance(codes, list | str)
            else js_property(codes, "length")
            if codes is not None and codes is not UNDEFINED
            else UNDEFINED
        )
        await self.replace_roles(user_id, codes if js_truthy(length) else ["ROLE_USER"])
        return user_id

    async def update_user(self, raw_id: object, command: UpdateUserCommand) -> UserVO:
        user = await self.find_by_id_or_throw(raw_id)
        changed = replace(
            user,
            **{
                key: getattr(command, key)
                for key in ("email", "real_name", "avatar", "status")
                if getattr(command, key) is not UNDEFINED
            },
        )
        return await self.to_user_vo(await self.store.save_user(changed))

    async def update_profile(self, raw_id: object, command: UpdateProfileCommand) -> UserVO:
        user = await self.find_by_id_or_throw(raw_id)
        changed = replace(
            user,
            **{
                key: getattr(command, key)
                for key in ("email", "real_name", "avatar")
                if getattr(command, key) is not UNDEFINED
            },
        )
        return await self.to_user_vo(await self.store.save_user(changed))

    async def delete_user(self, raw_id: object) -> None:
        user = await self.find_by_id_or_throw(raw_id)
        await self.store.save_user(replace(user, deleted=True))

    async def page_users(self, query: UserQuery) -> UserPage:
        users, total = await self.store.query_users(query)
        items = await asyncio.gather(*(self.to_user_vo(user) for user in users))
        return UserPage(
            items=list(items),
            total=total,
            page=_nullish(query.page, 1),
            page_size=_nullish(query.page_size, 20),
        )

    async def replace_roles(self, raw_id: object, codes: object) -> object:
        await self.find_by_id_or_throw(raw_id)
        roles = await self.store.enabled_roles_by_codes(codes)
        length = len(codes) if isinstance(codes, list | str) else js_property(codes, "length")
        if len(roles) != length:
            found = {role.role_code for role in roles}
            if not isinstance(codes, list):
                raise TypeError("roleCodes.filter is not a function")
            missing = [code for code in codes if not isinstance(code, str) or code not in found]
            raise IdentityNotFound(
                "角色不存在: "
                + ", ".join(
                    "" if item is None or item is UNDEFINED else js_string(item) for item in missing
                )
            )
        await self.store.delete_user_links(raw_id)
        for role in roles:
            await self.store.save_new_link(
                NewLinkValues(id=self.ids.next_id(), user_id=raw_id, role_id=role.id)
            )
        return codes

    async def list_all_roles(self) -> list[RoleRecord]:
        return await self.store.list_enabled_roles()

    async def change_password(
        self, raw_id: object, old_password: object, new_password: object
    ) -> None:
        user = await self.find_by_id_or_throw(raw_id)
        if not await self.passwords.compare(cast(str, old_password), user.password):
            raise IdentityBadRequest("原密码错误")
        encoded = await self.passwords.hash(cast(str, new_password), 10)
        await self.store.save_user(replace(user, password=encoded))

    async def reset_password(self, raw_id: object, new_password: object) -> None:
        user = await self.find_by_id_or_throw(raw_id)
        encoded = await self.passwords.hash(cast(str, new_password), 10)
        await self.store.save_user(replace(user, password=encoded))

    async def reset_password_by_email(self, email: object, new_password: object) -> None:
        user = await self.find_by_email(email)
        if user is None:
            raise IdentityNotFound("该邮箱未注册")
        encoded = await self.passwords.hash(cast(str, new_password), 10)
        await self.store.save_user(replace(user, password=encoded))

    async def activate_email(self, raw_id: object) -> str:
        user = await self.find_by_id_or_throw(raw_id)
        if user.email_verified == 1:
            return "账户已激活，请直接登录"
        await self.store.save_user(replace(user, email_verified=1, status=1))
        return "账户激活成功，请登录"

    async def get_user_statistics(self, raw_id: object) -> UserStatistics:
        await self.find_by_id_or_throw(raw_id)
        count = await self.store.count_authored_documents(raw_id)
        raw = await self.store.sum_authored_document_metrics(raw_id)
        raw = {} if raw is None else raw
        return UserStatistics(
            document_count=count,
            view_count=javascript_number(_nullish(raw.get("viewCount"), 0)),
            like_count=javascript_number(_nullish(raw.get("likeCount"), 0)),
            comment_count=javascript_number(_nullish(raw.get("commentCount"), 0)),
        )

    async def assign_role(self, user_id: object, role_code: object) -> None:
        role = await self.store.find_role_by_code(role_code)
        if role is None:
            raise IdentityNotFound(f"角色 {js_string(role_code)} 不存在")
        if await self.store.find_user_role(user_id, role.id) is not None:
            return
        await self.store.save_new_link(
            NewLinkValues(id=self.ids.next_id(), user_id=user_id, role_id=role.id)
        )

    async def touch_last_login(self, raw_id: object) -> None:
        await self.store.touch_last_login(raw_id, self.clock.now())

    async def get_user_ids_by_role_code(self, code: object) -> list[str]:
        return await self.store.user_ids_by_role_code(code)


def _nullish(value: object, default: object) -> object:
    return default if value is None or value is UNDEFINED else value
