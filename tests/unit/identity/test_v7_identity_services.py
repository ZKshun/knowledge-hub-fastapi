"""Business boundaries from the fixed original identity capture, using explicit ports."""

import importlib
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from tests.support.v8_identity_ports import unused_verification_arguments
from tests.support.v9_permission_legacy import HistoricalPermissionReader

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures/contracts/v7/identity"
OBSERVED = json.loads((FIXTURES / "observed.json").read_text(encoding="utf-8"))
STAMP = datetime(2024, 1, 2, 3, 4, 5, 678000, tzinfo=UTC)


def original(name):
    return next(item for item in OBSERVED if item["name"] == name)


class Store:
    def __init__(self, events, *, status=1, missing_role=False):
        self.events = events
        self.user = SimpleNamespace(
            id="101",
            username="alice",
            password="encoded",
            real_name="合成 Alice",
            email="alice@example.invalid",
            avatar=None,
            status=status,
            email_verified=1,
        )
        self.missing_role = missing_role
        self.saved_users = []
        self.saved_links = []
        self.failure = None

    async def find_user_by_id(self, raw_id):
        self.events.append(("find_id", raw_id))
        return self.user

    async def role_codes(self, raw_id):
        self.events.append(("roles", raw_id))
        return [] if raw_id is None or raw_id is UNDEFINED else ["ROLE_USER", "ROLE_REVIEWER"]

    async def find_user_by_username(self, username):
        self.events.append(("find_username", username))
        return self.user if username == "alice" else None

    async def save_new_user(self, values):
        self.events.append(("save_user", values.id))
        self.saved_users.append(values)

    async def find_role_by_code(self, code):
        self.events.append(("find_role", code))
        return None if self.missing_role else SimpleNamespace(id="201")

    async def find_user_role(self, user_id, role_id):
        self.events.append(("find_link", user_id, role_id))
        return None

    async def save_new_link(self, values):
        self.events.append(("save_link", values.id))
        if self.failure is not None:
            raise self.failure
        self.saved_links.append(values)

    async def touch_last_login(self, raw_id, now):
        self.events.append(("touch", raw_id, now))

    async def user_ids_by_role_code(self, role_code):
        self.events.append(("reviewers", role_code))
        return ["101", "104"]


class Passwords:
    def __init__(self, events):
        self.events = events

    async def hash(self, password, rounds):
        self.events.append(("hash", password, rounds))
        return "encoded-new"

    async def compare(self, password, encoded):
        self.events.append(("compare", password, encoded))
        return password == "synthetic-password"


class Ids:
    def __init__(self, events):
        self.events = events
        self.value = 900

    def next_id(self):
        self.value += 1
        self.events.append(("id", str(self.value)))
        return str(self.value)


class Tokens:
    def __init__(self, events):
        self.events = events
        self.fail_at = None
        self.error = RuntimeError("synthetic token failure")
        self.payload = {"sub": "101", "type": "refresh"}

    def sign(self, payload, *, expires_in):
        self.events.append(("sign", payload.copy(), expires_in))
        if self.fail_at == payload["type"]:
            raise self.error
        return payload["type"] + "-token"

    def verify(self, token):
        self.events.append(("verify", token))
        if self.fail_at == "verify":
            raise self.error
        return self.payload


def services(*, status=1, missing_role=False):
    module = importlib.import_module("knowledge_hub.modules.identity.service")
    models = importlib.import_module("knowledge_hub.modules.identity.models")
    events = []
    store = Store(events, status=status, missing_role=missing_role)
    tokens = Tokens(events)
    users = module.UserService(
        permissions=HistoricalPermissionReader(),
        store=store,
        passwords=Passwords(events),
        ids=Ids(events),
        clock=SimpleNamespace(now=lambda: STAMP),
    )
    auth = module.AuthService(
        users=users,
        tokens=tokens,
        access_expires="2h",
        refresh_expires="7d",
        **unused_verification_arguments(),
    )
    return SimpleNamespace(
        users=users, auth=auth, store=store, tokens=tokens, events=events, models=models
    )


