"""The five original administrator role operations."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request

from knowledge_hub.modules.documents.schemas import ErrorResponse
from knowledge_hub.modules.documents.transport import document_path_parameter
from knowledge_hub.modules.identity.guards import (
    IdentityRoute,
    IdentityServices,
    get_identity_services,
    permissions,
    roles,
)
from knowledge_hub.modules.identity.permission_schemas import (
    AssignPermissionIdsRequest,
    assignment_command,
)
from knowledge_hub.modules.identity.role_schemas import (
    CreateRoleRequest,
    RoleResponse,
    RoleSummaryResponse,
    UpdateRoleRequest,
    create_role_command,
    role_response,
    role_summary,
    update_role_command,
)
from knowledge_hub.modules.identity.schemas import MessageResponse, request_body

Services = Annotated[IdentityServices, Depends(get_identity_services)]
router = APIRouter(
    prefix="/roles",
    tags=["roles"],
    route_class=IdentityRoute,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 500)},
)


@router.get("/list")
@router.head("/list", include_in_schema=False)
@roles("ROLE_ADMIN")
async def list_roles(services: Services) -> list[RoleSummaryResponse]:
    return [role_summary(role) for role in await services.roles.list_all()]


@router.get("/{role_id}")
@router.head("/{role_id}", include_in_schema=False)
@roles("ROLE_ADMIN")
async def get_role(role_id: str, request: Request, services: Services) -> RoleResponse:
    value = document_path_parameter(request.scope, "identity_id", role_id)
    return role_response(await services.roles.get_by_id(value))


@router.post("", status_code=201)
@roles("ROLE_ADMIN")
async def create_role(
    services: Services, payload: Annotated[CreateRoleRequest | None, Body()] = None
) -> RoleSummaryResponse:
    command = create_role_command(request_body(payload, CreateRoleRequest))
    return role_summary(await services.roles.create(command))


@router.put("/{role_id}")
@roles("ROLE_ADMIN")
async def update_role(
    role_id: str,
    request: Request,
    services: Services,
    payload: Annotated[UpdateRoleRequest | None, Body()] = None,
) -> RoleResponse:
    value = document_path_parameter(request.scope, "identity_id", role_id)
    command = update_role_command(request_body(payload, UpdateRoleRequest))
    return role_response(await services.roles.update(value, command))


@router.delete("/{role_id}")
@roles("ROLE_ADMIN")
async def delete_role(role_id: str, request: Request, services: Services) -> MessageResponse:
    value = document_path_parameter(request.scope, "identity_id", role_id)
    await services.roles.delete(value)
    return MessageResponse(message="删除成功")


@router.get("/{role_id}/permissions")
@router.head("/{role_id}/permissions", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:role")
async def get_role_permissions(
    role_id: str, request: Request, services: Services
) -> dict[str, object]:
    value = document_path_parameter(request.scope, "identity_id", role_id)
    return {
        "roleId": value,
        "permissionIds": await services.permissions.get_role_permission_ids(value),
    }


@router.put("/{role_id}/permissions")
@roles("ROLE_ADMIN")
@permissions("system:role")
async def assign_role_permissions(
    role_id: str,
    request: Request,
    services: Services,
    payload: Annotated[AssignPermissionIdsRequest | None, Body()] = None,
) -> dict[str, object]:
    value = document_path_parameter(request.scope, "identity_id", role_id)
    command = assignment_command(request_body(payload, AssignPermissionIdsRequest))
    return {
        "roleId": value,
        "permissionIds": await services.permissions.assign_role_permissions(value, command),
    }
