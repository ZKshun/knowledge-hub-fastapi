"""The nine original v9 team routes and their global guard ordering."""

from typing import Annotated, cast

from fastapi import APIRouter, Body, Depends, Request, Response

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.documents.schemas import ErrorResponse
from knowledge_hub.modules.documents.transport import document_path_parameter
from knowledge_hub.modules.identity.guards import IdentityRoute, permissions, public, roles
from knowledge_hub.modules.identity.schemas import MessageResponse, request_body
from knowledge_hub.modules.identity.transport import primitive_query_string
from knowledge_hub.modules.teams.schemas import (
    CreateTeamRequest,
    TeamQueryRequest,
    UpdateTeamRequest,
    create_team_command,
    team_detail_response,
    team_member_response,
    team_page_response,
    team_query,
    team_response,
    team_tree_response,
    update_team_command,
)
from knowledge_hub.modules.teams.service import TeamService
from knowledge_hub.modules.teams.transport import raw_member_body


def get_team_service(request: Request) -> TeamService:
    return cast(TeamService, request.app.state.team_service)


Service = Annotated[TeamService, Depends(get_team_service)]
router = APIRouter(
    prefix="/teams",
    tags=["teams"],
    route_class=IdentityRoute,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 500)},
)


def _id(request: Request, value: str) -> str:
    return document_path_parameter(request.scope, "team_id", value)


@router.post("", status_code=201)
@roles("ROLE_ADMIN")
@permissions("system:team")
async def create_team(
    service: Service, payload: Annotated[CreateTeamRequest | None, Body()] = None
) -> dict[str, object]:
    command = create_team_command(request_body(payload, CreateTeamRequest))
    return team_response(await service.create(command))


@router.put("/{team_id}")
@roles("ROLE_ADMIN")
@permissions("system:team")
async def update_team(
    team_id: str,
    request: Request,
    service: Service,
    payload: Annotated[UpdateTeamRequest | None, Body()] = None,
) -> dict[str, object]:
    command = update_team_command(request_body(payload, UpdateTeamRequest))
    return team_response(await service.update(_id(request, team_id), command))


@router.delete("/{team_id}")
@roles("ROLE_ADMIN")
@permissions("system:team")
async def delete_team(team_id: str, request: Request, service: Service) -> MessageResponse:
    await service.delete(_id(request, team_id))
    return MessageResponse(message="删除成功")


@router.get("/page")
@router.head("/page", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:team")
async def page_teams(request: Request, service: Service) -> dict[str, object]:
    raw: dict[str, object] = {}
    for key in request.query_params:
        values = request.query_params.getlist(key)
        raw[key] = values[0] if len(values) == 1 else values
    query = team_query(TeamQueryRequest.model_validate(raw))
    return team_page_response(await service.page(query))


@router.get("/tree")
@router.head("/tree", include_in_schema=False)
@public
@roles("ROLE_ADMIN")
async def team_tree(request: Request, service: Service) -> list[dict[str, object]]:
    values = request.query_params.getlist("rootOnly")
    raw: object = UNDEFINED if not values else values[0] if len(values) == 1 else values
    return [
        team_tree_response(node)
        for node in await service.get_tree(primitive_query_string(raw) == "true")
    ]


@router.get("/{team_id}")
@router.head("/{team_id}", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:team")
async def get_team(team_id: str, request: Request, service: Service) -> dict[str, object]:
    return team_detail_response(await service.get_detail(_id(request, team_id)))


@router.post("/{team_id}/members", status_code=201)
@roles("ROLE_ADMIN")
@permissions("system:team")
async def add_members(team_id: str, request: Request, service: Service) -> Response:
    result = await service.add_members(_id(request, team_id), await raw_member_body(request))
    return Response("true" if result else "false", status_code=201, media_type="text/html")


@router.delete("/{team_id}/members")
@roles("ROLE_ADMIN")
@permissions("system:team")
async def remove_members(team_id: str, request: Request, service: Service) -> Response:
    result = await service.remove_members(_id(request, team_id), await raw_member_body(request))
    return Response("true" if result else "false", media_type="text/html")


@router.get("/{team_id}/members")
@router.head("/{team_id}/members", include_in_schema=False)
@roles("ROLE_ADMIN")
@permissions("system:team")
async def list_members(team_id: str, request: Request, service: Service) -> list[dict[str, object]]:
    return [
        team_member_response(member) for member in await service.list_members(_id(request, team_id))
    ]
