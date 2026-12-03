"""Original v8 inputs unchanged, then v9 HTTP probes without encoded expectations."""

from dataclasses import replace
from urllib.parse import urlencode

from scripts.legacy_v8.http_cases import MISSING, PASSWORD, UNSET
from scripts.legacy_v8.http_cases import HttpCase as HttpCase
from scripts.legacy_v8.http_cases import SqlAction as SqlAction
from scripts.legacy_v8.http_cases import cases as legacy_cases
from scripts.legacy_v8.http_cases import request as request
from scripts.legacy_v8.http_cases import routes as legacy_routes
from scripts.legacy_v9.http_dto_cases import specifications


def routes() -> list[tuple[str, str, object]]:
    return legacy_routes() + [
        ("GET", f"/users/{MISSING}/permissions", UNSET),
        ("PUT", f"/users/{MISSING}/permissions", {"permissionIds": []}),
        ("GET", f"/roles/{MISSING}/permissions", UNSET),
        ("PUT", f"/roles/{MISSING}/permissions", {"permissionIds": []}),
        ("GET", "/permissions/list", UNSET),
        ("GET", "/permissions/tree", UNSET),
        ("GET", "/permissions/page", UNSET),
        ("GET", f"/permissions/{MISSING}/children", UNSET),
        ("GET", f"/permissions/{MISSING}", UNSET),
        ("POST", "/permissions", {}),
        ("PUT", f"/permissions/{MISSING}", {}),
        ("DELETE", f"/permissions/{MISSING}", UNSET),
        ("POST", "/teams", {}),
        ("PUT", f"/teams/{MISSING}", {}),
        ("DELETE", f"/teams/{MISSING}", UNSET),
        ("GET", "/teams/page", UNSET),
        ("GET", "/teams/tree", UNSET),
        ("GET", f"/teams/{MISSING}", UNSET),
        ("POST", f"/teams/{MISSING}/members", []),
        ("DELETE", f"/teams/{MISSING}/members", []),
        ("GET", f"/teams/{MISSING}/members", UNSET),
    ]


def authorization_cases() -> list[HttpCase]:
    result = [
        request(
            "v9-coded-create",
            "POST",
            "/auth/register",
            {"username": "v9-coded", "password": PASSWORD},
            bind=(("coded_id", "userId"),),
        ),
        request(
            "v9-coded-login",
            "POST",
            "/auth/login",
            {"username": "v9-coded", "password": PASSWORD},
            bind=(("coded_access", "accessToken"), ("coded_refresh", "refreshToken")),
            before_sql=(
                SqlAction(
                    "INSERT INTO kh_user_permission(id,user_id,permission_id) "
                    "SELECT 910000000000000001,%s,id FROM kh_permission "
                    "WHERE permission_code='system:team'",
                    ("{coded_id}",),
                ),
            ),
        ),
    ]
    for actor in (None, "user", "reviewer", "admin", "empty", "coded"):
        for i, (method, path, body) in enumerate(routes()):
            result.append(request(f"v9-route-{actor}-{i:02}", method, path, body, actor=actor))
    for label, authorization in (
        ("bad", "Bearer invalid.synthetic"),
        ("refresh", "Bearer {admin_refresh}"),
    ):
        for i, (method, path, body) in enumerate(routes()):
            result.append(
                replace(
                    request(f"v9-route-{label}-{i:02}", method, path, body),
                    authorization=authorization,
                )
            )
    return result


def dto_cases() -> list[HttpCase]:
    result = []
    for spec in specifications():
        if spec.query:
            for i, query in enumerate(
                (
                    "",
                    "unknown=1",
                    "page=0&pageSize=101",
                    "page=1&page=2",
                    "page[]=1",
                    "status=null",
                    "keyword=%20%25_%20",
                    "page=Infinity",
                    "pageSize=0x10",
                    "pageSize=1e2",
                )
            ):
                result.append(
                    request(
                        f"v9-http-dto-{spec.name}-query-{i}",
                        "GET",
                        spec.path + "?" + query,
                        actor="admin",
                    )
                )
            continue
        for i, body in enumerate((UNSET, None, {}, [], "", False, 0, {"unknown": 1})):
            result.append(
                request(
                    f"v9-http-dto-{spec.name}-root-{i}", spec.method, spec.path, body, actor="admin"
                )
            )
        field_values: tuple[object, ...] = (None, {}, [], 1, "")
        for field in spec.fields:
            for i, value in enumerate(field_values):
                result.append(
                    request(
                        f"v9-http-dto-{spec.name}-{field}-{i}",
                        spec.method,
                        spec.path,
                        spec.base | {field: value},
                        actor="admin",
                    )
                )
        result.append(
            request(
                f"v9-http-dto-{spec.name}-mixed",
                spec.method,
                spec.path,
                dict.fromkeys(spec.fields, {}) | {"unknown": 1},
                actor="admin",
            )
        )
    return result


