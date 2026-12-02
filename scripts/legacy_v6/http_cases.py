"""Finite synthetic v6 HTTP inputs; expected results come only from original capture."""

import json
from dataclasses import asdict, dataclass
from urllib.parse import urlencode


@dataclass(frozen=True, slots=True)
class HttpCase:
    name: str
    method: str
    path: str
    body_hex: str = ""
    content_type: str | None = None
    bind: tuple[tuple[str, str], ...] = ()

    def record(self) -> dict[str, object]:
        return asdict(self)


def request(
    name: str,
    method: str,
    path: str,
    body: object = None,
    *,
    bind: tuple[tuple[str, str], ...] = (),
) -> HttpCase:
    raw = b"" if body is None else json.dumps(body, ensure_ascii=True).encode()
    return HttpCase(name, method, path, raw.hex(), "application/json" if raw else None, bind)


MISSING = "900000000000000101"
TASK = f"/documents/reviews/tasks/{MISSING}"
QUERY = "/documents/reviews/tasks"


def workflow() -> list[HttpCase]:
    doc = "/documents/{doc}"
    review = "/documents/reviews/tasks/{review}"
    return [
        request("initial-count", "GET", QUERY + "/pending-count"),
        request("missing-current", "GET", f"/documents/{MISSING}/reviews/current"),
        request("missing-history", "GET", f"/documents/{MISSING}/reviews/history"),
        request(
            "create-draft",
            "POST",
            "/documents",
            {"title": "v6-http", "content": "synthetic"},
            bind=(("doc", "id"), ("content", "contentId")),
        ),
        request("detail-draft", "GET", doc),
        request("document-page", "GET", "/documents?title=v6-http"),
        request("submit", "POST", doc + "/reviews/submit"),
        request("current-first", "GET", doc + "/reviews/current", bind=(("review", "id"),)),
        request("history-first", "GET", doc + "/reviews/history"),
        request("count-one", "GET", QUERY + "/pending-count"),
        request("tasks-pending", "GET", QUERY),
        request("patch-pending-metadata", "PATCH", doc, {"remark": "metadata only"}),
        request("patch-pending-title", "PATCH", doc, {"title": "blocked"}),
        request("patch-pending-content-null", "PATCH", doc, {"content": None}),
        request("approve-empty", "POST", review + "/approve", {}),
        request("approve-repeat", "POST", review + "/approve", {}),
        request("current-after-approve", "GET", doc + "/reviews/current"),
        request("history-approved", "GET", doc + "/reviews/history"),
        request("archive", "PUT", doc + "/archive"),
        request("save-draft-archived", "PUT", doc + "/save-draft"),
        request("patch-archived-content", "PATCH", doc, {"content": "archived content"}),
        request("publish-archived", "PUT", doc + "/publish"),
        request("save-draft", "PUT", doc + "/save-draft"),
        request("publish-draft", "PUT", doc + "/publish"),
        request("current-second", "GET", doc + "/reviews/current", bind=(("review2", "id"),)),
        request(
            "reject-whitespace",
            "POST",
            "/documents/reviews/tasks/{review2}/reject",
            {"reviewComment": " \t\ufeff"},
        ),
        request(
            "reject",
            "POST",
            "/documents/reviews/tasks/{review2}/reject",
            {"reviewComment": "  revise  ", "reviewerName": "", "reviewerId": None},
        ),
        request("history-rejected", "GET", doc + "/reviews/history"),
        request("delete-draft", "DELETE", doc),
        request("deleted-detail", "GET", doc),
        request("deleted-history", "GET", doc + "/reviews/history"),
        request("upload-missing-file", "POST", "/documents/upload/parse"),
    ]


def query_cases() -> list[HttpCase]:
    result = []
    for index, status in enumerate(
        ["pending", "approved", "rejected", "", " ", "Pending", "0", "other"]
    ):
        result.append(
            request(f"query-status-{index}", "GET", QUERY + "?" + urlencode({"status": status}))
        )
    for field in ("page", "pageSize"):
        for index, value in enumerate(
            ["0", "-1", "1.5", "1", "100", "101", "", " ", "0x10", "1e1", "Infinity", "NaN"]
        ):
            result.append(
                request(f"query-{field}-{index}", "GET", QUERY + "?" + urlencode({field: value}))
            )
    for index, query in enumerate(
        [
            "unknown=1",
            "page=1&page=2",
            "pageSize=1&pageSize=2",
            "status=pending&status=approved",
            "page%5Bx%5D=1",
            "page%5B%5D=1",
            "2=x&1=y&z=1&page=bad&pageSize=bad",
            "pageSize=bad&page=bad&status=a&status=b&extra=1",
            "constructor=x&__proto__=x",
        ]
    ):
        result.append(request(f"query-shape-{index}", "GET", QUERY + "?" + query))
    result.append(request("no-query-dto-count", "GET", QUERY + "/pending-count?unknown=1&page=bad"))
    return result


