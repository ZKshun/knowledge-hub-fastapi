import math
from collections.abc import Callable

from knowledge_hub.core.js_values import js_property
from knowledge_hub.core.security import JwtCodec, access_expires_seconds, js_truthy
from knowledge_hub.modules.identity.errors import (
    IdentityBadRequest,
    IdentityNotFound,
    IdentityUnauthorized,
)
from knowledge_hub.modules.identity.models import (
    AuthUser,
    LoginResult,
    MessageResult,
    RegisterCommand,
    RegistrationResult,
)
from knowledge_hub.modules.identity.password_reset import (
    RESET_CODE_COOLDOWN_SECONDS,
    RESET_CODE_TTL_SECONDS,
)
from knowledge_hub.modules.identity.user_service import UserService as UserService
from knowledge_hub.modules.identity.verification_ports import (
    ActivationTokens,
    IdentityEmail,
    ResetCodes,
)


class AuthService:
    def __init__(
        self,
        *,
        users: UserService,
        tokens: JwtCodec,
        access_expires: object,
        refresh_expires: object,
        email: IdentityEmail,
        activation: ActivationTokens,
        reset_codes: ResetCodes,
        require_email_verification: bool,
        random: Callable[[], float],
    ) -> None:
        self.users = users
        self.tokens = tokens
        self.access_expires = access_expires
        self.refresh_expires = refresh_expires
        self.email = email
        self.activation = activation
        self.reset_codes = reset_codes
        self.require_email_verification = require_email_verification
        self.random = random

    async def login(self, username: object, password: object) -> LoginResult:
        user = await self.users.validate_credentials(username, password)
        await self.users.touch_last_login(user.user_id)
        return self._build_login_result(user)

    async def register(self, command: RegisterCommand) -> RegistrationResult:
        result = await self.users.register(
            command, require_email_verification=self.require_email_verification
        )
        if js_truthy(result.email_verification_required) and js_truthy(command.email):
            token = await self.activation.create_token(result.user_id)
            try:
                await self.email.send_activation_email(command.email, command.username, token)
            except Exception:
                await self.activation.delete_by_token(token)
                raise IdentityBadRequest("激活邮件发送失败，请稍后再试") from None
            return RegistrationResult(
                user_id=result.user_id,
                message="注册成功，请查收邮件激活账户",
                email_verification_required=True,
            )
        return RegistrationResult(user_id=result.user_id, message="注册成功，请登录")

    async def verify_email(self, token: object) -> MessageResult:
        user_id = await self.activation.consume_token(token)
        if not js_truthy(user_id):
            raise IdentityBadRequest("激活链接无效或已过期")
        return MessageResult(message=await self.users.activate_email(user_id))

    async def send_reset_code(self, email: object) -> MessageResult:
        user = await self.users.find_by_email(email)
        if user is None:
            raise IdentityNotFound("该邮箱未注册")
        ttl = await self.reset_codes.get_ttl(email)
        if ttl > RESET_CODE_TTL_SECONDS - RESET_CODE_COOLDOWN_SECONDS:
            raise IdentityBadRequest("验证码已发送，请稍后再试")
        code = str(math.floor(100000 + self.random() * 900000))
        await self.reset_codes.set(email, code)
        try:
            await self.email.send_reset_code_email(email, user.username, code)
        except Exception:
            await self.reset_codes.delete(email)
            raise IdentityBadRequest("邮件发送失败，请稍后再试") from None
        return MessageResult(message="验证码已发送")

    async def reset_password_by_email(
        self, email: object, code: object, new_password: object
    ) -> MessageResult:
        if not await self.reset_codes.verify(email, code):
            raise IdentityBadRequest("验证码错误或已过期")
        await self.users.reset_password_by_email(email, new_password)
        await self.reset_codes.delete(email)
        return MessageResult(message="密码重置成功，请登录")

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
