"""Service await boundaries specified by the independently collected original v9."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from knowledge_hub.modules.identity.errors import IdentityNotFound
from knowledge_hub.modules.identity.permission_models import AssignPermissionIdsCommand


def subject(store):
    from knowledge_hub.modules.identity.permission_service import PermissionService

    return PermissionService(store=store, ids=SimpleNamespace(next_id=lambda: "901"))


async def test_three_reads_keep_direct_then_role_order_and_first_occurrence():
    events = []

    async def read(name, values):
        events.append(name)
        return values

    store = SimpleNamespace(
        direct_permission_codes=lambda _: read("direct", ["b", "a"]),
        role_permission_codes=lambda _: read("roles", ["a", "c"]),
        enabled_role_codes=lambda _: read("enabled", []),
    )
    assert await subject(store).get_user_permission_codes("101") == ["b", "a", "c"]
    assert events == ["direct", "roles", "enabled"]


async def test_duplicate_input_rejected_before_delete():
    store = SimpleNamespace(
        find_enabled_permissions_by_ids=AsyncMock(return_value=[object()]),
        delete_user_permission_links=AsyncMock(),
    )
    with pytest.raises(IdentityNotFound, match="部分权限不存在或已禁用"):
        await subject(store).assign_user_permissions(
            "101", AssignPermissionIdsCommand(permission_ids=["402", "000402"])
        )
    store.delete_user_permission_links.assert_not_awaited()


async def test_user_empty_assignment_does_not_check_user_existence():
    store = SimpleNamespace(delete_user_permission_links=AsyncMock())
    assert (
        await subject(store).assign_user_permissions(
            "999", AssignPermissionIdsCommand(permission_ids=[])
        )
        == []
    )
    store.delete_user_permission_links.assert_awaited_once_with("999")


async def test_role_count_does_not_shortcircuit_user_count_failure():
    store = SimpleNamespace(
        find_permission_by_id=AsyncMock(return_value=object()),
        count_existing_children=AsyncMock(return_value=0),
        count_role_permission_links=AsyncMock(return_value=1),
        count_user_permission_links=AsyncMock(side_effect=RuntimeError("synthetic count failure")),
    )
    with pytest.raises(RuntimeError, match="synthetic count failure"):
        await subject(store).delete("401")
    store.count_user_permission_links.assert_awaited_once_with("401")


async def test_link_save_failure_keeps_prior_delete_and_first_save():
    events = []

    async def delete(raw):
        events.append(("delete", raw))

    async def save(values):
        events.append(("save", values.permission_id))
        if values.permission_id == "403":
            raise RuntimeError("synthetic second write")

    store = SimpleNamespace(
        find_enabled_permissions_by_ids=AsyncMock(return_value=[object(), object()]),
        delete_user_permission_links=delete,
        save_user_permission_link=save,
    )
    with pytest.raises(RuntimeError, match="synthetic second write"):
        await subject(store).assign_user_permissions(
            "101", AssignPermissionIdsCommand(permission_ids=["402", "403"])
        )
    assert events == [("delete", "101"), ("save", "402"), ("save", "403")]
