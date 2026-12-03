"""Explicit v9 permission expectations layered over immutable historical observations."""

import base64
import copy
import hashlib
import json
from functools import cache
from pathlib import Path

from sqlalchemy import text

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v9"
TABLES = {
    "permissions": "kh_permission",
    "rolePermissions": "kh_role_permission",
    "userPermissions": "kh_user_permission",
    "teams": "kh_team",
    "teamMembers": "kh_team_member",
}


@cache
def evidence():
    """Read fixed original R, never calculate expectations from the Python service."""
    raw = (FIXTURES / "http/default-001/observed.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (
        "8468ae99d0e35d9f437744174b71ee629e96073f8c0087bb50b06b4d2fb58e9c"
    )
    source = json.loads(raw)
    assert source["sourceCommit"] == "64dedb2f442aed9d54b15da9877f34f38a256081"
    assert source["oldInputs"]["count"] == 452
    profiles = {}
    for role in ("user", "reviewer", "admin", "empty"):
        row = next(
            row
            for row in source["observations"][:452]
            if row["case"]["name"] == "setup-login-" + role
        )
        response = bytes.fromhex(row["response"]["bodyHex"])
        assert hashlib.sha256(response).hexdigest() == row["response"]["sha256"]
        profiles[role] = json.loads(response)["userInfo"]["permissions"]
    raw = (FIXTURES / "permissions/original-001/observed.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (
        "fc3f78910e0df36b5c1ecc9f887fb93a9ee215f4f4d2483dd5a8766947d93da7"
    )
    permission_rows = {row["name"]: row for row in json.loads(raw)}
    assert permission_rows["normal-getUserPermissionCodes"]["outcome"]["value"] == [
        "direct",
        "shared",
        "role",
    ]
    assert permission_rows["admin-getUserPermissionCodes"]["outcome"]["value"] == [
        "direct",
        "shared",
        *profiles["admin"],
    ]
    seed = source["snapshots"][source["observations"][0]["beforeState"]]
    assert [len(seed[key]) for key in TABLES] == [17, 8, 0, 2, 3]
    return profiles, {key: seed[key] for key in TABLES}


def auth_response_expected(value, identity):
    """Add only permissions; role-link state matters even when a role is disabled."""
    result = copy.deepcopy(value)
    if not isinstance(result, dict):
        return result
    user = result.get("userInfo", result)
    if not isinstance(user, dict) or not {"userId", "roles"}.issubset(user):
        return result
    assert "permissions" not in user
    profiles, _ = evidence()
    links = frozenset(
        str(row["role_id"])
        for row in identity["userRoles"]
        if str(row["user_id"]) == str(user["userId"])
    )
    # These are all the historical fixture combinations. ADMIN has no seed links.
    grants = {
        frozenset(): [],
        frozenset({"2000000000000000001"}): [],
        frozenset({"2000000000000000002"}): profiles["reviewer"],
        frozenset({"2000000000000000003"}): profiles["user"],
        frozenset({"2000000000000000001", "2000000000000000002"}): profiles["reviewer"],
    }
    assert links in grants, (user["userId"], links)
    permissions = list(grants[links])
    if "ROLE_ADMIN" in user["roles"]:
        # Fixed service + permission R prove stable Set order and implicit append.
        permissions.extend(code for code in profiles["admin"] if code not in permissions)
    user["permissions"] = permissions
    return result


def http_response_expected(response, identity):
    raw = bytes.fromhex(response["bodyHex"])
    assert hashlib.sha256(raw).hexdigest() == response["sha256"]
    headers = {name.lower(): value for name, value in response["headers"]}
    if not raw or not headers.get("content-type", "").startswith("application/json"):
        return response
    original = json.loads(raw)
    projected = auth_response_expected(original, identity)
    if projected == original:
        return response
    # This is an expected view, not a rewritten observation or a new raw capture.
    return response | {"bodyHex": json.dumps(projected, ensure_ascii=False).encode().hex()}


def pipeline_expected(source):
    result = copy.deepcopy(source)
    for row in result["authentication"]:
        raw = base64.b64decode(row["responseBase64"])
        assert hashlib.sha256(raw).hexdigest() == row["responseSha256"]
        assert json.loads(raw) == row["response"]
        row["response"] = auth_response_expected(
            row["response"], {"userRoles": source["identityAfter"]["links"]}
        )
    return result


async def new_tables_snapshot(storage):
    result = {}
    async with storage.postgres.engine.connect() as connection:
        for key, table in TABLES.items():
            result[key] = list(
                (
                    await connection.execute(
                        text(f"SELECT row_to_json(t) FROM (SELECT * FROM {table} ORDER BY id) t")
                    )
                ).scalars()
            )
    return result


async def assert_original_seed(storage):
    current = await new_tables_snapshot(storage)
    _, original = evidence()

    def without_seed_dates(state):
        return {
            key: [
                {
                    field: value
                    for field, value in row.items()
                    if field not in {"created_at", "updated_at"}
                }
                for row in rows
            ]
            for key, rows in state.items()
        }

    assert without_seed_dates(current) == without_seed_dates(original)
    return current
