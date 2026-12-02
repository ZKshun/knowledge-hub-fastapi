"""Bounded requests for all 41 v8 operations; no expected status/body is encoded."""

import gzip
import io
import json
from dataclasses import asdict, dataclass

from scripts.legacy_v8.http_dto_cases import specifications

MISSING = "900000000000000101"
PASSWORD = "synthetic-pass-8"
UNSET = object()


@dataclass(frozen=True, slots=True)
class SqlAction:
    statement: str
    parameters: tuple[str | int | None, ...] = ()


@dataclass(frozen=True, slots=True)
class HttpCase:
    name: str
    method: str
    path: str
    body_hex: str = ""
    content_type: str | None = None
    authorization: str | None = None
    bind: tuple[tuple[str, str], ...] = ()
    before_sql: tuple[SqlAction, ...] = ()
    headers: tuple[tuple[str, str], ...] = ()
    redis_bind: tuple[tuple[str, str], ...] = ()

    def record(self) -> dict[str, object]:
        return asdict(self)


def request(
    name: str,
    method: str,
    path: str,
    body: object = UNSET,
    *,
    actor: str | None = None,
    bind: tuple[tuple[str, str], ...] = (),
    before_sql: tuple[SqlAction, ...] = (),
    redis_bind: tuple[tuple[str, str], ...] = (),
) -> HttpCase:
    raw = b"" if body is UNSET else json.dumps(body, ensure_ascii=True).encode()
    return HttpCase(
        name,
        method,
        path,
        raw.hex(),
        "application/json" if raw else None,
        None if actor is None else "Bearer {" + actor + "_access}",
        bind,
        before_sql,
        redis_bind=redis_bind,
    )


def setup_cases() -> list[HttpCase]:
    result = []
    for index, actor in enumerate(("user", "reviewer", "admin", "empty", "live")):
        result.append(
            request(
                f"setup-register-{actor}",
                "POST",
                "/auth/register",
                {"username": f"v8-http-{actor}", "password": PASSWORD},
                bind=((actor + "_id", "userId"),),
            )
        )
        actions = [SqlAction("DELETE FROM kh_user_role WHERE user_id=%s", ("{" + actor + "_id}",))]
        roles = {"user": 3, "reviewer": 2, "admin": 1, "live": 1}
        if actor in roles:
            actions.append(
                SqlAction(
                    "INSERT INTO kh_user_role(id,user_id,role_id) VALUES(%s,%s,%s)",
                    (
                        str(900000000000000201 + index),
                        "{" + actor + "_id}",
                        str(2000000000000000000 + roles[actor]),
                    ),
                )
            )
        result.append(
            request(
                f"setup-login-{actor}",
                "POST",
                "/auth/login",
                {"username": f"v8-http-{actor}", "password": PASSWORD},
                bind=((actor + "_access", "accessToken"), (actor + "_refresh", "refreshToken")),
                before_sql=tuple(actions),
            )
        )
    return result


def routes() -> list[tuple[str, str, object]]:
    task = f"/documents/reviews/tasks/{MISSING}"
    return [
        ("POST", "/auth/register", {}),
        ("POST", "/auth/login", {}),
        ("POST", "/auth/refresh", {}),
        ("GET", "/auth/me", UNSET),
        ("GET", "/auth/reviewer-ids", UNSET),
        ("GET", "/auth/verify-email", UNSET),
        ("POST", "/auth/password/reset/send-code", {}),
        ("POST", "/auth/password/reset", {}),
        ("POST", "/auth/logout", UNSET),
        ("PUT", "/users/me", {}),
        ("GET", "/users/me/stats", UNSET),
        ("PUT", "/users/password/change", {}),
        ("GET", "/users/page", UNSET),
        ("GET", f"/users/{MISSING}", UNSET),
        ("POST", "/users", {}),
        ("PUT", f"/users/{MISSING}", {}),
        ("DELETE", f"/users/{MISSING}", UNSET),
        ("PUT", f"/users/{MISSING}/password/reset", {}),
        ("GET", f"/users/{MISSING}/roles", UNSET),
        ("PUT", f"/users/{MISSING}/roles", {}),
        ("GET", "/roles/list", UNSET),
        ("GET", f"/roles/{MISSING}", UNSET),
        ("POST", "/roles", {}),
        ("PUT", f"/roles/{MISSING}", {}),
        ("DELETE", f"/roles/{MISSING}", UNSET),
        ("POST", "/documents", {}),
        ("POST", "/documents/upload/parse", UNSET),
        ("GET", "/documents/reviews/tasks", UNSET),
        ("GET", "/documents/reviews/tasks/pending-count", UNSET),
        ("GET", "/documents", UNSET),
        ("PUT", f"/documents/{MISSING}/publish", UNSET),
        ("PUT", f"/documents/{MISSING}/archive", UNSET),
        ("PUT", f"/documents/{MISSING}/save-draft", UNSET),
        ("POST", f"/documents/{MISSING}/reviews/submit", UNSET),
        ("GET", f"/documents/{MISSING}/reviews/current", UNSET),
        ("GET", f"/documents/{MISSING}/reviews/history", UNSET),
        ("POST", task + "/approve", {}),
        ("POST", task + "/reject", {"reviewComment": "synthetic"}),
        ("GET", f"/documents/{MISSING}", UNSET),
        ("PATCH", f"/documents/{MISSING}", {}),
        ("DELETE", f"/documents/{MISSING}", UNSET),
    ]