def permission_cases() -> list[HttpCase]:
    p, child = "/permissions/{permission_id}", "/permissions/{child_permission_id}"
    role, user = "/roles/{permission_role}", "/users/{coded_id}"
    return [
        request(
            "v9-permission-create",
            "POST",
            "/permissions",
            {
                "permissionName": "鍘熸牱 鍚堟垚",
                "permissionCode": "v9:http",
                "permissionType": 2,
                "sort": 0,
            },
            actor="admin",
            bind=(("permission_id", "id"),),
        ),
        request("v9-permission-get", "GET", p, actor="admin"),
        request(
            "v9-permission-leading-zero", "GET", "/permissions/0{permission_id}", actor="admin"
        ),
        request("v9-permission-empty-update", "PUT", p, {}, actor="admin"),
        request(
            "v9-permission-update",
            "PUT",
            p,
            {"menuUrl": "", "apiUrl": "/raw", "method": "mixed", "permissionType": 9},
            actor="admin",
        ),
        request("v9-permission-null", "PUT", p, {"sort": None}, actor="admin"),
        request("v9-permission-self", "PUT", p, {"parentId": "{permission_id}"}, actor="admin"),
        request(
            "v9-permission-child",
            "POST",
            "/permissions",
            {
                "permissionName": "Child",
                "permissionCode": "v9:http:child",
                "permissionType": 2,
                "parentId": "{permission_id}",
            },
            actor="admin",
            bind=(("child_permission_id", "id"),),
        ),
        request("v9-permission-children", "GET", p + "/children", actor="admin"),
        request("v9-permission-tree", "GET", "/permissions/tree", actor="admin"),
        request("v9-permission-list", "GET", "/permissions/list", actor="admin"),
        request(
            "v9-permission-page", "GET", "/permissions/page?keyword=v9%3A&pageSize=2", actor="admin"
        ),
        request("v9-permission-child-bound-delete", "DELETE", p, actor="admin"),
        request(
            "v9-permission-role-create",
            "POST",
            "/roles",
            {"roleName": "Permission HTTP", "roleCode": "ROLE_V9_HTTP"},
            actor="admin",
            bind=(("permission_role", "id"),),
        ),
        request(
            "v9-role-permission-put",
            "PUT",
            role + "/permissions",
            {"permissionIds": ["{permission_id}"]},
            actor="admin",
        ),
        request(
            "v9-role-permission-get", "GET", "/roles/0{permission_role}/permissions", actor="admin"
        ),
        request("v9-old-role-delete-new-fk", "DELETE", role, actor="admin"),
        request(
            "v9-user-permission-put",
            "PUT",
            user + "/permissions",
            {"permissionIds": ["{child_permission_id}"]},
            actor="admin",
        ),
        request("v9-user-permission-get", "GET", "/users/0{coded_id}/permissions", actor="admin"),
        request("v9-codes-direct-me", "GET", "/auth/me", actor="coded"),
        request(
            "v9-codes-roles",
            "PUT",
            user + "/roles",
            {"roleCodes": ["ROLE_USER", "ROLE_V9_HTTP"]},
            actor="admin",
        ),
        request("v9-codes-direct-via-me", "GET", "/auth/me", actor="coded"),
        request("v9-role-disable", "PUT", role, {"status": 0}, actor="admin"),
        request("v9-disabled-role-codes-me", "GET", "/auth/me", actor="coded"),
        request(
            "v9-user-permission-duplicate",
            "PUT",
            user + "/permissions",
            {"permissionIds": ["{permission_id}", "{permission_id}"]},
            actor="admin",
        ),
        request("v9-user-permission-after-duplicate", "GET", user + "/permissions", actor="admin"),
        request(
            "v9-user-permission-missing",
            "PUT",
            user + "/permissions",
            {"permissionIds": [MISSING]},
            actor="admin",
        ),
        request(
            "v9-role-permission-clear",
            "PUT",
            role + "/permissions",
            {"permissionIds": []},
            actor="admin",
        ),
        request(
            "v9-user-permission-clear",
            "PUT",
            user + "/permissions",
            {"permissionIds": []},
            actor="admin",
        ),
        request("v9-codes-cleared-me", "GET", "/auth/me", actor="coded"),
        request("v9-child-delete", "DELETE", child, actor="admin"),
        request("v9-permission-delete", "DELETE", p, actor="admin"),
        request("v9-permission-deleted-get", "GET", p, actor="admin"),
        request(
            "v9-permission-softdeleted-code",
            "POST",
            "/permissions",
            {"permissionName": "Duplicate", "permissionCode": "v9:http", "permissionType": 2},
            actor="admin",
        ),
    ]


