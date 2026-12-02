"""Synthetic v7 request inputs; only the fixed original supplies observed outcomes."""

import json
from dataclasses import asdict, dataclass

MISSING = "900000000000000101"
TASK = f"/documents/reviews/tasks/{MISSING}"
PASSWORD = "synthetic-pass-7"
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
    )


def setup_cases() -> list[HttpCase]:
    result = []
    for index, actor in enumerate(("user", "reviewer", "admin", "empty", "live")):
        result.append(
            request(
                f"setup-register-{actor}",
                "POST",
                "/auth/register",
                {"username": f"v7-http-{actor}", "password": PASSWORD},
                bind=((actor + "_id", "userId"),),
            )
        )
        actions = [SqlAction("DELETE FROM kh_user_role WHERE user_id=%s", ("{" + actor + "_id}",))]
        roles = {"user": 3, "reviewer": 2, "admin": 1, "live": 2}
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
                {"username": f"v7-http-{actor}", "password": PASSWORD},
                bind=((actor + "_access", "accessToken"), (actor + "_refresh", "refreshToken")),
                before_sql=tuple(actions),
            )
        )
    return result


def routes() -> list[tuple[str, str, object]]:
    return [
        ("POST", "/auth/register", {}),
        ("POST", "/auth/login", {}),
        ("POST", "/auth/refresh", {}),
        ("GET", "/auth/me", UNSET),
        ("GET", "/auth/reviewer-ids", UNSET),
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
        ("POST", TASK + "/approve", {}),
        ("POST", TASK + "/reject", {"reviewComment": "synthetic"}),
        ("GET", f"/documents/{MISSING}", UNSET),
        ("PATCH", f"/documents/{MISSING}", {}),
        ("DELETE", f"/documents/{MISSING}", UNSET),
    ]


def authorization_cases() -> list[HttpCase]:
    result = []
    for actor in (None, "user", "reviewer", "admin", "empty"):
        for index, (method, path, body) in enumerate(routes()):
            result.append(request(f"route-{actor}-{index:02}", method, path, body, actor=actor))
    for action in ("register", "login", "refresh"):
        case = request(f"public-invalid-{action}", "POST", "/auth/" + action, {})
        result.append(HttpCase(**(asdict(case) | {"authorization": "Bearer invalid.synthetic"})))
    return result


def auth_dto_cases() -> list[HttpCase]:
    result = []
    values: list[object] = [None, 0, False, [], {}, "", " ", "valid"]
    fields = {
        "login": ("username", "password"),
        "register": ("username", "password", "email", "realName"),
        "refresh": ("refreshToken",),
    }
    for route, names in fields.items():
        base: dict[str, object] = {"username": "v7-dto-probe", "password": PASSWORD}
        if route == "refresh":
            base = {"refreshToken": "invalid.synthetic"}
        for field in names:
            missing = {key: value for key, value in base.items() if key != field}
            result.append(
                request(f"dto-{route}-{field}-missing", "POST", "/auth/" + route, missing)
            )
            for index, value in enumerate(values):
                result.append(
                    request(
                        f"dto-{route}-{field}-{index}",
                        "POST",
                        "/auth/" + route,
                        base | {field: value},
                    )
                )
        for index, body in enumerate(
            [
                {},
                {"z": 0, "2": 0, "1": 0},
                {"password": 1, "username": 1, "email": 1},
                {"__proto__": {"x": 1}, "constructor": {"x": 1}},
                {"unknown": None},
            ]
        ):
            result.append(request(f"dto-{route}-order-{index}", "POST", "/auth/" + route, body))
        for index, raw in enumerate(
            [b"", b" ", b"null", b"[]", b"[{}]", b"1", b"true", b'"x"', b"{"]
        ):
            result.append(
                HttpCase(
                    f"dto-{route}-root-{index}",
                    "POST",
                    "/auth/" + route,
                    raw.hex(),
                    "application/json",
                )
            )
    return result