def authorization_cases() -> list[HttpCase]:
    result = [
        request(f"route-{actor}-{i:02}", method, path, body, actor=actor)
        for actor in (None, "user", "reviewer", "admin", "empty")
        for i, (method, path, body) in enumerate(routes())
    ]
    for i, (method, path, body) in enumerate(routes()[:9]):
        case = request(f"auth-invalid-token-{i}", method, path, body)
        result.append(HttpCase(**(asdict(case) | {"authorization": "Bearer invalid.synthetic"})))
    return result


def dto_cases() -> list[HttpCase]:
    result = []
    for spec in specifications():
        if spec.query:
            continue
        roots: tuple[object, ...] = (
            None,
            [],
            0,
            {},
            {"unknown": 1},
            dict.fromkeys(spec.fields, {}),
        )
        for i, value in enumerate(roots):
            result.append(
                request(f"dto-{spec.name}-{i}", spec.method, spec.path, value, actor=spec.actor)
            )
    query_strings = (
        "",
        "page=&pageSize=",
        "page=0&pageSize=101",
        "page=1.5&status=1.5",
        "page=1e1&pageSize=2&status=9",
        "page=+&status=",
        "page=1&page=2",
        "page[]=1",
        "keyword[]=a",
        "unknown=x",
        "keyword=%25_",
        "roleCode=ROLE_USER",
        "status=null",
        "page=Infinity",
        "status=0x10",
    )
    for i, query in enumerate(query_strings):
        result.append(request(f"query-users-{i}", "GET", "/users/page?" + query, actor="admin"))
    statuses: tuple[object, ...] = (None, False, 0, 9, 1.5, "1", "", [], {}, [1])
    for i, value in enumerate(statuses):
        result.append(
            request(
                f"role-status-{i}", "PUT", f"/roles/{MISSING}", {"status": value}, actor="admin"
            )
        )
    return result


