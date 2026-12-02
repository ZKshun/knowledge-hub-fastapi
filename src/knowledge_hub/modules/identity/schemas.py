"""Original v7 identity HTTP DTO boundary."""

import json
import math
from dataclasses import asdict
from typing import cast

from pydantic import BaseModel, ConfigDict, StrictStr, field_serializer, model_validator
from pydantic.alias_generators import to_camel

from knowledge_hub.core.json_values import number_text
from knowledge_hub.modules.documents.schemas import LegacyValidationError, WireModel, object_fields
from knowledge_hub.modules.identity.models import (
    AuthUser,
    LoginResult,
    RegisterCommand,
    RegistrationResult,
)
from knowledge_hub.modules.identity.validation import email_address, minimum_length

_FIELDS = {
    "LoginDto": ("username", "password"),
    "RegisterDto": ("username", "password", "email", "realName"),
    "RefreshTokenDto": ("refreshToken",),
}


def validate_auth_body(dto: str, value: object) -> dict[str, object]:
    data = object_fields(value)
    fields = _FIELDS[dto]
    messages = [f"property {key} should not exist" for key in data if key not in fields]
    for field in fields:
        item = data.get(field)
        if field in ("email", "realName") and item is None:
            continue
        if dto == "RegisterDto" and field == "password" and not minimum_length(item, 6):
            messages.append("password must be longer than or equal to 6 characters")
        if field == "email":
            if not email_address(item):
                messages.append("email must be an email")
        elif not isinstance(item, str):
            messages.append(f"{field} must be a string")
    if messages:
        raise LegacyValidationError(messages)
    return data


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: StrictStr
    password: StrictStr

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_auth_body("LoginDto", value)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    username: StrictStr
    password: StrictStr
    email: StrictStr | None = None
    real_name: StrictStr | None = None

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_auth_body("RegisterDto", value)


class RefreshRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    refresh_token: StrictStr

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return validate_auth_body("RefreshTokenDto", value)


class AuthUserResponse(WireModel):
    user_id: str
    username: str
    real_name: str | None
    email: str | None
    avatar: str | None
    roles: list[str]


class LoginResponse(WireModel):
    access_token: str
    refresh_token: str
    token_type: str
    expires_in: int | float
    user_info: AuthUserResponse

    @field_serializer("expires_in", when_used="json")
    def serialize_expiry(self, value: int | float) -> int | float | None:
        if not math.isfinite(value):
            return None
        return cast(int | float, json.loads(number_text(value)))


class RegistrationResponse(WireModel):
    user_id: str
    message: str


def register_command(request: RegisterRequest) -> RegisterCommand:
    return RegisterCommand(
        username=request.username,
        password=request.password,
        email=request.email,
        real_name=request.real_name,
    )


def auth_user_response(user: AuthUser) -> AuthUserResponse:
    return AuthUserResponse.model_validate(asdict(user))


def login_response(result: LoginResult) -> LoginResponse:
    return LoginResponse.model_validate(asdict(result))


def registration_response(result: RegistrationResult) -> RegistrationResponse:
    return RegistrationResponse.model_validate(asdict(result))
