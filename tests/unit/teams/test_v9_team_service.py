from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.teams.errors import TeamBadRequest, TeamNotFound
from knowledge_hub.modules.teams.models import CreateTeamCommand, TeamRecord, UpdateTeamCommand
from knowledge_hub.modules.teams.service import TeamService


class Ids:
    def __init__(self):
        self.calls = 0

    def next_id(self):
        self.calls += 1
        return str(900 + self.calls)


def setup_store(**methods):
    ids = Ids()
    store = SimpleNamespace(**{name: AsyncMock(**value) for name, value in methods.items()})
    return TeamService(store=store, ids=ids), store, ids


@pytest.mark.asyncio
async def test_create_nullish_defaults_keep_false_and_do_not_add_leader():
    service, store, ids = setup_store(save_team={"side_effect": lambda value: value})
    result = await service.create(
        CreateTeamCommand(team_name="", leader_id=101, parent_id=0, status=False)
    )
    assert result.team_name == ""
    assert result.leader_id == 101
    assert result.parent_id == 0
    assert result.status is False
    assert result.team_code is None and result.description is None
    assert result.created_at is UNDEFINED and ids.calls == 1
    store.save_team.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_strict_raw_parent_and_null_are_not_normalized():
    service, store, _ = setup_store(
        find_team_by_id={"return_value": TeamRecord(id="401", team_name="Root")},
        save_team={"side_effect": lambda value: value},
    )
    with pytest.raises(TeamBadRequest, match="父团队不能是自己"):
        await service.update("401", UpdateTeamCommand(parent_id="401"))
    store.save_team.assert_not_awaited()
    result = await service.update("401", UpdateTeamCommand(parent_id=401, description=None))
    assert result.parent_id == 401 and result.description is None


@pytest.mark.asyncio
async def test_repeated_users_rejected_before_any_id_or_write():
    service, store, ids = setup_store(
        find_team_by_id={"return_value": TeamRecord(id="401")},
        list_undeleted_user_ids={"return_value": ["102"]},
        save_member={},
    )
    with pytest.raises(TeamNotFound, match="部分用户不存在"):
        await service.add_members("401", ["102", "000102"])
    store.save_member.assert_not_awaited()
    assert ids.calls == 0


@pytest.mark.asyncio
async def test_member_loop_preserves_first_commit_and_stops_on_second_failure():
    saved = []

    async def save(record):
        if record.user_id == "104":
            raise RuntimeError("second save")
        saved.append(record)

    service, store, ids = setup_store(
        find_team_by_id={"return_value": TeamRecord(id="401")},
        list_undeleted_user_ids={"return_value": ["102", "104", "105"]},
        find_member={"return_value": None},
        save_member={"side_effect": save},
    )
    with pytest.raises(RuntimeError, match="second save"):
        await service.add_members("401", ["102", "104", "105"])
    assert [record.user_id for record in saved] == ["102"]
    assert ids.calls == 2 and store.find_member.await_count == 2


@pytest.mark.asyncio
async def test_delete_preserves_soft_save_before_member_failure():
    order = []

    async def save(record):
        assert record.deleted is True
        order.append("save")
        return record

    async def delete(raw_id):
        order.append("delete")
        raise RuntimeError("member delete")

    service, _, _ = setup_store(
        find_team_by_id={"return_value": TeamRecord(id="401")},
        count_undeleted_children={"return_value": 0},
        save_team={"side_effect": save},
        delete_team_members={"side_effect": delete},
    )
    with pytest.raises(RuntimeError, match="member delete"):
        await service.delete("401")
    assert order == ["save", "delete"]


@pytest.mark.asyncio
async def test_tree_only_root_records_and_hidden_orphan():
    root = TeamRecord(id="401", parent_id="0")
    child = TeamRecord(id="411", parent_id="401")
    service, _, _ = setup_store(
        list_enabled_teams={"return_value": [root, child, TeamRecord(id="415", parent_id="999")]}
    )
    assert await service.get_tree(True) == [root]
    tree = await service.get_tree(False)
    assert tree[0].team is root and tree[0].children[0].team is child
    assert tree[0].children[0].children == []