def team_cases() -> list[HttpCase]:
    team = "/teams/{team_id}"
    result = [
        request(
            "v9-team-create",
            "POST",
            "/teams",
            {"teamName": "鍚堟垚 Team", "teamCode": "DUP"},
            actor="admin",
            bind=(("team_id", "id"),),
        ),
        request(
            "v9-team-duplicate-code",
            "POST",
            "/teams",
            {"teamName": "Duplicate", "teamCode": "DUP"},
            actor="admin",
            bind=(("duplicate_team_id", "id"),),
        ),
        request("v9-team-get", "GET", team, actor="admin"),
        request("v9-team-empty-update", "PUT", team, {}, actor="admin"),
        request("v9-team-null-name", "PUT", team, {"teamName": None}, actor="admin"),
        request("v9-team-parent-self", "PUT", team, {"parentId": "{team_id}"}, actor="admin"),
        request(
            "v9-team-child-create",
            "POST",
            "/teams",
            {"teamName": "Child", "parentId": "{team_id}", "status": 0},
            actor="admin",
            bind=(("child_team_id", "id"),),
        ),
        request("v9-team-disabled-child-blocks", "DELETE", team, actor="admin"),
        request(
            "v9-team-children-page", "GET", "/teams/page?status=0&keyword=Child", actor="admin"
        ),
        request(
            "v9-team-member-add",
            "POST",
            team + "/members",
            ["{user_id}", "{reviewer_id}"],
            actor="admin",
        ),
        request("v9-team-member-existing", "POST", team + "/members", ["{user_id}"], actor="admin"),
        request(
            "v9-team-member-duplicate",
            "POST",
            team + "/members",
            ["{user_id}", "{user_id}"],
            actor="admin",
        ),
        request(
            "v9-team-member-leading-zero",
            "POST",
            team + "/members",
            ["0{user_id}", "{user_id}"],
            actor="admin",
        ),
        request("v9-team-members", "GET", team + "/members", actor="admin"),
        request("v9-team-members-head", "HEAD", team + "/members", actor="admin"),
        request(
            "v9-team-member-disabled-list",
            "GET",
            team + "/members",
            actor="admin",
            before_sql=(SqlAction("UPDATE kh_user SET status=0 WHERE id=%s", ("{user_id}",)),),
        ),
        request(
            "v9-team-member-softdeleted-list",
            "GET",
            team + "/members",
            actor="admin",
            before_sql=(SqlAction("UPDATE kh_user SET deleted=true WHERE id=%s", ("{user_id}",)),),
        ),
        request("v9-team-softdeleted-member-count", "GET", team, actor="admin"),
        request(
            "v9-team-softdeleted-member-add",
            "POST",
            team + "/members",
            ["{user_id}"],
            actor="admin",
        ),
        request(
            "v9-team-member-remove",
            "DELETE",
            team + "/members",
            ["{user_id}", MISSING],
            actor="admin",
        ),
        request(
            "v9-team-member-user-restore",
            "GET",
            team + "/members",
            actor="admin",
            before_sql=(
                SqlAction("UPDATE kh_user SET deleted=false,status=1 WHERE id=%s", ("{user_id}",)),
            ),
        ),
    ]
    for i, body in enumerate(
        (
            UNSET,
            None,
            {},
            "",
            "1",
            0,
            False,
            [],
            [1],
            [None],
            [["1"]],
            {"userIds": ["{user_id}"]},
            {"length": 0},
        )
    ):
        for method in ("POST", "DELETE"):
            result.append(
                request(f"v9-team-raw-{method}-{i}", method, team + "/members", body, actor="admin")
            )
    result += [
        request("v9-team-child-delete", "DELETE", "/teams/{child_team_id}", actor="admin"),
        request("v9-team-delete", "DELETE", team, actor="admin"),
        request("v9-team-deleted-get", "GET", team, actor="admin"),
        request("v9-team-deleted-members", "GET", team + "/members", actor="admin"),
    ]
    return result