def unicode_email_cases() -> list[HttpCase]:
    result = []
    passwords = [
        "12345",
        "123456",
        "😀" * 5,
        "😀" * 6,
        "a\ufe0f" * 5,
        "a\ufe0f" * 6,
        "a\u0301" * 3,
        "a\u0301" * 2,
        "\ud800" * 6,
        "\udc00" * 6,
        "\ufe0f" * 6,
        "\0" * 6,
        " " * 6,
    ]
    for index, value in enumerate(passwords):
        result.append(
            request(
                f"password-unicode-{index}",
                "POST",
                "/auth/register",
                {"username": f"v7-password-{index}", "password": value},
            )
        )
    emails: list[object] = [
        None,
        "",
        1,
        "a@example.com",
        "a@localhost",
        "a@localhost.local",
        "a@-x.com",
        "a@x_.com",
        "a+b@example.com",
        "a..b@example.com",
        '"a b"@example.com',
        "Name <a@example.com>",
        "用户@例子.公司",
        "ü@example.com",
        "a@[127.0.0.1]",
        "a@x.c",
        "a@x.123",
        " a@example.com",
        "a@example.com ",
        "a" * 65 + "@example.com",
        "a@" + "b" * 64 + ".com",
        "a" * 64 + "@" + "b" * 63 + "." + "c" * 63 + "." + "d" * 61 + ".com",
    ]
    for index, email in enumerate(emails):
        result.append(
            request(
                f"email-{index}",
                "POST",
                "/auth/register",
                {"username": f"v7-email-{index}", "password": PASSWORD, "email": email},
            )
        )
    return result


def bearer_cases() -> list[HttpCase]:
    templates = [
        "",
        "Bearer",
        "Bearer ",
        "Basic {user_access}",
        "bearer {user_access}",
        "BEARER {user_access}",
        "Bearer  {user_access}",
        "Bearer\t{user_access}",
        " Bearer {user_access}",
        "Bearer {user_access} trailing",
        "junk Bearer {user_access}",
        "Bearer {user_access},junk",
        "Bearer {user_refresh}",
        "Bearer {expired}",
        "Bearer {wrong_signature}",
        "Bearer {no_type}",
        "Bearer {null_sub}",
        "Bearer {missing_sub}",
        "Bearer {number_sub}",
        "Bearer {object_sub}",
        "Bearer {array_sub}",
        "Bearer {missing_user}",
        "Bearer {false_sub}",
        "Bearer {string_payload}",
        "Bearer {wrong_claimed_roles}",
    ]
    result = [
        HttpCase(f"bearer-{index}", "GET", "/auth/me", authorization=value)
        for index, value in enumerate(templates)
    ]
    result.extend(
        [
            HttpCase(
                "bearer-duplicate-valid-first",
                "GET",
                "/auth/me",
                authorization="Bearer {user_access}",
                headers=(("Authorization", "Bearer invalid"),),
            ),
            HttpCase(
                "bearer-duplicate-invalid-first",
                "GET",
                "/auth/me",
                authorization="Bearer invalid",
                headers=(("Authorization", "Bearer {user_access}"),),
            ),
            HttpCase("bearer-query-only", "GET", "/auth/me?access_token={user_access}"),
        ]
    )
    return result


def precedence_cases() -> list[HttpCase]:
    result = []
    targets = [
        ("POST", "/documents", b'{"title":1}'),
        ("POST", TASK + "/approve", b'{"reviewerId":null,"reviewComment":1}'),
        ("POST", "/documents/reviews/tasks/%ZZ/approve", b'{"reviewComment":1}'),
        ("POST", "/documents/reviews/tasks/%ZZ/approve", b"{"),
        ("PATCH", "/documents/%C3%28", b"{"),
        ("POST", "/unknown", b"{"),
        ("PUT", "/auth/login", b"{"),
        ("GET", "/auth/me", b"{"),
        ("POST", "/documents/upload/parse", b"--broken"),
    ]
    for actor in (None, "user", "reviewer"):
        for index, (method, path, raw) in enumerate(targets):
            content_type = (
                "multipart/form-data; boundary=synthetic" if index == 8 else "application/json"
            )
            result.append(
                HttpCase(
                    f"precedence-{actor}-{index}",
                    method,
                    path,
                    raw.hex(),
                    content_type,
                    None if actor is None else "Bearer {" + actor + "_access}",
                )
            )
    return result