def transport_cases() -> list[HttpCase]:
    result = []
    for actor in (None, "user", "admin"):
        for i, (method, path, body) in enumerate(
            (
                ("POST", "/users", b"{"),
                ("PUT", "/users/%ZZ", b"{}"),
                ("PUT", "/users/%ZZ", b"{"),
                ("PUT", "/roles/%C3%28", b"{}"),
                ("POST", "/auth/logout", b"{"),
                ("GET", "/auth/verify-email", b"{"),
            )
        ):
            result.append(
                HttpCase(
                    f"precedence-{actor}-{i}",
                    method,
                    path,
                    body.hex(),
                    "application/json",
                    None if actor is None else "Bearer {" + actor + "_access}",
                )
            )
    paths = (
        "/users/me",
        "/users/me/stats",
        "/users/page",
        "/roles/list",
        "/USERS/PAGE",
        "/users/page/",
        "/%75sers/page",
        "/users/%70age",
        "/roles/%6cist",
        "/users/a%2Fb",
        "/users/%2531",
        "/users//page",
    )
    for i, path in enumerate(paths):
        result.append(request(f"routing-{i}", "GET", path, actor="admin"))
    for method in ("GET", "HEAD", "OPTIONS", "PATCH"):
        result.append(request(f"method-{method}", method, "/users/page", actor="admin"))
    for i, query in enumerate(
        (
            "",
            "token=",
            "token=a&token=b",
            "token[]=a&token[]=b",
            "token[x]=a",
            "unknown=x",
            "token=%20",
            "token=%E4%B8%AD",
            "token=undefined",
            "token=__proto__",
        )
    ):
        result.append(request(f"verify-query-{i}", "GET", "/auth/verify-email?" + query))
    for i, form_body in enumerate(
        (
            "roleCodes[]=ROLE_USER&roleCodes[]=ROLE_REVIEWER",
            "roleCodes=ROLE_USER&roleCodes=ROLE_USER",
            "roleCodes[0]=ROLE_USER",
            "roleCodes[2]=ROLE_USER",
            "roleCodes[x]=ROLE_USER",
            "roleCodes=",
        )
    ):
        result.append(
            HttpCase(
                f"form-role-array-{i}",
                "PUT",
                f"/users/{MISSING}/roles",
                form_body.encode().hex(),
                "application/x-www-form-urlencoded",
                "Bearer {admin_access}",
            )
        )
    with io.BytesIO() as buffer:
        with gzip.GzipFile(fileobj=buffer, mode="wb", filename="", mtime=0) as compressed:
            compressed.write(b'{"unknown":1}')
        gzip_body = buffer.getvalue()
    result.extend(
        [
            HttpCase(
                "body-gzip-users",
                "POST",
                "/users",
                gzip_body.hex(),
                "application/json",
                "Bearer {admin_access}",
                headers=(("Content-Encoding", "gzip"),),
            ),
            HttpCase(
                "body-bad-gzip-public",
                "POST",
                "/auth/password/reset/send-code",
                b"broken".hex(),
                "application/json",
                headers=(("Content-Encoding", "gzip"),),
            ),
            HttpCase(
                "body-large-before-jwt",
                "POST",
                "/users",
                (b'{"x":"' + b"x" * 102400 + b'"}').hex(),
                "application/json",
            ),
            HttpCase(
                "body-large-logout",
                "POST",
                "/auth/logout",
                (b'{"x":"' + b"x" * 102400 + b'"}').hex(),
                "application/json",
                "Bearer {user_access}",
            ),
        ]
    )
    return result


def management_cases() -> list[HttpCase]:
    user = "/users/{managed_id}"
    role = "/roles/{managed_role}"
    return [
        request(
            "manage-role-create",
            "POST",
            "/roles",
            {"roleName": "Synthetic role", "roleCode": "ROLE_V8_HTTP"},
            actor="admin",
            bind=(("managed_role", "id"),),
        ),
        request("manage-role-get", "GET", role, actor="admin"),
        request("manage-role-list", "GET", "/roles/list", actor="admin"),
        request("manage-role-empty-update", "PUT", role, {}, actor="admin"),
        request(
            "manage-user-create",
            "POST",
            "/users",
            {
                "username": "v8-managed",
                "password": PASSWORD,
                "email": "shared-v8@example.invalid",
                "roleCodes": [],
            },
            actor="admin",
            bind=(("managed_id", "id"),),
        ),
        request("manage-user-get", "GET", user, actor="admin"),
        request("manage-user-leading-zero", "GET", "/users/0{managed_id}", actor="admin"),
        request(
            "manage-user-roles-leading-zero", "GET", "/users/0{managed_id}/roles", actor="admin"
        ),
        request(
            "manage-user-update",
            "PUT",
            user,
            {"realName": "合成", "avatar": "not-a-url"},
            actor="admin",
        ),
        request("manage-user-empty-update", "PUT", user, {}, actor="admin"),
        request("manage-user-null-status", "PUT", user, {"status": None}, actor="admin"),
        request(
            "manage-roles-duplicate",
            "PUT",
            user + "/roles",
            {"roleCodes": ["ROLE_USER", "ROLE_USER"]},
            actor="admin",
        ),
        request(
            "manage-roles-set",
            "PUT",
            user + "/roles",
            {"roleCodes": ["ROLE_V8_HTTP", "ROLE_USER"]},
            actor="admin",
        ),
        request("manage-role-bound-delete", "DELETE", role, actor="admin"),
        request("manage-role-disable", "PUT", role, {"status": 0}, actor="admin"),
        request("manage-role-disabled-list", "GET", "/roles/list", actor="admin"),
        request("manage-role-disabled-get", "GET", role, actor="admin"),
        request(
            "manage-roles-disabled",
            "PUT",
            user + "/roles",
            {"roleCodes": ["ROLE_V8_HTTP"]},
            actor="admin",
        ),
        request(
            "manage-user-page", "GET", "/users/page?roleCode=ROLE_V8_HTTP&pageSize=2", actor="admin"
        ),
        request(
            "manage-duplicate-email",
            "POST",
            "/users",
            {
                "username": "v8-duplicate-email",
                "password": PASSWORD,
                "email": "shared-v8@example.invalid",
            },
            actor="admin",
        ),
        request(
            "manage-register-duplicate-email",
            "POST",
            "/auth/register",
            {
                "username": "v8-register-same-email",
                "password": PASSWORD,
                "email": "shared-v8@example.invalid",
            },
        ),
        request(
            "manage-user-reset",
            "PUT",
            user + "/password/reset",
            {"newPassword": "changed-pass-8"},
            actor="admin",
        ),
        request(
            "manage-user-new-login",
            "POST",
            "/auth/login",
            {"username": "v8-managed", "password": "changed-pass-8"},
            bind=(("managed_access", "accessToken"),),
        ),
        request("manage-user-delete", "DELETE", user, actor="admin"),
        request("manage-user-deleted-token", "GET", "/auth/me", actor="managed"),
        request("manage-role-softdeleted-bound", "DELETE", role, actor="admin"),
        request(
            "manage-role-unused-create",
            "POST",
            "/roles",
            {"roleName": "Unused", "roleCode": "ROLE_V8_UNUSED"},
            actor="admin",
            bind=(("unused_role", "id"),),
        ),
        request("manage-role-unused-delete", "DELETE", "/roles/{unused_role}", actor="admin"),
        request(
            "manage-user-failed-roles",
            "POST",
            "/users",
            {
                "username": "v8-invalid-role",
                "password": PASSWORD,
                "roleCodes": ["ROLE_DOES_NOT_EXIST"],
            },
            actor="admin",
        ),
    ]


