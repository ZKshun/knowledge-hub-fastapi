"""The fixed v9 eight permission operations, in original route order."""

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
    CreatePermissionRequest,
    PermissionQueryRequest,
    UpdatePermissionRequest,
    create_permission_command,
    permission_page_response,
    permission_query,
    permission_response,
    permission_tree_response,
    update_permission_command,
)
from knowledge_hub.modules.identity.schemas import MessageResponse, request_body

Services = Annotated[IdentityServices, Depends(get_identity_services)]
router = APIRouter(
    prefix="/permissions",
    tags=["permissions"],
    route_class=IdentityRoute,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 500)},
)


def _id(request: Request, value: str) -> str:
    return document_path_parameter(request.scope, "identity_id", value)


@router.get("/list")
@router.head("/list", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:permission")
async def list_permissions(services: Services) -> list[dict[str, object]]:
    return [permission_response(item) for item in await services.permissions.list_all()]


@router.get("/tree")
@router.head("/tree", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:permission")
async def permission_tree(services: Services) -> list[dict[str, object]]:
    return [permission_tree_response(item) for item in await services.permissions.get_tree()]


@router.get("/page")
@router.head("/page", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:permission")
async def page_permissions(request: Request, services: Services) -> dict[str, object]:
    raw: dict[str, object] = {}
    for key in request.query_params:
        values = request.query_params.getlist(key)
        raw[key] = values[0] if len(values) == 1 else values
    query = permission_query(PermissionQueryRequest.model_validate(raw))
    return permission_page_response(await services.permissions.page(query))


@router.get("/{permission_id}/children")
@router.head("/{permission_id}/children", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:permission")
async def permission_children(
    permission_id: str, request: Request, services: Services
) -> list[dict[str, object]]:
    return [
        permission_response(item)
        for item in await services.permissions.get_children(_id(request, permission_id))
    ]


@router.get("/{permission_id}")
@router.head("/{permission_id}", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:permission")
async def get_permission(
    permission_id: str, request: Request, services: Services
) -> dict[str, object]:
    return permission_response(await services.permissions.get_by_id(_id(request, permission_id)))


@router.post("", status_code=201)
@roles("ROLE_ADMIN")
@permissions("system:permission:create")
async def create_permission(
    services: Services, payload: Annotated[CreatePermissionRequest | None, Body()] = None
) -> dict[str, object]:
    command = create_permission_command(request_body(payload, CreatePermissionRequest))
    return permission_response(await services.permissions.create(command))


@router.put("/{permission_id}")
@roles("ROLE_ADMIN")
@permissions("system:permission:edit")
async def update_permission(
    permission_id: str,
    request: Request,
    services: Services,
    payload: Annotated[UpdatePermissionRequest | None, Body()] = None,
) -> dict[str, object]:
    command = update_permission_command(request_body(payload, UpdatePermissionRequest))
    return permission_response(
        await services.permissions.update(_id(request, permission_id), command)
    )


@router.delete("/{permission_id}")
@roles("ROLE_ADMIN")
@permissions("system:permission:delete")
async def delete_permission(
    permission_id: str, request: Request, services: Services
) -> MessageResponse:
    await services.permissions.delete(_id(request, permission_id))
    return MessageResponse(message="删除成功")
