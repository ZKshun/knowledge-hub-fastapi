from typing import cast

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.js_values import js_property, js_string
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.security import JwtCodec, PasswordCodec, access_expires_seconds
from knowledge_hub.modules.identity.errors import (
    IdentityConflict,
    IdentityNotFound,
    IdentityUnauthorized,
)
from knowledge_hub.modules.identity.models import (
    AuthUser,
    IdentityStore,
    LoginResult,
    NewLinkValues,
    NewUserValues,
    RegisterCommand,
    RegisteredUser,
    RegistrationResult,
    UserRecord,
)


class UserService:
    def __init__(
        self, *, store: IdentityStore, passwords: PasswordCodec, ids: IdGenerator, clock: Clock
    ) -> None:
        self.store = store
        self.passwords = passwords
        self.ids = ids
        self.clock = clock

    async def find_by_username(self, username: object) -> UserRecord | None:
        return await self.store.find_user_by_username(username)

    async def find_by_id_or_throw(self, raw_id: object) -> UserRecord:
        user = await self.store.find_user_by_id(raw_id)
        if user is None:
            raise IdentityNotFound("用户不存在")
        return user

    @staticmethod
    def to_auth_user(user: UserRecord, roles: list[str]) -> AuthUser:
        return AuthUser(
            user_id=user.id,
            username=user.username,
            real_name=user.real_name,
            email=user.email,
            avatar=user.avatar,
            roles=roles,
        )

    async def build_auth_user(self, raw_id: object) -> AuthUser:
        user = await self.find_by_id_or_throw(raw_id)
        if user.status != 1:
            raise IdentityUnauthorized("账户已禁用")
        roles = await self.store.role_codes(raw_id)
        return self.to_auth_user(user, roles)

    async def validate_credentials(self, username: object, password: object) -> AuthUser:
        user = await self.find_by_username(username)
        if user is None:
            raise IdentityUnauthorized("用户名或密码错误")
        if user.status != 1:
            raise IdentityUnauthorized("账户已禁用")
        if not await self.passwords.compare(cast(str, password), user.password):
            raise IdentityUnauthorized("用户名或密码错误")
        roles = await self.store.role_codes(user.id)
        return self.to_auth_user(user, roles)

    async def register(self, command: RegisterCommand) -> RegisteredUser:
        if await self.find_by_username(command.username) is not None:
            raise IdentityConflict("用户名已存在")
        user_id = self.ids.next_id()
        encoded = await self.passwords.hash(cast(str, command.password), 10)
        await self.store.save_new_user(
            NewUserValues(
                id=user_id,
                username=command.username,
                password=encoded,
                email=None if command.email is UNDEFINED else command.email,
                real_name=None if command.real_name is UNDEFINED else command.real_name,
                status=1,
            )
        )
        await self.assign_role(user_id, "ROLE_USER")
        return RegisteredUser(user_id=user_id)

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


class AuthService:
    def __init__(
        self,
        *,
        users: UserService,
        tokens: JwtCodec,
        access_expires: object,
        refresh_expires: object,
    ) -> None:
        self.users = users
        self.tokens = tokens
        self.access_expires = access_expires
        self.refresh_expires = refresh_expires

    async def login(self, username: object, password: object) -> LoginResult:
        user = await self.users.validate_credentials(username, password)
        await self.users.touch_last_login(user.user_id)
        return self._build_login_result(user)

    async def register(self, command: RegisterCommand) -> RegistrationResult:
        result = await self.users.register(command)
        return RegistrationResult(user_id=result.user_id, message="注册成功，请登录")

    async def refresh(self, refresh_token: object) -> LoginResult:
        try:
            payload = self.tokens.verify(refresh_token)
        except Exception:
            raise IdentityUnauthorized("refresh token 无效或已过期") from None
        if js_property(payload, "type") != "refresh":
            raise IdentityUnauthorized("无效的 refresh token")
        user = await self.users.build_auth_user(js_property(payload, "sub"))
        return self._build_login_result(user)

    async def get_me(self, raw_id: object) -> AuthUser:
        return await self.users.build_auth_user(raw_id)

    async def build_auth_user(self, raw_id: object) -> AuthUser:
        return await self.users.build_auth_user(raw_id)

    async def get_reviewer_ids(self) -> list[str]:
        return await self.users.get_user_ids_by_role_code("ROLE_REVIEWER")

    def _build_login_result(self, user: AuthUser) -> LoginResult:
        access = self.tokens.sign(
            {"sub": user.user_id, "username": user.username, "type": "access"},
            expires_in=self.access_expires,
        )
        refresh = self.tokens.sign(
            {"sub": user.user_id, "username": user.username, "type": "refresh"},
            expires_in=self.refresh_expires,
        )
        return LoginResult(
            access_token=access,
            refresh_token=refresh,
            token_type="Bearer",
            expires_in=access_expires_seconds(self.access_expires),
            user_info=user,
        )