def transport_cases() -> list[HttpCase]:
    result = []
    for actor in (None, "user", "admin"):
        for method in ("GET", "HEAD"):
            for i, query in enumerate(
                (
                    "",
                    "rootOnly=true",
                    "rootOnly=false",
                    "rootOnly=TRUE",
                    "rootOnly[]=true",
                    "rootOnly=true&rootOnly=false",
                )
            ):
                result.append(
                    request(
                        f"v9-tree-{actor}-{method}-{i}", method, "/teams/tree?" + query, actor=actor
                    )
                )
    for i, path in enumerate(
        (
            "/TEAMS/TREE",
            "/teams/%74ree",
            "/teams/tree/",
            "/teams/%E0%A4%A",
            "/teams/%ZZ",
            "/permissions/page/",
            "/permissions/%32",
            "/teams/1%2Fmembers",
        )
    ):
        result.append(request(f"v9-uri-{i}", "GET", path, actor="admin"))
    for i, form in enumerate(("userIds[]=1", "0=1&1=2", "permissionIds[]=1&permissionIds[]=2")):
        result.append(
            HttpCase(
                f"v9-member-form-{i}",
                "POST",
                "/teams/{duplicate_team_id}/members",
                form.encode().hex(),
                "application/x-www-form-urlencoded",
                "Bearer {admin_access}",
            )
        )
    for actor in (None, "user", "admin"):
        result.append(
            HttpCase(
                f"v9-parser-before-guard-{actor}",
                "POST",
                "/teams",
                b'{"teamName":'.hex(),
                "application/json",
                None if actor is None else "Bearer {" + actor + "_access}",
            )
        )
    result.append(request("v9-tree-wrong-method", "POST", "/teams/tree", {}, actor="admin"))
    result.append(
        request("v9-permissions-unknown", "GET", "/permissions/not/a/route", actor="admin")
    )
    for i, query_values in enumerate(({"keyword": "%_", "page": "1"}, {"pageSize": "101"})):
        result.append(
            request(
                f"v9-team-query-{i}", "GET", "/teams/page?" + urlencode(query_values), actor="admin"
            )
        )
    return result


def live_guard_cases() -> list[HttpCase]:
    return [
        request(
            "v9-auth-permission-read-failure",
            "GET",
            "/users/me/stats",
            actor="user",
            before_sql=(
                SqlAction(
                    "ALTER TABLE kh_permission RENAME COLUMN "
                    "permission_code TO synthetic_missing_permission_code"
                ),
            ),
        ),
        request(
            "v9-auth-permission-read-restored",
            "GET",
            "/auth/me",
            actor="user",
            before_sql=(
                SqlAction(
                    "ALTER TABLE kh_permission RENAME COLUMN "
                    "synthetic_missing_permission_code TO permission_code"
                ),
            ),
        ),
        request(
            "v9-admin-role-revoked",
            "GET",
            "/permissions/list",
            actor="admin",
            before_sql=(SqlAction("DELETE FROM kh_user_role WHERE user_id=%s", ("{admin_id}",)),),
        ),
        request(
            "v9-admin-role-restored",
            "GET",
            "/permissions/list",
            actor="admin",
            before_sql=(
                SqlAction(
                    "INSERT INTO kh_user_role(id,user_id,role_id) "
                    "VALUES(910000000000000501,%s,2000000000000000001)",
                    ("{admin_id}",),
                ),
            ),
        ),
    ]


def cases(mode: str) -> list[HttpCase]:
    previous = legacy_cases(mode)
    if mode != "default":
        return previous
    return (
        previous
        + authorization_cases()
        + dto_cases()
        + permission_cases()
        + team_cases()
        + transport_cases()
        + live_guard_cases()
    )
