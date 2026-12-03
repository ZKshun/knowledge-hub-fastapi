"""The reviewed v9 permission/team setup and API-only cleanup sequence."""

from typing import Any, Protocol

from scripts.legacy_v9.pipeline_identity import Authentication


class ManagementCapture(Protocol):
    authentication: Authentication
    bindings: dict[str, str]

    async def manage(
        self,
        name: str,
        method: str,
        path: str,
        body: Any = None,
        *,
        actor: str | None = "admin",
        expected_status: int | None = None,
    ) -> Any: ...

    def checkpoint(self) -> None: ...


async def setup(capture: ManagementCapture) -> None:
    state, bindings = capture.authentication, capture.bindings
    admin = await capture.manage(
        "login-admin",
        "POST",
        "/auth/login",
        {"username": "admin", "password": "123456"},
        actor=None,
    )
    assert "ROLE_ADMIN" in admin["userInfo"]["roles"]
    state.tokens["admin"] = admin["accessToken"]
    assert state.creator_id is not None
    bindings.update(authorId=state.creator_id, adminId=admin["userInfo"]["userId"])
    capture.checkpoint()
    for name in ("first", "second"):
        created = await capture.manage(
            "create-permission-" + name,
            "POST",
            "/permissions",
            {
                "permissionName": "Synthetic pipeline " + name,
                "permissionCode": "v9:pipeline:" + name + ":" + state.username,
                "permissionType": 3,
            },
        )
        bindings[name + "PermissionId"] = created["id"]
        bindings[name + "PermissionCode"] = created["permissionCode"]
        capture.checkpoint()
    role = await capture.manage(
        "create-role",
        "POST",
        "/roles",
        {
            "roleName": "Synthetic v9 pipeline",
            "roleCode": "ROLE_V9_PIPELINE",
        },
    )
    bindings["roleId"] = role["id"]
    capture.checkpoint()
    user = "/users/" + state.creator_id
    await capture.manage(
        "assign-role-permission",
        "PUT",
        "/roles/" + role["id"] + "/permissions",
        {"permissionIds": [bindings["firstPermissionId"]]},
    )
    await capture.manage(
        "assign-author-roles",
        "PUT",
        user + "/roles",
        {"roleCodes": ["ROLE_USER", "ROLE_V9_PIPELINE"]},
    )
    await capture.manage("old-bearer-role-permission", "GET", "/auth/me", actor="user")
    await capture.manage(
        "assign-author-direct-permissions",
        "PUT",
        user + "/permissions",
        {
            "permissionIds": [
                bindings["secondPermissionId"],
                bindings["firstPermissionId"],
                "4000000000000000023",
            ],
        },
    )
    me = await capture.manage("old-bearer-union-permissions", "GET", "/auth/me", actor="user")
    for code in (
        bindings["firstPermissionCode"],
        bindings["secondPermissionCode"],
        "system:permission",
    ):
        assert me["permissions"].count(code) == 1
    await capture.manage(
        "permission-code-does-not-bypass-role",
        "GET",
        "/permissions/list",
        actor="user",
        expected_status=403,
    )
    await capture.manage(
        "cannot-delete-bound-permission",
        "DELETE",
        "/permissions/" + bindings["firstPermissionId"],
        expected_status=400,
    )
    parent = await capture.manage(
        "create-parent-team",
        "POST",
        "/teams",
        {
            "teamName": "Synthetic parent " + state.username,
            "leaderId": state.creator_id,
        },
    )
    bindings["parentTeamId"] = parent["id"]
    capture.checkpoint()
    child = await capture.manage(
        "create-child-team",
        "POST",
        "/teams",
        {
            "teamName": "Synthetic child " + state.username,
            "leaderId": state.creator_id,
            "parentId": parent["id"],
        },
    )
    bindings["childTeamId"] = child["id"]
    capture.checkpoint()
    team = "/teams/" + child["id"]
    detail = await capture.manage("leader-is-not-member", "GET", team)
    assert detail["memberCount"] == 0
    await capture.manage("add-author-member", "POST", team + "/members", [state.creator_id])
    await capture.manage("list-author-member", "GET", team + "/members")
    detail = await capture.manage("member-count-one", "GET", team)
    assert detail["memberCount"] == 1
    await capture.manage(
        "cannot-delete-parent-team", "DELETE", "/teams/" + parent["id"], expected_status=400
    )
    await capture.manage(
        "public-tree-still-role-guarded", "GET", "/teams/tree?rootOnly=true", expected_status=403
    )


async def cleanup(capture: ManagementCapture) -> None:
    bindings = capture.bindings
    user, role = "/users/" + bindings["authorId"], "/roles/" + bindings["roleId"]
    await capture.manage(
        "clear-author-direct-permissions", "PUT", user + "/permissions", {"permissionIds": []}
    )
    await capture.manage("old-bearer-role-only", "GET", "/auth/me", actor="user")
    await capture.manage(
        "clear-author-custom-role", "PUT", user + "/roles", {"roleCodes": ["ROLE_USER"]}
    )
    await capture.manage("old-bearer-without-custom-role", "GET", "/auth/me", actor="user")
    await capture.manage("role-fk-remains-after-user-unbind", "DELETE", role, expected_status=500)
    await capture.manage(
        "clear-role-permissions", "PUT", role + "/permissions", {"permissionIds": []}
    )
    await capture.manage("delete-custom-role", "DELETE", role)
    for name in ("first", "second"):
        await capture.manage(
            "delete-permission-" + name, "DELETE", "/permissions/" + bindings[name + "PermissionId"]
        )
    await capture.manage("delete-child-team", "DELETE", "/teams/" + bindings["childTeamId"])
    await capture.manage("delete-parent-team", "DELETE", "/teams/" + bindings["parentTeamId"])
    await capture.manage("old-bearer-after-cleanup", "GET", "/auth/me", actor="user")
