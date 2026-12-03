"""Fixed Nest/class-transformer/class-validator DTO and validator.js rules.

Derived from validator.js lib/isEmail.js, isFQDN.js, isByteLength.js and isLength.js.
Copyright (c) 2018 Chris O'Hara <cohara87@gmail.com>; MIT (see third-party notices).
DTO traversal follows Nest 11.1.28 ValidationPipe (Kamil Mysliwiec, MIT),
class-transformer 0.5.1 and class-validator 0.15.1 (TypeStack, MIT).
Only options/decorators used by the fixed v7/v8/v9 controllers are exposed.
"""

import math
import re

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.text import JS_WHITESPACE
from knowledge_hub.modules.documents.schemas import (
    LegacyValidationError,
    javascript_number,
    object_fields,
)

_DTO_FIELDS = {
    "LoginDto": ("username", "password"),
    "RegisterDto": ("username", "password", "email", "realName"),
    "RefreshTokenDto": ("refreshToken",),
    "CreateUserDto": ("username", "password", "email", "realName", "avatar", "status", "roleCodes"),
    "UpdateUserDto": ("email", "realName", "avatar", "status"),
    "UpdateProfileDto": ("email", "realName", "avatar"),
    "QueryUserDto": ("keyword", "roleCode", "status", "page", "pageSize"),
    "AssignRolesDto": ("roleCodes",),
    "ChangePasswordDto": ("oldPassword", "newPassword"),
    "ResetPasswordDto": ("newPassword",),
    "CreateRoleDto": ("roleName", "roleCode", "description"),
    "UpdateRoleDto": ("roleName", "description", "status"),
    "SendResetCodeDto": ("email",),
    "ResetPasswordByEmailDto": ("email", "code", "newPassword"),
    "CreatePermissionDto": (
        "permissionName",
        "permissionCode",
        "permissionType",
        "parentId",
        "menuUrl",
        "apiUrl",
        "method",
        "icon",
        "sort",
        "status",
    ),
    "UpdatePermissionDto": (
        "permissionName",
        "permissionCode",
        "permissionType",
        "parentId",
        "menuUrl",
        "apiUrl",
        "method",
        "icon",
        "sort",
        "status",
    ),
    "QueryPermissionDto": ("keyword", "page", "pageSize"),
    "AssignPermissionIdsDto": ("permissionIds",),
    "CreateTeamDto": (
        "teamName",
        "teamCode",
        "description",
        "leaderId",
        "parentId",
        "sort",
        "status",
    ),
    "UpdateTeamDto": (
        "teamName",
        "teamCode",
        "description",
        "leaderId",
        "parentId",
        "sort",
        "status",
    ),
    "QueryTeamDto": ("keyword", "status", "page", "pageSize"),
}
_REQUIRED_FIELDS = {
    "LoginDto": ("username", "password"),
    "RegisterDto": ("username", "password"),
    "RefreshTokenDto": ("refreshToken",),
    "CreateUserDto": ("username", "password"),
    "AssignRolesDto": ("roleCodes",),
    "ChangePasswordDto": ("oldPassword", "newPassword"),
    "ResetPasswordDto": ("newPassword",),
    "CreateRoleDto": ("roleName", "roleCode"),
    "SendResetCodeDto": ("email",),
    "ResetPasswordByEmailDto": ("email", "code", "newPassword"),
    "CreatePermissionDto": ("permissionName", "permissionCode", "permissionType"),
    "AssignPermissionIdsDto": ("permissionIds",),
    "CreateTeamDto": ("teamName",),
}
_NUMERIC_FIELDS = {
    "QueryUserDto": ("status", "page", "pageSize"),
    "CreatePermissionDto": ("permissionType", "sort", "status"),
    "UpdatePermissionDto": ("permissionType", "sort", "status"),
    "QueryPermissionDto": ("page", "pageSize"),
    "CreateTeamDto": ("sort", "status"),
    "UpdateTeamDto": ("sort", "status"),
    "QueryTeamDto": ("status", "page", "pageSize"),
}


def _plain_value(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: _plain_value(item)
            for key, item in object_fields(value).items()
            if key != "prototype"
        }
    if isinstance(value, list):
        return [_plain_value(item) for item in value]
    return value


def _number_field(value: object) -> object:
    """class-transformer Number metadata maps arrays before its scalar Number branch."""
    if value is None or value is UNDEFINED:
        return value
    if isinstance(value, list):
        return [_number_field(item) for item in value]
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int | float):
        return value
    return javascript_number(value)


def _integer(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
        and float(value).is_integer()
    )


def _numeric_messages(field: str, value: object) -> list[str]:
    number = (
        float(value) if isinstance(value, int | float) and not isinstance(value, bool) else math.nan
    )
    result = []
    if field == "pageSize" and not number <= 100:
        result.append("pageSize must not be greater than 100")
    if field != "status" and not number >= 1:
        result.append(f"{field} must not be less than 1")
    if not _integer(value):
        result.append(f"{field} must be an integer number")
    return result


def _role_array_messages(dto: str, value: object) -> list[str]:
    result = []
    strings = (
        all(isinstance(item, str) for item in value)
        if isinstance(value, list)
        else isinstance(value, str)
    )
    if not strings:
        result.append("each value in roleCodes must be a string")
    if dto == "AssignRolesDto" and (not isinstance(value, list) or not value):
        result.append("roleCodes should not be empty")
    if not isinstance(value, list):
        result.append("roleCodes must be an array")
    return result