def email_cases(*, verified_mode: bool) -> list[HttpCase]:
    email = "mail-v8@example.invalid"
    result = [
        request(
            "email-register",
            "POST",
            "/auth/register",
            {"username": "v8-mail", "password": PASSWORD, "email": email},
            bind=(("mail_id", "userId"),),
            redis_bind=(("activation_token", "email:activation:user:{mail_id}"),)
            if verified_mode
            else (),
        ),
        request(
            "email-login-before-activation",
            "POST",
            "/auth/login",
            {"username": "v8-mail", "password": PASSWORD},
        ),
    ]
    if verified_mode:
        result += [
            request(
                "email-login-enabled-unverified",
                "POST",
                "/auth/login",
                {"username": "v8-mail", "password": PASSWORD},
                before_sql=(SqlAction("UPDATE kh_user SET status=1 WHERE id=%s", ("{mail_id}",)),),
            ),
            request("email-verify", "GET", "/auth/verify-email?token={activation_token}"),
            request("email-verify-reused", "GET", "/auth/verify-email?token={activation_token}"),
        ]
    result += [
        request(
            "email-login",
            "POST",
            "/auth/login",
            {"username": "v8-mail", "password": PASSWORD},
            bind=(("mail_access", "accessToken"), ("mail_refresh", "refreshToken")),
        ),
        request(
            "email-send-code",
            "POST",
            "/auth/password/reset/send-code",
            {"email": email},
            redis_bind=(("reset_code", "password:reset:code:" + email),),
        ),
        request("email-send-cooldown", "POST", "/auth/password/reset/send-code", {"email": email}),
        request(
            "email-reset-space-code",
            "POST",
            "/auth/password/reset",
            {"email": email, "code": " {reset_code} ", "newPassword": "reset-pass-8"},
        ),
        request(
            "email-reset",
            "POST",
            "/auth/password/reset",
            {"email": email, "code": "{reset_code}", "newPassword": "reset-pass-8"},
        ),
        request(
            "email-reset-reused",
            "POST",
            "/auth/password/reset",
            {"email": email, "code": "{reset_code}", "newPassword": "reset-pass-8"},
        ),
        request("email-old-token-after-reset", "GET", "/auth/me", actor="mail"),
        request("email-logout", "POST", "/auth/logout", actor="mail"),
        request("email-old-token-after-logout", "GET", "/auth/me", actor="mail"),
        request(
            "email-old-password",
            "POST",
            "/auth/login",
            {"username": "v8-mail", "password": PASSWORD},
        ),
        request(
            "email-new-password",
            "POST",
            "/auth/login",
            {"username": "v8-mail", "password": "reset-pass-8"},
        ),
        request(
            "email-case-sensitive-pg",
            "POST",
            "/auth/password/reset/send-code",
            {"email": "MAIL-V8@example.invalid"},
        ),
    ]
    return result


