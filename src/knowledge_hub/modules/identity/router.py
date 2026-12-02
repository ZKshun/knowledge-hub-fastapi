"""The nine original authentication endpoints, including v8 email flows/logout."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.documents.schemas import ErrorResponse
from knowledge_hub.modules.identity.guards import (
    IdentityRoute,
    IdentityServices,
    current_user,
    get_identity_services,
    public,
    roles,
)
from knowledge_hub.modules.identity.schemas import (
    AuthUserResponse,
    LoginRequest,
    LoginResponse,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    RegistrationResponse,
    ResetPasswordByEmailRequest,
    SendResetCodeRequest,
    auth_user_response,
    login_response,
    message_response,
    register_command,
    registration_response,
    request_body,
)
from knowledge_hub.modules.identity.transport import primitive_query_string

Services = Annotated[IdentityServices, Depends(get_identity_services)]
router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    route_class=IdentityRoute,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 500)},
)


@router.post("/register", status_code=201)
@public
async def register(
    services: Services, payload: Annotated[RegisterRequest | None, Body()] = None
) -> RegistrationResponse:
    command = register_command(
        payload if payload is not None else RegisterRequest.model_validate({})
    )
    return registration_response(await services.auth.register(command))


@router.post("/login", status_code=201)
@public
async def login(
    services: Services, payload: Annotated[LoginRequest | None, Body()] = None
) -> LoginResponse:
    body = payload if payload is not None else LoginRequest.model_validate({})
    return login_response(await services.auth.login(body.username, body.password))


@router.post("/refresh", status_code=201)
@public
async def refresh(
    services: Services, payload: Annotated[RefreshRequest | None, Body()] = None
) -> LoginResponse:
    body = payload if payload is not None else RefreshRequest.model_validate({})
    return login_response(await services.auth.refresh(body.refresh_token))


@router.get("/me")
@router.head("/me", include_in_schema=False)
async def me(request: Request, services: Services) -> AuthUserResponse:
    return auth_user_response(await services.auth.get_me(current_user(request).user_id))


@router.get("/reviewer-ids")
@router.head("/reviewer-ids", include_in_schema=False)
@roles("ROLE_ADMIN", "ROLE_REVIEWER")
async def reviewer_ids(services: Services) -> list[str]:
    return await services.auth.get_reviewer_ids()


@router.get("/verify-email")
@router.head("/verify-email", include_in_schema=False)
@public
async def verify_email(request: Request, services: Services) -> MessageResponse:
    values = request.query_params.getlist("token")
    raw: object = UNDEFINED if not values else values[0] if len(values) == 1 else values
    return message_response(await services.auth.verify_email(primitive_query_string(raw)))


@router.post("/password/reset/send-code", status_code=201)
@public
async def send_reset_code(
    services: Services, payload: Annotated[SendResetCodeRequest | None, Body()] = None
) -> MessageResponse:
    body = request_body(payload, SendResetCodeRequest)
    return message_response(await services.auth.send_reset_code(body.email))


@router.post("/password/reset", status_code=201)
@public
async def reset_password_by_email(
    services: Services, payload: Annotated[ResetPasswordByEmailRequest | None, Body()] = None
) -> MessageResponse:
    body = request_body(payload, ResetPasswordByEmailRequest)
    return message_response(
        await services.auth.reset_password_by_email(body.email, body.code, body.new_password)
    )


@router.post("/logout", status_code=201)
async def logout() -> MessageResponse:
    return MessageResponse(message="已退出登录")