@pytest.mark.parametrize("raw_id", [None, UNDEFINED, 101])
async def test_build_keeps_original_raw_id_for_role_query(raw_id):
    subject = services()
    result = await subject.users.build_auth_user(raw_id)
    source_name = "build-id-15" if raw_id == 101 else "build-id-14"
    assert result.user_id == original(source_name)["outcome"]["value"]["userId"]
    assert result.roles == original(source_name)["outcome"]["value"]["roles"]
    assert subject.events == [("find_id", raw_id), ("roles", raw_id)]


@pytest.mark.parametrize("status", [0, 2, 9, -1])
async def test_disabled_status_stops_before_password_or_roles(status):
    subject = services(status=status)
    with pytest.raises(Exception) as caught:
        await subject.auth.login("alice", "wrong")
    assert (
        str(caught.value)
        == original("build-disabled-" + str(status))["outcome"]["error"]["message"]
    )
    assert subject.events == [("find_username", "alice")]


@pytest.mark.parametrize("missing_role", [True, False])
async def test_registration_keeps_user_when_role_or_link_fails(missing_role):
    subject = services(missing_role=missing_role)
    subject.store.failure = RuntimeError("synthetic link.save failure")
    command = subject.models.RegisterCommand(username="new-user", password="synthetic-password")
    with pytest.raises(Exception) as caught:
        await subject.auth.register(command)
    name = "register-missing-role-retains-user" if missing_role else "register-fail-link.save"
    assert str(caught.value) == original(name)["outcome"]["error"]["message"]
    assert len(subject.store.saved_users) == 1
    assert subject.store.saved_links == []
    assert [entry[0] for entry in subject.events[:5]] == [
        "find_username",
        "id",
        "hash",
        "save_user",
        "find_role",
    ]
    values = subject.store.saved_users[0]
    assert values.email is None and values.real_name is None and values.status == 1


@pytest.mark.parametrize("stage", ["access", "refresh"])
async def test_login_sign_failure_follows_committed_touch(stage):
    subject = services()
    subject.tokens.fail_at = stage
    with pytest.raises(RuntimeError) as caught:
        await subject.auth.login("alice", "synthetic-password")
    assert caught.value is subject.tokens.error
    assert [entry[0] for entry in subject.events[:4]] == [
        "find_username",
        "compare",
        "roles",
        "touch",
    ]
    assert [entry[1]["type"] for entry in subject.events if entry[0] == "sign"] == (
        ["access"] if stage == "access" else ["access", "refresh"]
    )
    source = original("login-fail-sign." + stage)
    assert (
        source["after"]["users"][0]["last_login_at"]
        != source["before"]["users"][0]["last_login_at"]
    )


async def test_refresh_catches_only_verify_and_does_not_touch():
    subject = services()
    subject.tokens.fail_at = "verify"
    with pytest.raises(Exception, match="refresh token 无效或已过期"):
        await subject.auth.refresh("synthetic-token")
    assert subject.events == [("verify", "synthetic-token")]
    subject.events.clear()
    subject.tokens.fail_at = "refresh"
    with pytest.raises(RuntimeError) as caught:
        await subject.auth.refresh("synthetic-token")
    assert caught.value is subject.tokens.error
    assert [event[0] for event in subject.events] == ["verify", "find_id", "roles", "sign", "sign"]


async def test_me_repeats_canonical_lookup_after_null_actor_id():
    subject = services()
    actor = await subject.auth.build_auth_user(None)
    assert actor.roles == []
    result = await subject.auth.get_me(actor.user_id)
    assert result.roles == original("me-two-reads-null-input")["outcome"]["value"]["roles"]
    assert subject.events == [
        ("find_id", None),
        ("roles", None),
        ("find_id", "101"),
        ("roles", "101"),
    ]


async def test_reviewer_ids_use_reviewer_role_code_without_auth_user_lookup():
    subject = services()
    assert (
        await subject.auth.get_reviewer_ids()
        == original("reviewer-role-disabled-still-selected")["outcome"]["value"]
    )
    assert subject.events == [("reviewers", "ROLE_REVIEWER")]