def decision_cases() -> list[HttpCase]:
    result = []
    values: list[object] = [None, "", " ", "normal", 1, False, [], {}]
    for action in ("approve", "reject"):
        for field in ("reviewComment", "reviewerId", "reviewerName"):
            for index, value in enumerate(values):
                body = {"reviewComment": "valid", field: value}
                result.append(
                    request(f"decision-{action}-{field}-{index}", "POST", TASK + "/" + action, body)
                )
        for index, ordered_body in enumerate(
            [
                {},
                {"unknown": 1},
                {"reviewerName": 1, "reviewerId": False, "reviewComment": []},
                {"z": 0, "2": 0, "1": 0, "reviewerName": 1, "reviewerId": 1, "reviewComment": 1},
                {"__proto__": 1, "constructor": 1},
            ]
        ):
            result.append(
                request(
                    f"decision-order-{action}-{index}", "POST", TASK + "/" + action, ordered_body
                )
            )
        for index, raw in enumerate(
            [b"", b" ", b"[]", b"[{}]", b"[1]", b"null", b"1", b"true", b'"x"', b"{"]
        ):
            result.append(
                HttpCase(
                    f"decision-root-{action}-{index}",
                    "POST",
                    TASK + "/" + action,
                    raw.hex(),
                    "application/json",
                )
            )
        for index, (content_type, raw) in enumerate(
            [
                ("text/plain", b'{"unknown":1}'),
                (None, b'{"unknown":1}'),
                ("application/x-www-form-urlencoded", b"reviewComment=hello&reviewerId=1"),
                ("application/x-www-form-urlencoded", b"reviewComment=a&reviewComment=b"),
                ("application/x-www-form-urlencoded", b"reviewComment%5Bx%5D=y"),
            ]
        ):
            result.append(
                HttpCase(
                    f"decision-content-type-{action}-{index}",
                    "POST",
                    TASK + "/" + action,
                    raw.hex(),
                    content_type,
                )
            )
    return result


def status_and_paths() -> list[HttpCase]:
    result = []
    for index, status in enumerate(
        [0, 1, 2, 3, "Draft", "Published", "Archived", "PendingReview", "0", None, True, 4]
    ):
        result.append(
            request(
                f"create-status-{index}",
                "POST",
                "/documents",
                {"title": "v6-http-status", "content": "synthetic", "status": status},
                bind=((f"status_doc_{index}", "id"), (f"status_content_{index}", "contentId")),
            )
        )
        result.append(
            request(f"patch-status-{index}", "PATCH", f"/documents/{MISSING}", {"status": status})
        )
    for index, (method, path) in enumerate(
        [
            ("GET", "/DOCUMENTS/REVIEWS/TASKS/"),
            ("HEAD", QUERY),
            ("HEAD", QUERY + "/pending-count"),
            ("HEAD", f"/documents/{MISSING}/reviews/current"),
            ("GET", QUERY + "/pending-count/"),
            ("POST", QUERY),
            ("PUT", TASK + "/approve"),
            ("GET", "/documents/reviews"),
            ("GET", "/documents/reviews/unknown"),
            ("GET", "/documents//reviews/tasks"),
            ("GET", f"/documents/{MISSING}/REVIEWS/HISTORY/"),
            ("POST", f"/DOCUMENTS/REVIEWS/TASKS/{MISSING}/APPROVE/"),
            ("GET", "/documents/%31/reviews/current"),
            ("GET", "/documents/a%2Fb/reviews/current"),
            ("GET", "/documents/%ZZ/reviews/current"),
            ("PUT", f"/DOCUMENTS/{MISSING}/ARCHIVE/"),
            ("PUT", f"/DOCUMENTS/{MISSING}/SAVE-DRAFT/"),
        ]
    ):
        result.append(request(f"route-{index}", method, path))
    for action, method in [("archive", "PUT"), ("save-draft", "PUT"), ("reviews/submit", "POST")]:
        for index, raw in enumerate([b'{"unknown":1}', b"[]", b"null", b"{"]):
            result.append(
                HttpCase(
                    f"no-body-dto-{action}-{index}",
                    method,
                    f"/documents/{MISSING}/{action}",
                    raw.hex(),
                    "application/json",
                )
            )
    return result


def cases() -> list[HttpCase]:
    return workflow() + query_cases() + decision_cases() + status_and_paths()
