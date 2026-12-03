"""Team DTO conversion and spread/entity wire values from fixed v9."""

from dataclasses import fields
from datetime import UTC, datetime

from pydantic.alias_generators import to_camel

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.schemas import IdentityRequest, command_fields, wire_number
from knowledge_hub.modules.teams.models import (
    CreateTeamCommand,
    TeamDetail,
    TeamMemberView,
    TeamPage,
    TeamQuery,
    TeamRecord,
    TeamTreeNode,
    UpdateTeamCommand,
)


class UpdateTeamRequest(IdentityRequest):
    dto_name = "UpdateTeamDto"
    team_name: object = None
    team_code: object = None
    description: object = None
    leader_id: object = None
    parent_id: object = None
    sort: object = None
    status: object = None


class CreateTeamRequest(UpdateTeamRequest):
    dto_name = "CreateTeamDto"


class TeamQueryRequest(IdentityRequest):
    dto_name = "QueryTeamDto"
    keyword: object = None
    status: object = None
    page: object = 1
    page_size: object = 20


def create_team_command(request: CreateTeamRequest) -> CreateTeamCommand:
    return CreateTeamCommand(**command_fields(request))


def update_team_command(request: UpdateTeamRequest) -> UpdateTeamCommand:
    return UpdateTeamCommand(**command_fields(request))


def team_query(request: TeamQueryRequest) -> TeamQuery:
    return TeamQuery(**command_fields(request))


def team_response(record: TeamRecord) -> dict[str, object]:
    result: dict[str, object] = {}
    for field in fields(record):
        value = getattr(record, field.name)
        if value is UNDEFINED:
            continue
        result[to_camel(field.name)] = (
            value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            if isinstance(value, datetime)
            else wire_number(value)
        )
    return result


def team_detail_response(detail: TeamDetail) -> dict[str, object]:
    return {**team_response(detail.team), "memberCount": detail.member_count}


def team_tree_response(node: TeamRecord | TeamTreeNode) -> dict[str, object]:
    if isinstance(node, TeamRecord):
        return team_response(node)
    return {
        **team_response(node.team),
        "children": [team_tree_response(child) for child in node.children],
    }


def team_page_response(page: TeamPage) -> dict[str, object]:
    return {
        "items": [team_response(item) for item in page.items],
        "total": page.total,
        "page": wire_number(page.page),
        "pageSize": wire_number(page.page_size),
    }


def team_member_response(member: TeamMemberView) -> dict[str, object]:
    return {
        "userId": member.user_id,
        "memberRole": member.member_role,
        "username": member.username,
        "realName": member.real_name,
    }
