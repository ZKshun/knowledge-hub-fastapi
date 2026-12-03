from dataclasses import dataclass
from typing import Protocol

from knowledge_hub.core.json_values import UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateTeamCommand:
    team_name: object = UNDEFINED
    team_code: object = UNDEFINED
    description: object = UNDEFINED
    leader_id: object = UNDEFINED
    parent_id: object = UNDEFINED
    sort: object = UNDEFINED
    status: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateTeamCommand(CreateTeamCommand):
    pass


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamQuery:
    keyword: object = UNDEFINED
    status: object = UNDEFINED
    page: object = UNDEFINED
    page_size: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamRecord(CreateTeamCommand):
    id: str
    created_at: object = UNDEFINED
    updated_at: object = UNDEFINED
    deleted: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamMemberRecord:
    id: str
    team_id: object
    user_id: object
    member_role: object = "member"
    created_at: object = UNDEFINED


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamDetail:
    team: TeamRecord
    member_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamPage:
    items: list[TeamRecord]
    total: int
    page: object
    page_size: object


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamTreeNode:
    team: TeamRecord
    children: list["TeamTreeNode"]


@dataclass(frozen=True, slots=True, kw_only=True)
class TeamMemberView:
    user_id: str
    member_role: str
    username: str
    real_name: str | None


class TeamStore(Protocol):
    async def find_team_by_id(self, raw_id: object) -> TeamRecord | None: ...
    async def save_team(self, record: TeamRecord) -> TeamRecord: ...
    async def count_undeleted_children(self, raw_parent_id: object) -> int: ...
    async def delete_team_members(self, raw_team_id: object) -> None: ...
    async def count_team_members(self, raw_team_id: object) -> int: ...
    async def query_teams(self, query: TeamQuery) -> tuple[list[TeamRecord], int]: ...
    async def list_enabled_teams(self) -> list[TeamRecord]: ...
    async def list_undeleted_user_ids(self, raw_user_ids: object) -> list[str]: ...
    async def find_member(
        self, raw_team_id: object, raw_user_id: object
    ) -> TeamMemberRecord | None: ...
    async def save_member(self, record: TeamMemberRecord) -> None: ...
    async def remove_members(self, raw_team_id: object, raw_user_ids: object) -> None: ...
    async def list_member_views(self, raw_team_id: object) -> list[TeamMemberView]: ...