def _dto_field_messages(dto: str, field: str, value: object) -> list[str]:
    if (value is None or value is UNDEFINED) and field not in _REQUIRED_FIELDS.get(dto, ()):
        return []
    if field == "roleCodes":
        return _role_array_messages(dto, value)
    if field == "permissionIds":
        strings = (
            all(isinstance(item, str) for item in value)
            if isinstance(value, list)
            else isinstance(value, str)
        )
        return ([] if strings else ["each value in permissionIds must be a string"]) + (
            [] if isinstance(value, list) else ["permissionIds must be an array"]
        )
    if field in _NUMERIC_FIELDS.get(dto, ()):
        if field in ("page", "pageSize"):
            return _numeric_messages(field, value)
        return [] if _integer(value) else [f"{field} must be an integer number"]
    if field == "status":
        return (
            []
            if dto == "UpdateRoleDto" or _integer(value)
            else ["status must be an integer number"]
        )
    if field == "email":
        return [] if email_address(value) else ["email must be an email"]
    result = []
    if field in ("password", "newPassword") and dto != "LoginDto" and not minimum_length(value, 6):
        result.append(f"{field} must be longer than or equal to 6 characters")
    if not isinstance(value, str):
        result.append(f"{field} must be a string")
    return result


def transform_identity_dto(dto: str, value: object) -> object:
    """The fixed decorators/pipe, retaining direct root shapes and own undefined fields."""
    fields = _DTO_FIELDS[dto]
    data: dict[str, object] = dict.fromkeys(fields, UNDEFINED)
    if dto in ("QueryUserDto", "QueryPermissionDto", "QueryTeamDto"):
        data.update({"page": 1, "pageSize": 20})
    if isinstance(value, list) and "sort" in fields:
        # ValidationPipe retains the array: class-validator sees Array.prototype.sort.
        data["sort"] = value.sort
    given = object_fields(_plain_value(value))
    for field, item in given.items():
        data[field] = (
            _number_field(item) if field in _NUMERIC_FIELDS.get(dto, ()) else _plain_value(item)
        )
    messages = [f"property {key} should not exist" for key in given if key not in fields]
    for field in fields:
        messages.extend(_dto_field_messages(dto, field, data[field]))
    if messages:
        raise LegacyValidationError(messages)
    if isinstance(value, str | int | float | bool | list):
        return _plain_value(value)
    return data


def identity_dto_fields(dto: str, value: object) -> dict[str, object]:
    transformed = transform_identity_dto(dto, value)
    return {key: item for key, item in object_fields(transformed).items() if item is not UNDEFINED}


_FLAGS = re.IGNORECASE | re.ASCII
_SPACE = re.escape(JS_WHITESPACE)
_TLD = re.compile(
    r"(?:[a-z\u00a1-\u00a8\u00aa-\ud7ff\uf900-\ufdcf\ufdf0-\uffef]{2,}|xn[a-z0-9-]{2,})", _FLAGS
)
_DOMAIN_PART = re.compile(r"[a-z_\u00a1-\uffff0-9-]+", _FLAGS)
_USER_PART = re.compile(
    r"[a-z\d!#$%&'*+\-/=?^_`{|}~\u00a1-\ud7ff\uf900-\ufdcf\ufdf0-\uffef]+", _FLAGS
)
_QUOTED_USER = re.compile(
    rf"(?:[{_SPACE}\x01-\x08\x0b\x0c\x0e-\x1f\x7f\x21\x23-\x5b\x5d-\x7e\u00a0-\ud7ff\uf900-\ufdcf\ufdf0-\uffef]"
    r"|\\[\x01-\x09\x0b\x0c\x0d-\x7f\u00a0-\ud7ff\uf900-\ufdcf\ufdf0-\uffef])*",
    _FLAGS,
)


def _units(value: str) -> str:
    encoded = value.encode("utf-16-le", errors="surrogatepass")
    return "".join(
        chr(int.from_bytes(encoded[index : index + 2], "little"))
        for index in range(0, len(encoded), 2)
    )


def minimum_length(value: object, minimum: int) -> bool:
    if not isinstance(value, str):
        return False
    units = _units(value)
    presentation = len(re.findall(r"[^\ufe0f\ufe0e][\ufe0f\ufe0e]", units))
    pairs = len(re.findall(r"[\ud800-\udbff][\udc00-\udfff]", units))
    return len(units) - presentation - pairs >= minimum


def _valid_domain(value: str) -> bool:
    parts = value.split(".")
    if len(parts) < 2 or _TLD.fullmatch(parts[-1]) is None:
        return False
    if any(character in JS_WHITESPACE for character in parts[-1]):
        return False
    for part in parts:
        if len(part) > 63 or _DOMAIN_PART.fullmatch(part) is None:
            return False
        if (
            re.search(r"[\uff01-\uff5e]", part)
            or part.startswith("-")
            or part.endswith("-")
            or "_" in part
        ):
            return False
    return True


def email_address(value: object) -> bool:
    if not isinstance(value, str):
        return False
    units = _units(value)
    if len(units) > 254:
        return False
    parts = value.split("@")
    domain = parts.pop()
    user = "@".join(parts)
    # encodeURI in the source rejects unpaired surrogates; do not silently replace them.
    if len(user.encode("utf-8")) > 64 or len(domain.encode("utf-8")) > 254:
        return False
    if not _valid_domain(_units(domain)):
        return False
    user_units = _units(user)
    if user_units.startswith('"') and user_units.endswith('"'):
        return _QUOTED_USER.fullmatch(user_units[1:-1]) is not None
    return all(_USER_PART.fullmatch(part) is not None for part in user_units.split("."))
