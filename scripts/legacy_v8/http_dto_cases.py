"""Finite synthetic DTO inputs; expected outcomes come only from fixed Nest v8."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DtoSpec:
    name: str
    module: str
    method: str
    path: str
    actor: str | None
    base: dict[str, object]
    fields: tuple[str, ...]
    query: bool = False


def specifications() -> tuple[DtoSpec, ...]:
    user = "/users/900000000000000101"
    return (
        DtoSpec(
            "LoginDto",
            "auth/dto/auth.dto",
            "POST",
            "/auth/login",
            None,
            {"username": "v8-dto-missing", "password": "synthetic-pass-8"},
            ("username", "password"),
        ),
        DtoSpec(
            "RegisterDto",
            "auth/dto/auth.dto",
            "POST",
            "/auth/register",
            None,
            {"username": "v8-dto-register", "password": "synthetic-pass-8"},
            ("username", "password", "email", "realName"),
        ),
        DtoSpec(
            "RefreshTokenDto",
            "auth/dto/auth.dto",
            "POST",
            "/auth/refresh",
            None,
            {"refreshToken": "synthetic.invalid"},
            ("refreshToken",),
        ),
        DtoSpec(
            "CreateUserDto",
            "user/dto/create-user.dto",
            "POST",
            "/users",
            "admin",
            {"username": "v8-dto-create", "password": "synthetic-pass-8"},
            ("username", "password", "email", "realName", "avatar", "status", "roleCodes"),
        ),
        DtoSpec(
            "UpdateUserDto",
            "user/dto/update-user.dto",
            "PUT",
            user,
            "admin",
            {},
            ("email", "realName", "avatar", "status"),
        ),
        DtoSpec(
            "UpdateProfileDto",
            "user/dto/profile.dto",
            "PUT",
            "/users/me",
            "user",
            {},
            ("email", "realName", "avatar"),
        ),
        DtoSpec(
            "QueryUserDto",
            "user/dto/query-user.dto",
            "GET",
            "/users/page",
            "admin",
            {},
            ("keyword", "roleCode", "status", "page", "pageSize"),
            True,
        ),
        DtoSpec(
            "AssignRolesDto",
            "user/dto/assign-roles.dto",
            "PUT",
            user + "/roles",
            "admin",
            {"roleCodes": ["ROLE_USER"]},
            ("roleCodes",),
        ),
        DtoSpec(
            "ChangePasswordDto",
            "user/dto/password.dto",
            "PUT",
            "/users/password/change",
            "user",
            {"oldPassword": "deliberately-wrong", "newPassword": "new-pass-8"},
            ("oldPassword", "newPassword"),
        ),
        DtoSpec(
            "ResetPasswordDto",
            "user/dto/password.dto",
            "PUT",
            user + "/password/reset",
            "admin",
            {"newPassword": "new-pass-8"},
            ("newPassword",),
        ),
        DtoSpec(
            "CreateRoleDto",
            "user/dto/extra.dto",
            "POST",
            "/roles",
            "admin",
            {"roleName": "Synthetic DTO", "roleCode": "ROLE_V8_DTO"},
            ("roleName", "roleCode", "description"),
        ),
        DtoSpec(
            "UpdateRoleDto",
            "user/dto/extra.dto",
            "PUT",
            "/roles/900000000000000101",
            "admin",
            {},
            ("roleName", "description", "status"),
        ),
        DtoSpec(
            "SendResetCodeDto",
            "user/dto/extra.dto",
            "POST",
            "/auth/password/reset/send-code",
            None,
            {"email": "missing-v8@example.invalid"},
            ("email",),
        ),
        DtoSpec(
            "ResetPasswordByEmailDto",
            "user/dto/extra.dto",
            "POST",
            "/auth/password/reset",
            None,
            {"email": "missing-v8@example.invalid", "code": "123456", "newPassword": "new-pass-8"},
            ("email", "code", "newPassword"),
        ),
    )


def inputs() -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    roots: tuple[object, ...] = (None, 0, False, [], ["x"], "", {}, {"unknown": 1})
    values: tuple[object, ...] = (None, "", " ", "1", 1, 1.5, False, [], ["ROLE_USER"], {})
    for spec in specifications():
        common = {
            "dto": spec.name,
            "module": spec.module,
            "type": "query" if spec.query else "body",
        }
        result.append(common | {"name": spec.name + "-undefined", "undefined": True})
        for i, value in enumerate(roots):
            result.append(common | {"name": f"{spec.name}-root-{i}", "value": value})
        for field in spec.fields:
            result.append(
                common
                | {
                    "name": f"{spec.name}-{field}-missing",
                    "value": {k: v for k, v in spec.base.items() if k != field},
                }
            )
            for i, value in enumerate(values):
                result.append(
                    common
                    | {"name": f"{spec.name}-{field}-{i}", "value": spec.base | {field: value}}
                )
        result.append(
            common
            | {
                "name": spec.name + "-mixed-errors",
                "value": dict.fromkeys(spec.fields, {}) | {"unknown": 1},
            }
        )
        for special in ("constructor", "__proto__", "prototype"):
            result.append(
                common
                | {"name": spec.name + "-" + special, "value": spec.base | {special: {"x": 1}}}
            )
    for value in ("abcde", "abcdef", "😀😀😀", "😀😀😀😀😀😀", "e\u0301e\u0301e\u0301"):
        result.append(
            {
                "dto": "ResetPasswordDto",
                "module": "user/dto/password.dto",
                "type": "body",
                "name": "password-unicode-" + value,
                "value": {"newPassword": value},
            }
        )
    for value in ([], ["ROLE_USER", "ROLE_USER"], [None], [1], [["ROLE_USER"]]):
        result.append(
            {
                "dto": "AssignRolesDto",
                "module": "user/dto/assign-roles.dto",
                "type": "body",
                "name": "role-array-" + repr(value),
                "value": {"roleCodes": value},
            }
        )
    return result