def live_cases() -> list[HttpCase]:
    result = []
    changes = (
        ("status", 0),
        ("status", 1),
        ("email_verified", 0),
        ("email_verified", 1),
        ("deleted", 1),
        ("deleted", 0),
    )
    for i, (field, value) in enumerate(changes):
        statement = f"UPDATE kh_user SET {field}=%s WHERE id=%s"
        if field == "deleted":
            statement = "UPDATE kh_user SET deleted=(%s=1) WHERE id=%s"
        result.append(
            request(
                f"live-state-{i}",
                "GET",
                "/users/page",
                actor="live",
                before_sql=(SqlAction(statement, (value, "{live_id}")),),
            )
        )
    result.append(
        request(
            "live-role-revoked",
            "GET",
            "/users/page",
            actor="live",
            before_sql=(SqlAction("DELETE FROM kh_user_role WHERE user_id=%s", ("{live_id}",)),),
        )
    )
    result.append(request("live-jwt-without-role", "GET", "/users/me/stats", actor="live"))
    return result


def current_user_cases() -> list[HttpCase]:
    return [
        request(
            "current-profile",
            "PUT",
            "/users/me",
            {"realName": "合成资料", "avatar": "raw-avatar", "email": "profile-v8@example.invalid"},
            actor="user",
        ),
        request("current-auth-shape", "GET", "/auth/me", actor="user"),
        request("current-management-shape", "GET", "/users/{user_id}", actor="admin"),
        request(
            "current-password-wrong",
            "PUT",
            "/users/password/change",
            {"oldPassword": "wrong", "newPassword": "current-new-pass-8"},
            actor="user",
        ),
        request(
            "current-password-change",
            "PUT",
            "/users/password/change",
            {"oldPassword": PASSWORD, "newPassword": "current-new-pass-8"},
            actor="user",
        ),
        request("current-old-token", "GET", "/auth/me", actor="user"),
        request("current-old-refresh", "POST", "/auth/refresh", {"refreshToken": "{user_refresh}"}),
        request(
            "current-new-login",
            "POST",
            "/auth/login",
            {"username": "v8-http-user", "password": "current-new-pass-8"},
        ),
    ]


def workflow_cases(*, no_review: bool) -> list[HttpCase]:
    doc = "/documents/{workflow_doc}"
    result = [
        request(
            "workflow-create",
            "POST",
            "/documents",
            {"title": "v8-http-flow", "content": "synthetic"},
            actor="user",
            bind=(("workflow_doc", "id"),),
        ),
        request("workflow-other-user-read", "GET", doc, actor="empty"),
        request("workflow-patch", "PATCH", doc, {"remark": "other user"}, actor="empty"),
        request("workflow-publish", "PUT", doc + "/publish", actor="user"),
    ]
    if not no_review:
        result += [
            request(
                "workflow-current",
                "GET",
                doc + "/reviews/current",
                actor="user",
                bind=(("workflow_review", "id"),),
            ),
            request(
                "workflow-approve",
                "POST",
                "/documents/reviews/tasks/{workflow_review}/approve",
                {},
                actor="reviewer",
            ),
            request("workflow-history", "GET", doc + "/reviews/history", actor="empty"),
        ]
    result += [
        request("workflow-stats", "GET", "/users/me/stats", actor="user"),
        request("workflow-archive", "PUT", doc + "/archive", actor="empty"),
        request("workflow-save-draft", "PUT", doc + "/save-draft", actor="empty"),
        request("workflow-delete", "DELETE", doc, actor="empty"),
        request("workflow-deleted", "GET", doc, actor="user"),
    ]
    return result


def cases(mode: str) -> list[HttpCase]:
    if mode == "email-verify":
        return setup_cases() + email_cases(verified_mode=True)
    if mode == "no-review":
        return setup_cases() + workflow_cases(no_review=True)
    if mode != "default":
        raise ValueError("Historical regression inputs require a separately reviewed recipe")
    return (
        setup_cases()
        + authorization_cases()
        + dto_cases()
        + transport_cases()
        + management_cases()
        + email_cases(verified_mode=False)
        + live_cases()
        + current_user_cases()
        + workflow_cases(no_review=False)
    )
