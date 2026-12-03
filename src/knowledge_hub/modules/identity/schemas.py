"""Original v7 identity HTTP DTO boundary."""

import json
import math
from dataclasses import asdict
from typing import ClassVar, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializationInfo,
    StrictStr,
    field_serializer,
    model_serializer,
    model_validator,
)
from pydantic.alias_generators import to_camel

from knowledge_hub.core.json_values import UNDEFINED, number_text
from knowledge_hub.modules.documents.schemas import WireModel
from knowledge_hub.modules.identity.models import (
    AuthUser,
    LoginResult,
    MessageResult,
    RegisterCommand,
    RegistrationResult,
)
from knowledge_hub.modules.identity.validation import identity_dto_fields


def validate_auth_body(dto: str, value: object) -> dict[str, object]:
    return identity_dto_fields(dto, value)


class IdentityRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, extra="forbid")
    dto_name: ClassVar[str]

    @model_validator(mode="before")
    @classmethod
    def validate_input(cls, value: object) -> dict[str, object]:
        return identity_dto_fields(cls.dto_name, value)


class SendResetCodeRequest(IdentityRequest):
    dto_name = "SendResetCodeDto"
    email: StrictStr


class ResetPasswordByEmailRequest(IdentityRequest):
    dto_name = "ResetPasswordByEmailDto"
    email: StrictStr
    code: StrictStr
    new_password: StrictStr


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
    permissions: list[str]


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
    email_verification_required: object = Field(default_factory=lambda: UNDEFINED)

    @model_serializer(mode="plain")
    def serialize_result(self, info: SerializationInfo) -> dict[str, object]:
        result: dict[str, object] = {
            "userId" if info.by_alias else "user_id": self.user_id,
            "message": self.message,
        }
        if self.email_verification_required is not UNDEFINED:
            key = "emailVerificationRequired" if info.by_alias else "email_verification_required"
            result[key] = self.email_verification_required
        return result


class MessageResponse(WireModel):
    message: str


def command_fields(request: BaseModel) -> dict[str, object]:
    return {field: getattr(request, field) for field in request.model_fields_set}


def request_body[T: BaseModel](value: T | None, model: type[T]) -> T:
    return model.model_validate({}) if value is None else value


def wire_number(value: object) -> object:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return json.loads(number_text(value)) if math.isfinite(value) else None
    return value


def register_command(request: RegisterRequest) -> RegisterCommand:
    return RegisterCommand(**command_fields(request))


def auth_user_response(user: AuthUser) -> AuthUserResponse:
    return AuthUserResponse.model_validate(asdict(user))


def login_response(result: LoginResult) -> LoginResponse:
    return LoginResponse.model_validate(asdict(result))


def registration_response(result: RegistrationResult) -> RegistrationResponse:
    # dataclasses.asdict would deepcopy the shared UNDEFINED sentinel.
    return RegistrationResponse(
        user_id=result.user_id,
        message=result.message,
        email_verification_required=result.email_verification_required,
    )


def message_response(result: MessageResult) -> MessageResponse:
    return MessageResponse(message=result.message)
