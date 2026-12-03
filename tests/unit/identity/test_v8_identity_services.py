"""New identity behavior is anchored in the fixed v8 original service records."""

import hashlib
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from knowledge_hub.core.json_values import UNDEFINED
from knowledge_hub.modules.identity.models import RegisterCommand
from knowledge_hub.modules.identity.service import UserService
from tests.support.v9_permission_legacy import HistoricalPermissionReader

ROOT = Path(__file__).resolve().parents[3]
OBSERVED = json.loads(
    (ROOT / "tests/fixtures/contracts/v8/identity/observed.json").read_text(encoding="utf-8")
)


def original(name):
    return next(record for record in OBSERVED if record["name"] == name)


class Store:
    def __init__(self, *, verified=1):
        self.events = []
        self.user = SimpleNamespace(
            id="101",
            username="alice",
            password="encoded",
            status=1,
            email_verified=verified,
            email="alice@example.invalid",
            real_name="合成 Alice",
            avatar=None,
        )

    async def find_user_by_username(self, name):
        self.events.append("username")
        return self.user if name == "alice" else None

    async def find_user_by_email(self, email):
        self.events.append("email")
        return self.user if email == self.user.email else None

    async def role_codes(self, raw_id):
        self.events.append("roles")
        return ["ROLE_USER", "ROLE_REVIEWER"]

    async def save_new_user(self, values):
        self.events.append("save")
        self.saved = values

    async def find_role_by_code(self, code):
        return SimpleNamespace(id="201")

    async def find_user_role(self, user_id, role_id):
        return None

    async def save_new_link(self, values):
        self.events.append("link")


class Passwords:
    def __init__(self, store):
        self.store = store

    async def compare(self, password, encoded):
        self.store.events.append("compare")
        return True

    async def hash(self, password, rounds):
        self.store.events.append("hash")
        return "synthetic-encoded"


def subject(*, verified=1):
    store = Store(verified=verified)
    ids = iter(["901", "902"])
    users = UserService(
        permissions=HistoricalPermissionReader(),
        store=store,
        passwords=Passwords(store),
        ids=SimpleNamespace(next_id=lambda: next(ids)),
        clock=SimpleNamespace(),
    )
    return users, store


async def test_verified_zero_stops_before_compare_at_original_stage():
    users, store = subject(verified=0)
    expected = original("v8-login-status-1-verified-0")["outcome"]["error"]
    with pytest.raises(Exception, match=expected["message"]):
        await users.validate_credentials("alice", "wrong")
    assert store.events == ["username"]


async def test_email_lookup_rejects_duplicate_even_when_verification_is_disabled():
    users, store = subject()
    expected = original("v8-register-existing-email-default-flag")["outcome"]["error"]
    with pytest.raises(Exception, match=expected["message"]):
        await users.register(
            RegisterCommand(
                username="new-user", password="synthetic-password", email="alice@example.invalid"
            )
        )
    assert store.events == ["username", "email"]


@pytest.mark.parametrize("flag", [UNDEFINED, None, False, True, 0, 1, "false", ""])
async def test_registration_preserves_direct_flag_value_and_pg_state(flag):
    users, store = subject()
    flag_record = {"$undefined": True} if flag is UNDEFINED else flag
    record = next(
        row
        for row in OBSERVED
        if row["input"]["op"] == "registerDirect"
        and type(row["input"]["input"]["requireEmailVerification"]) is type(flag_record)
        and row["input"]["input"]["requireEmailVerification"] == flag_record
        and row["input"]["input"]["email"] == "new@example.invalid"
    )
    result = await users.register(
        RegisterCommand(
            username="new-user", password="synthetic-password", email="new@example.invalid"
        ),
        require_email_verification=flag,
    )
    actual_flag = result.email_verification_required
    actual_flag = {"$undefined": True} if actual_flag is UNDEFINED else actual_flag
    assert actual_flag == record["outcome"]["value"]["emailVerificationRequired"]
    saved = next(row for row in record["after"]["users"] if row["username"] == "new-user")
    assert store.saved.status == saved["status"]
    assert store.saved.email_verified == saved["email_verified"]


def test_public_management_entrypoints_exist_without_replacing_old_import():
    module = importlib.import_module("knowledge_hub.modules.identity.user_service")
    roles = importlib.import_module("knowledge_hub.modules.identity.role_service")
    assert UserService is module.UserService
    for name in [
        "get_user_vo",
        "page_users",
        "create_user",
        "update_user",
        "delete_user",
        "replace_roles",
        "get_user_statistics",
        "activate_email",
        "reset_password_by_email",
    ]:
        assert callable(getattr(UserService, name))
    assert callable(roles.RoleService.delete)


def test_fixed_original_records_remain_bound_to_all_recipe_and_output_bytes():
    fixtures = ROOT / "tests/fixtures/contracts/v8/identity"
    manifest = json.loads((fixtures / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_commit"] == "7c36ac86e3860f240c0dc9740177c6d505aaff52"
    assert manifest["exit_code"] == 0 and manifest["failure"] is None
    assert manifest["recipes"] == manifest["recipe_hashes_at_end"]
    for path, digest in manifest["recipes"].items():
        assert hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == digest
    for path, digest in manifest["outputs"].items():
        assert hashlib.sha256((fixtures / path).read_bytes()).hexdigest() == digest
    assert len(manifest["build"]["source_files"]) == 85
    assert len(manifest["build"]["compiled_files"]) == 232
    assert len(OBSERVED) == 352
    assert all(
        entry["sha256"] == entry["git_blob_sha256"] for entry in manifest["build"]["source_files"]
    )
    raw_lines = [
        json.loads(line)
        for line in (fixtures / "observations.ndjson").read_text(encoding="utf-8").splitlines()
    ]
    assert raw_lines == OBSERVED
