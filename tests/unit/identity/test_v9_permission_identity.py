"""The v9 original five-read identity boundary, before any HTTP adaptation."""

import inspect
from datetime import UTC, datetime

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.models import UserRecord
from knowledge_hub.modules.identity.user_service import UserService


class TracePorts:
    def __init__(self, events):
        self.events = events
        self.user = UserRecord(
            id="101",
            username="active",
            password="synthetic",
            status=1,
            created_at=datetime(2024, 1, 2, tzinfo=UTC),
            updated_at=datetime(2024, 1, 2, tzinfo=UTC),
        )

    async def find_user_by_id(self, raw_id):
        self.events.append(("user", raw_id))
        return self.user

    async def find_user_by_username(self, username):
        self.events.append(("username", username))
        return self.user

    async def role_codes(self, raw_id):
        self.events.append(("authRoles", raw_id))
        return ["ROLE_USER"]

    async def compare(self, supplied, stored):
        self.events.append(("bcrypt", supplied))
        return True

    def now(self):
        return datetime(2024, 1, 2, tzinfo=UTC)

    def next_id(self):
        raise AssertionError("Identity reads must not allocate an id")


class TracePermissions:
    def __init__(self, events, fail=False):
        self.events, self.fail = events, fail

    async def get_user_permission_codes(self, raw_id):
        self.events.append(("direct", raw_id))
        if self.fail:
            raise RuntimeError("synthetic permission read failure")
        self.events.extend((("viaRole", raw_id), ("enabledRoles", raw_id)))
        return ["direct", "shared", "role"]


def subject(events, *, fail=False):
    ports, permissions = TracePorts(events), TracePermissions(events, fail)
    arguments = dict(store=ports, passwords=ports, ids=ports, clock=ports)
    # Exercise the existing v8 behavior for the initial RED as well as the
    # required explicit v9 constructor once implemented; assertions stay identical.
    if "permissions" in inspect.signature(UserService).parameters:
        arguments["permissions"] = permissions
    result = UserService(**arguments)
    result.permissions = permissions
    return result


@pytest.mark.parametrize("raw_id", ["000101", None, UNDEFINED])
async def test_build_keeps_raw_id_for_auth_roles_and_new_permission_reads(raw_id):
    events = []
    result = await subject(events).build_auth_user(raw_id)
    assert events == [
        (name, raw_id) for name in ("user", "authRoles", "direct", "viaRole", "enabledRoles")
    ]
    assert result.user_id == "101" and result.roles == ["ROLE_USER"]
    assert result.permissions == ["direct", "shared", "role"]


async def test_credentials_reads_permissions_after_bcrypt_and_old_roles():
    events = []
    result = await subject(events).validate_credentials("active", "synthetic-input")
    assert events == [
        ("username", "active"),
        ("bcrypt", "synthetic-input"),
        ("authRoles", "101"),
        ("direct", "101"),
        ("viaRole", "101"),
        ("enabledRoles", "101"),
    ]
    assert result.permissions == ["direct", "shared", "role"]


async def test_permission_reader_failure_propagates_instead_of_empty_permissions():
    events = []
    with pytest.raises(RuntimeError, match="synthetic permission read failure"):
        await subject(events, fail=True).build_auth_user("101")
    assert events == [("user", "101"), ("authRoles", "101"), ("direct", "101")]


def test_permission_reader_is_an_explicit_required_constructor_dependency():
    parameter = inspect.signature(UserService).parameters.get("permissions")
    assert parameter is not None and parameter.default is inspect.Parameter.empty
