"""The five original v7 authentication endpoints."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request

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
    RefreshRequest,
    RegisterRequest,
    RegistrationResponse,
    auth_user_response,
    login_response,
    register_command,
    registration_response,
)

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
