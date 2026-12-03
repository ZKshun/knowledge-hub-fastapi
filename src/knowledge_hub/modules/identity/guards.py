"""Original matched-route JWT, role and v9 permission guard order."""

import re
from collections.abc import Callable, Coroutine, Sequence
from dataclasses import dataclass
from typing import Any, cast

from fastapi import Request, Response
from fastapi.routing import APIRoute

from knowledge_hub.core.js_values import js_property
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.security import JwtCodec, js_truthy
from knowledge_hub.core.text import JS_WHITESPACE
from knowledge_hub.modules.identity.errors import IdentityForbidden, IdentityUnauthorized
from knowledge_hub.modules.identity.models import AuthUser
from knowledge_hub.modules.identity.permission_service import PermissionService
from knowledge_hub.modules.identity.role_service import RoleService
from knowledge_hub.modules.identity.service import AuthService
from knowledge_hub.modules.identity.user_service import UserService

_SPACE = re.escape(JS_WHITESPACE)
_AUTH_HEADER = re.compile(rf"([^{_SPACE}]+)[{_SPACE}]+([^{_SPACE}]+)")


@dataclass(frozen=True, slots=True)
class IdentityServices:
    auth: AuthService
    tokens: JwtCodec
    users: UserService
    roles: RoleService
    permissions: PermissionService


def get_identity_services(request: Request) -> IdentityServices:
    return cast(IdentityServices, request.app.state.identity_services)


def bearer_token(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    match = _AUTH_HEADER.search(value)
    return match[2] if match is not None and match[1].lower() == "bearer" else None


async def authenticate_request(request: Request) -> AuthUser:
    token = bearer_token(request.headers.get("authorization"))
    if token is None:
        raise IdentityUnauthorized("未登录或 token 已失效")
    services = get_identity_services(request)
    try:
        payload = services.tokens.verify(token)
    except Exception as error:
        # Passport receives JWT verifier errors as `info`, discarded by handleRequest.
        raise IdentityUnauthorized("未登录或 token 已失效") from error
    if js_property(payload, "type") != "access":
        raise IdentityUnauthorized("无效的 access token")
    return await services.auth.build_auth_user(js_property(payload, "sub"))


def _user_field(user: object, name: str) -> object:
    return getattr(user, name) if isinstance(user, AuthUser) else js_property(user, name)


def require_any_role(user: object, roles: Sequence[str]) -> None:
    if not roles:
        return
    owned = UNDEFINED if user is None or user is UNDEFINED else _user_field(user, "roles")
    if not isinstance(owned, list | str) or not owned or not any(role in owned for role in roles):
        raise IdentityForbidden("权限不足")


def require_any_permission(user: object, permissions: Sequence[str]) -> None:
    if not permissions:
        return
    if not js_truthy(user):
        raise IdentityForbidden("权限不足")
    user_roles = _user_field(user, "roles")
    if user_roles is None or user_roles is UNDEFINED:
        js_property(user_roles, "includes")
    if not isinstance(user_roles, list | str):
        raise TypeError("user.roles.includes is not a function")
    if "ROLE_ADMIN" in user_roles:
        return
    owned = _user_field(user, "permissions")
    if owned is None or owned is UNDEFINED:
        owned = []
    if not isinstance(owned, list | str):
        raise TypeError("object is not iterable (cannot read property Symbol(Symbol.iterator))")
    if isinstance(owned, str):
        owned = list(owned)  # Original Set(string) contains characters, not substrings.
    if not any(permission in owned for permission in permissions):
        raise IdentityForbidden("权限不足")


def current_user(request: Request) -> AuthUser:
    return cast(AuthUser, request.state.auth_user)


def public[**P, R](endpoint: Callable[P, R]) -> Callable[P, R]:
    endpoint.identity_public = True  # type: ignore[attr-defined]
    return endpoint


def roles[**P, R](*required: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    def mark(endpoint: Callable[P, R]) -> Callable[P, R]:
        endpoint.identity_roles = required  # type: ignore[attr-defined]
        return endpoint

    return mark


def permissions[**P, R](*required: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    def mark(endpoint: Callable[P, R]) -> Callable[P, R]:
        endpoint.identity_permissions = required  # type: ignore[attr-defined]
        return endpoint

    return mark


class IdentityRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()
        is_public = bool(getattr(self.endpoint, "identity_public", False))
        required = cast(tuple[str, ...], getattr(self.endpoint, "identity_roles", ()))
        required_permissions = cast(
            tuple[str, ...], getattr(self.endpoint, "identity_permissions", ())
        )

        async def guarded(request: Request) -> Response:
            actor: object = UNDEFINED
            if not is_public:
                actor = await authenticate_request(request)
                request.state.auth_user = actor
            require_any_role(actor, required)
            require_any_permission(actor, required_permissions)
            return await handler(request)

        return guarded