def routing_cases() -> list[HttpCase]:
    result = []
    paths = [
        "/AUTH/ME",
        "/auth/me/",
        "/auth//me",
        "/%61uth/me",
        "/auth/%6de",
        "/auth/%ZZ",
        "/unknown",
        "/documents/%ZZ",
        "/documents/%C3%28",
        "/documents/%72eviews/tasks",
        "/documents/reviews/%74asks",
        "/documents/a%2Fb/reviews/current",
        "/documents/%2531/reviews/current",
        "/documents/%25/reviews/current",
    ]
    for actor in (None, "reviewer"):
        for index, path in enumerate(paths):
            result.append(request(f"routing-{actor}-{index}", "GET", path, actor=actor))
        for method, path in [
            ("HEAD", "/auth/me"),
            ("HEAD", "/documents/reviews/tasks/pending-count"),
            ("OPTIONS", "/auth/me"),
            ("OPTIONS", "/documents"),
            ("PUT", "/auth/login"),
            ("GET", "/auth/register"),
        ]:
            result.append(request(f"method-{actor}-{method}-{path}", method, path, actor=actor))
    return result


def decision_cases() -> list[HttpCase]:
    result = []
    for action in ("approve", "reject"):
        for index, body in enumerate(
            [
                {},
                {"reviewComment": None},
                {"reviewComment": ""},
                {"reviewComment": " "},
                {"reviewComment": 1},
                {"reviewerId": None},
                {"reviewerName": None},
                {"reviewerName": 1, "reviewerId": 1, "reviewComment": 1},
            ]
        ):
            result.append(
                request(
                    f"decision-{action}-{index}",
                    "POST",
                    TASK + "/" + action,
                    body,
                    actor="reviewer",
                )
            )
    return result


def login_flow_cases() -> list[HttpCase]:
    return [
        request(
            "flow-login-wrong-password",
            "POST",
            "/auth/login",
            {"username": "v7-http-user", "password": "wrong"},
        ),
        request(
            "flow-login-missing-user",
            "POST",
            "/auth/login",
            {"username": "v7-no-such-user", "password": PASSWORD},
        ),
        request(
            "flow-register-duplicate",
            "POST",
            "/auth/register",
            {"username": "v7-http-user", "password": PASSWORD},
        ),
        request("flow-me", "GET", "/auth/me", actor="user"),
        request(
            "flow-refresh",
            "POST",
            "/auth/refresh",
            {"refreshToken": "{user_refresh}"},
            bind=(("renewed_access", "accessToken"), ("renewed_refresh", "refreshToken")),
        ),
        request("flow-renewed-me", "GET", "/auth/me", actor="renewed"),
        request(
            "flow-access-as-refresh", "POST", "/auth/refresh", {"refreshToken": "{user_access}"}
        ),
        request("flow-bad-refresh", "POST", "/auth/refresh", {"refreshToken": "invalid.synthetic"}),
        HttpCase(
            "flow-claim-roles-ignored",
            "GET",
            "/auth/reviewer-ids",
            authorization="Bearer {wrong_claimed_roles}",
        ),
        request(
            "flow-login-disabled-before-password",
            "POST",
            "/auth/login",
            {"username": "v7-http-live", "password": "wrong"},
            before_sql=(SqlAction("UPDATE kh_user SET status=0 WHERE id=%s", ("{live_id}",)),),
        ),
        request(
            "flow-refresh-disabled", "POST", "/auth/refresh", {"refreshToken": "{live_refresh}"}
        ),
        request(
            "flow-login-restored",
            "POST",
            "/auth/login",
            {"username": "v7-http-live", "password": PASSWORD},
            before_sql=(SqlAction("UPDATE kh_user SET status=1 WHERE id=%s", ("{live_id}",)),),
        ),
    ]


