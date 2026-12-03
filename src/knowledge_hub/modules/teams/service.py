from dataclasses import replace

from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.core.security import js_truthy
from knowledge_hub.core.text import content_length
from knowledge_hub.modules.teams.errors import TeamBadRequest, TeamNotFound
from knowledge_hub.modules.teams.models import (
    CreateTeamCommand,
    TeamDetail,
    TeamMemberRecord,
    TeamMemberView,
    TeamPage,
    TeamQuery,
    TeamRecord,
    TeamStore,
    TeamTreeNode,
    UpdateTeamCommand,
)


class TeamService:
    def __init__(self, *, store: TeamStore, ids: IdGenerator) -> None:
        self.store = store
        self.ids = ids

    async def create(self, command: CreateTeamCommand) -> TeamRecord:
        identifier = self.ids.next_id()
        values = {key: _field(command, key) for key in _FIELDS}
        for key, default in _DEFAULTS.items():
            if values[key] is None or values[key] is UNDEFINED:
                values[key] = default
        return await self.store.save_team(TeamRecord(id=identifier, **values))

    async def update(self, raw_id: object, command: UpdateTeamCommand) -> TeamRecord:
        record = await self._find(raw_id)
        values = {key: _field(command, key) for key in _FIELDS}
        parent = values["parent_id"]
        if parent is not UNDEFINED and _strict(parent, raw_id):
            raise TeamBadRequest("父团队不能是自己")
        return await self.store.save_team(
            TeamRecord(
                id=record.id,
                created_at=record.created_at,
                updated_at=record.updated_at,
                deleted=record.deleted,
                **{
                    key: getattr(record, key) if value is UNDEFINED else value
                    for key, value in values.items()
                },
            )
        )

    async def delete(self, raw_id: object) -> None:
        record = await self._find(raw_id)
        if await self.store.count_undeleted_children(raw_id) > 0:
            raise TeamBadRequest("存在子团队，无法删除")
        await self.store.save_team(replace(record, deleted=True))
        await self.store.delete_team_members(raw_id)

    async def get_detail(self, raw_id: object) -> TeamDetail:
        record = await self._find(raw_id)
        count = await self.store.count_team_members(raw_id)
        return TeamDetail(team=record, member_count=count)

    async def page(self, query: TeamQuery) -> TeamPage:
        page = _field(query, "page")
        size = _field(query, "page_size")
        items, total = await self.store.query_teams(query)
        return TeamPage(
            items=items,
            total=total,
            page=1 if page is None or page is UNDEFINED else page,
            page_size=20 if size is None or size is UNDEFINED else size,
        )

    async def get_tree(self, root_only: bool = False) -> list[TeamRecord | TeamTreeNode]:
        teams = await self.store.list_enabled_teams()
        roots = [
            team for team in teams if not js_truthy(team.parent_id) or _strict(team.parent_id, "0")
        ]
        if js_truthy(root_only):
            return list(roots)

        def build(team: TeamRecord) -> TeamTreeNode:
            return TeamTreeNode(
                team=team,
                children=[build(item) for item in teams if _strict(item.parent_id, team.id)],
            )

        return [build(team) for team in roots]

    async def add_members(self, raw_team_id: object, raw_user_ids: object) -> bool:
        await self._find(raw_team_id)
        users = await self.store.list_undeleted_user_ids(raw_user_ids)
        length = (
            content_length(raw_user_ids)
            if isinstance(raw_user_ids, str)
            else len(raw_user_ids)
            if isinstance(raw_user_ids, list)
            else UNDEFINED
        )
        if not _strict(len(users), length):
            raise TeamNotFound("部分用户不存在")
        assert isinstance(raw_user_ids, list | str)
        for user_id in raw_user_ids:
            if await self.store.find_member(raw_team_id, user_id) is not None:
                continue
            await self.store.save_member(
                TeamMemberRecord(id=self.ids.next_id(), team_id=raw_team_id, user_id=user_id)
            )
        return True

    async def remove_members(self, raw_team_id: object, raw_user_ids: object) -> bool:
        await self._find(raw_team_id)
        await self.store.remove_members(raw_team_id, raw_user_ids)
        return True

    async def list_members(self, raw_team_id: object) -> list[TeamMemberView]:
        await self._find(raw_team_id)
        return await self.store.list_member_views(raw_team_id)

    async def _find(self, raw_id: object) -> TeamRecord:
        record = await self.store.find_team_by_id(raw_id)
        if record is None:
            raise TeamNotFound("团队不存在")
        return record


_FIELDS = ("team_name", "team_code", "description", "leader_id", "parent_id", "sort", "status")
_DEFAULTS: dict[str, object] = {
    "team_code": None,
    "description": None,
    "leader_id": None,
    "parent_id": "0",
    "sort": 0,
    "status": 1,
}


def _field(value: object, name: str) -> object:
    if value is None or value is UNDEFINED:
        label = "null" if value is None else "undefined"
        camel = name.split("_")[0] + "".join(part.title() for part in name.split("_")[1:])
        raise TypeError(f"Cannot read properties of {label} (reading '{camel}')")
    return getattr(value, name, UNDEFINED)


def _strict(left: object, right: object) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    if isinstance(left, list | dict) or isinstance(right, list | dict):
        return left is right
    return type(left) is type(right) and left == right
