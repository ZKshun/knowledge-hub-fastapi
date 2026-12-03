"""v9 permission DTOs and complete entity responses."""

from dataclasses import fields
from datetime import UTC, datetime

from pydantic.alias_generators import to_camel

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.permission_models import (
    AssignPermissionIdsCommand,
    CreatePermissionCommand,
    PermissionPage,
    PermissionQuery,
    PermissionRecord,
    PermissionTreeNode,
    UpdatePermissionCommand,
)
from knowledge_hub.modules.identity.schemas import IdentityRequest, command_fields, wire_number


class UpdatePermissionRequest(IdentityRequest):
    dto_name = "UpdatePermissionDto"
    permission_name: object = None
    permission_code: object = None
    permission_type: object = None
    parent_id: object = None
    menu_url: object = None
    api_url: object = None
    method: object = None
    icon: object = None
    sort: object = None
    status: object = None


class CreatePermissionRequest(UpdatePermissionRequest):
    dto_name = "CreatePermissionDto"


class PermissionQueryRequest(IdentityRequest):
    dto_name = "QueryPermissionDto"
    keyword: object = None
    page: object = 1
    page_size: object = 20


class AssignPermissionIdsRequest(IdentityRequest):
    dto_name = "AssignPermissionIdsDto"
    permission_ids: object


def create_permission_command(request: CreatePermissionRequest) -> CreatePermissionCommand:
    return CreatePermissionCommand(**command_fields(request))


def update_permission_command(request: UpdatePermissionRequest) -> UpdatePermissionCommand:
    return UpdatePermissionCommand(**command_fields(request))


def permission_query(request: PermissionQueryRequest) -> PermissionQuery:
    return PermissionQuery(**command_fields(request))


def assignment_command(request: AssignPermissionIdsRequest) -> AssignPermissionIdsCommand:
    return AssignPermissionIdsCommand(**command_fields(request))


def permission_response(record: PermissionRecord) -> dict[str, object]:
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


def permission_tree_response(node: PermissionTreeNode) -> dict[str, object]:
    return {
        **permission_response(node.permission),
        "children": [permission_tree_response(child) for child in node.children],
    }


def permission_page_response(page: PermissionPage) -> dict[str, object]:
    return {
        "items": [permission_response(item) for item in page.items],
        "total": page.total,
        "page": wire_number(page.page),
        "pageSize": wire_number(page.page_size),
    }
