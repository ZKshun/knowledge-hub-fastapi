"""The eleven original user operations, preserving source registration order."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request

from knowledge_hub.modules.documents.schemas import ErrorResponse
from knowledge_hub.modules.documents.transport import document_path_parameter
from knowledge_hub.modules.identity.guards import (
    IdentityRoute,
    IdentityServices,
    current_user,
    get_identity_services,
    permissions,
    roles,
)
from knowledge_hub.modules.identity.permission_schemas import (
    AssignPermissionIdsRequest,
    assignment_command,
)
from knowledge_hub.modules.identity.schemas import MessageResponse, request_body
from knowledge_hub.modules.identity.user_schemas import (
    AssignRolesRequest,
    ChangePasswordRequest,
    CreateUserRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    UpdateUserRequest,
    UserPageResponse,
    UserQueryRequest,
    UserResponse,
    UserRolesResponse,
    UserStatisticsResponse,
    create_user_command,
    statistics_response,
    update_profile_command,
    update_user_command,
    user_page_response,
    user_query,
    user_response,
)

Services = Annotated[IdentityServices, Depends(get_identity_services)]
router = APIRouter(
    prefix="/users",
    tags=["users"],
    route_class=IdentityRoute,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 500)},
)


def _id(request: Request, value: str) -> str:
    return document_path_parameter(request.scope, "identity_id", value)


@router.put("/me")
async def update_me(
    request: Request,
    services: Services,
    payload: Annotated[UpdateProfileRequest | None, Body()] = None,
) -> UserResponse:
    command = update_profile_command(request_body(payload, UpdateProfileRequest))
    return user_response(
        await services.users.update_profile(current_user(request).user_id, command)
    )


@router.get("/me/stats")
@router.head("/me/stats", include_in_schema=False)
async def my_stats(request: Request, services: Services) -> UserStatisticsResponse:
    return statistics_response(
        await services.users.get_user_statistics(current_user(request).user_id)
    )


@router.put("/password/change")
async def change_password(
    request: Request,
    services: Services,
    payload: Annotated[ChangePasswordRequest | None, Body()] = None,
) -> MessageResponse:
    body = request_body(payload, ChangePasswordRequest)
    await services.users.change_password(
        current_user(request).user_id, body.old_password, body.new_password
    )
    return MessageResponse(message="密码修改成功")


@router.get("/page")
@router.head("/page", include_in_schema=False)
@roles("ROLE_ADMIN")
async def page_users(request: Request, services: Services) -> UserPageResponse:
    raw: dict[str, object] = {}
    for key in request.query_params:
        values = request.query_params.getlist(key)
        raw[key] = values[0] if len(values) == 1 else values
    query = user_query(UserQueryRequest.model_validate(raw))
    return user_page_response(await services.users.page_users(query))


@router.get("/{user_id}")
@router.head("/{user_id}", include_in_schema=False)
@roles("ROLE_ADMIN")
async def get_user(user_id: str, request: Request, services: Services) -> UserResponse:
    return user_response(await services.users.get_user_vo(_id(request, user_id)))


@router.post("", status_code=201)
@roles("ROLE_ADMIN")
async def create_user(
    services: Services, payload: Annotated[CreateUserRequest | None, Body()] = None
) -> UserResponse:
    user_id = await services.users.create_user(
        create_user_command(request_body(payload, CreateUserRequest))
    )
    return user_response(await services.users.get_user_vo(user_id))


@router.put("/{user_id}")
@roles("ROLE_ADMIN")
async def update_user(
    user_id: str,
    request: Request,
    services: Services,
    payload: Annotated[UpdateUserRequest | None, Body()] = None,
) -> UserResponse:
    command = update_user_command(request_body(payload, UpdateUserRequest))
    return user_response(await services.users.update_user(_id(request, user_id), command))


@router.delete("/{user_id}")
@roles("ROLE_ADMIN")
async def delete_user(user_id: str, request: Request, services: Services) -> MessageResponse:
    await services.users.delete_user(_id(request, user_id))
    return MessageResponse(message="删除成功")


@router.put("/{user_id}/password/reset")
@roles("ROLE_ADMIN")
async def reset_password(
    user_id: str,
    request: Request,
    services: Services,
    payload: Annotated[ResetPasswordRequest | None, Body()] = None,
) -> MessageResponse:
    body = request_body(payload, ResetPasswordRequest)
    await services.users.reset_password(_id(request, user_id), body.new_password)
    return MessageResponse(message="密码重置成功")


@router.get("/{user_id}/roles")
@router.head("/{user_id}/roles", include_in_schema=False)
@roles("ROLE_ADMIN")
async def get_user_roles(user_id: str, request: Request, services: Services) -> UserRolesResponse:
    value = _id(request, user_id)
    return UserRolesResponse(
        user_id=value, role_codes=await services.users.get_user_role_codes(value)
    )


@router.put("/{user_id}/roles")
@roles("ROLE_ADMIN")
@permissions("system:user")
async def assign_roles(
    user_id: str,
    request: Request,
    services: Services,
    payload: Annotated[AssignRolesRequest | None, Body()] = None,
) -> UserRolesResponse:
    value = _id(request, user_id)
    body = request_body(payload, AssignRolesRequest)
    return UserRolesResponse(
        user_id=value, role_codes=await services.users.replace_roles(value, body.role_codes)
    )


@router.get("/{user_id}/permissions")
@router.head("/{user_id}/permissions", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:user")
async def get_user_permissions(
    user_id: str, request: Request, services: Services
) -> dict[str, object]:
    value = _id(request, user_id)
    await services.users.find_by_id_or_throw(value)
    codes = await services.permissions.get_user_permission_codes(value)
    direct = await services.permissions.get_user_direct_permission_ids(value)
    return {"userId": value, "permissionCodes": codes, "directPermissionIds": direct}


@router.put("/{user_id}/permissions")
@roles("ROLE_ADMIN")
@permissions("system:user")
async def assign_user_permissions(
    user_id: str,
    request: Request,
    services: Services,
    payload: Annotated[AssignPermissionIdsRequest | None, Body()] = None,
) -> dict[str, object]:
    value = _id(request, user_id)
    command = assignment_command(request_body(payload, AssignPermissionIdsRequest))
    await services.users.find_by_id_or_throw(value)
    return {
        "userId": value,
        "permissionIds": await services.permissions.assign_user_permissions(value, command),
    }
