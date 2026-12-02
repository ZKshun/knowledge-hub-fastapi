"""Role list/create omit status; get/update preserve its original returned value."""

from dataclasses import asdict

from pydantic import StrictStr, field_serializer

from knowledge_hub.modules.documents.schemas import WireModel
from knowledge_hub.modules.identity.models import CreateRoleCommand, RoleRecord, UpdateRoleCommand
from knowledge_hub.modules.identity.schemas import IdentityRequest, command_fields, wire_number


class CreateRoleRequest(IdentityRequest):
    dto_name = "CreateRoleDto"
    role_name: StrictStr
    role_code: StrictStr
    description: StrictStr | None = None


class UpdateRoleRequest(IdentityRequest):
    dto_name = "UpdateRoleDto"
    role_name: StrictStr | None = None
    description: StrictStr | None = None
    status: object = None


class RoleSummaryResponse(WireModel):
    id: str
    role_name: str
    role_code: str
    description: str | None


class RoleResponse(RoleSummaryResponse):
    status: object

    @field_serializer("status", when_used="json")
    def serialize_status(self, value: object) -> object:
        return wire_number(value)


def create_role_command(request: CreateRoleRequest) -> CreateRoleCommand:
    return CreateRoleCommand(**command_fields(request))


def update_role_command(request: UpdateRoleRequest) -> UpdateRoleCommand:
    return UpdateRoleCommand(**command_fields(request))


def role_summary(role: RoleRecord) -> RoleSummaryResponse:
    return RoleSummaryResponse(
        id=role.id, role_name=role.role_name, role_code=role.role_code, description=role.description
    )


def role_response(role: RoleRecord) -> RoleResponse:
    return RoleResponse.model_validate(asdict(role))