def live_cases() -> list[HttpCase]:
    result = [request("live-me", "GET", "/auth/me", actor="live")]
    changes = [
        ("disabled", "UPDATE kh_user SET status=0 WHERE id=%s", ("{live_id}",)),
        ("reenabled", "UPDATE kh_user SET status=1 WHERE id=%s", ("{live_id}",)),
        ("deleted", "UPDATE kh_user SET deleted=true WHERE id=%s", ("{live_id}",)),
        ("undeleted", "UPDATE kh_user SET deleted=false WHERE id=%s", ("{live_id}",)),
        (
            "rename",
            "UPDATE kh_user SET username='v7-http-live-new',real_name='' WHERE id=%s",
            ("{live_id}",),
        ),
    ]
    for name, statement, params in changes:
        result.append(
            request(
                "live-" + name,
                "GET",
                "/auth/me",
                actor="live",
                before_sql=(SqlAction(statement, params),),
            )
        )
    result.extend(
        [
            request(
                "live-role-disabled",
                "GET",
                "/documents/reviews/tasks",
                actor="live",
                before_sql=(
                    SqlAction("UPDATE kh_role SET status=0 WHERE role_code='ROLE_REVIEWER'"),
                ),
            ),
            request("reviewer-ids-disabled-role", "GET", "/auth/reviewer-ids", actor="admin"),
            request(
                "live-role-restored",
                "GET",
                "/documents/reviews/tasks",
                actor="live",
                before_sql=(
                    SqlAction("UPDATE kh_role SET status=1 WHERE role_code='ROLE_REVIEWER'"),
                ),
            ),
            request(
                "live-role-removed",
                "GET",
                "/documents/reviews/tasks",
                actor="live",
                before_sql=(
                    SqlAction("DELETE FROM kh_user_role WHERE user_id=%s", ("{live_id}",)),
                ),
            ),
            request("live-role-empty-still-authenticated", "GET", "/auth/me", actor="live"),
        ]
    )
    return result


def workflow_cases(*, no_review: bool = False) -> list[HttpCase]:
    doc = "/documents/{workflow_doc}"
    result = [
        request(
            "workflow-create",
            "POST",
            "/documents",
            {"title": "v7-http-flow", "content": "synthetic"},
            actor="user",
            bind=(("workflow_doc", "id"), ("workflow_content", "contentId")),
        ),
        request("workflow-other-user-read", "GET", doc, actor="empty"),
        request("workflow-patch-other-user", "PATCH", doc, {"remark": "other user"}, actor="empty"),
        request("workflow-publish", "PUT", doc + "/publish", actor="user"),
    ]
    if not no_review:
        result.extend(
            [
                request(
                    "workflow-current",
                    "GET",
                    doc + "/reviews/current",
                    actor="user",
                    bind=(("workflow_review", "id"),),
                ),
                request(
                    "workflow-user-approve-forbidden",
                    "POST",
                    "/documents/reviews/tasks/{workflow_review}/approve",
                    {},
                    actor="user",
                ),
                request(
                    "workflow-reviewer-approve",
                    "POST",
                    "/documents/reviews/tasks/{workflow_review}/approve",
                    {},
                    actor="reviewer",
                ),
                request("workflow-history", "GET", doc + "/reviews/history", actor="empty"),
            ]
        )
    result.extend(
        [
            request("workflow-archive", "PUT", doc + "/archive", actor="empty"),
            request("workflow-publish-archived", "PUT", doc + "/publish", actor="empty"),
            request("workflow-save-draft", "PUT", doc + "/save-draft", actor="empty"),
            request("workflow-delete-other-user", "DELETE", doc, actor="empty"),
            request("workflow-deleted", "GET", doc, actor="user"),
        ]
    )
    return result


def cases(mode: str) -> list[HttpCase]:
    if mode == "no-review":
        return setup_cases() + workflow_cases(no_review=True)
    return (
        setup_cases()
        + authorization_cases()
        + auth_dto_cases()
        + unicode_email_cases()
        + bearer_cases()
        + precedence_cases()
        + routing_cases()
        + decision_cases()
        + login_flow_cases()
        + live_cases()
        + workflow_cases()
    )
