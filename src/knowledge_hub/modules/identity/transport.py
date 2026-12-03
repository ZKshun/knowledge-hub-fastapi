"""Original auth routes match literal static segments, case-insensitively."""

from starlette.types import Scope

from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED

_AUTH_PATHS = frozenset(
    {
        "/auth/register",
        "/auth/login",
        "/auth/refresh",
        "/auth/me",
        "/auth/reviewer-ids",
        "/auth/verify-email",
        "/auth/logout",
        "/auth/password/reset",
        "/auth/password/reset/send-code",
    }
)


def primitive_query_string(value: object) -> object:
    """Named String parameters preserve undefined and otherwise use JS String."""
    return value if value is UNDEFINED else js_string(value)


def _literal_route(parts: list[str]) -> bool:
    return "/".join(parts).lower() in _AUTH_PATHS


def _management_static(parts: list[str], method: str) -> bool:
    path = "/".join(parts).lower()
    if method in ("GET", "HEAD"):
        return path in (
            "/users/page",
            "/users/me/stats",
            "/roles/list",
            "/permissions/list",
            "/permissions/tree",
            "/permissions/page",
        )
    if method == "PUT":
        return path in ("/users/me", "/users/password/change")
    return method == "POST" and path in ("/users", "/roles", "/permissions")


def _management_parameter(parts: list[str], method: str) -> int | None:
    lowered = [part.lower() for part in parts]
    if len(parts) < 3 or lowered[1] not in ("users", "roles", "permissions") or not parts[2]:
        return None
    if _management_static(parts, method):
        return None
    if len(parts) == 3 and method in ("GET", "HEAD", "PUT", "DELETE"):
        return 2
    if len(parts) == 4:
        if (
            lowered[1] in ("users", "roles")
            and lowered[3] == "permissions"
            and method in ("GET", "HEAD", "PUT")
        ):
            return 2
        if lowered[1] == "permissions" and lowered[3] == "children" and method in ("GET", "HEAD"):
            return 2
    if lowered[1] != "users":
        return None
    if len(parts) == 4 and lowered[3] == "roles" and method in ("GET", "HEAD", "PUT"):
        return 2
    if len(parts) == 5 and lowered[3:] == ["password", "reset"] and method == "PUT":
        return 2
    return None


def normalize_identity_path(scope: Scope) -> None:
    raw = scope.get("raw_path", scope["path"].encode()).decode("ascii", errors="surrogateescape")
    parts = raw.removesuffix("/").split("/")
    decoded = scope["path"].removesuffix("/").split("/")
    if _literal_route(parts):
        scope["legacy_original_path"] = raw
        scope["path"] = "/".join(parts).lower()
    elif _literal_route(decoded):
        scope["legacy_original_path"] = raw
        scope["path"] = raw
    elif len(parts) > 1 and parts[1].lower() in ("users", "roles", "permissions"):
        scope["legacy_original_path"] = raw
        parameter = _management_parameter(parts, scope["method"])
        if _management_static(parts, scope["method"]):
            scope["path"] = "/".join(parts).lower()
        elif parameter is not None:
            normalized = [part.lower() for part in parts]
            normalized[parameter] = parts[parameter]
            scope["path"] = "/".join(normalized)
            # Existing generic decoder runs after body parsing and before the route guard.
            scope["legacy_v6_raw_parameter"] = ("identity_id", parts[parameter])
        else:
            scope["path"] = raw
    elif len(decoded) > 1 and decoded[1].lower() in ("users", "roles", "permissions"):
        scope["legacy_original_path"] = raw
        scope["path"] = raw


def identity_requires_body(scope: Scope) -> bool:
    path, method = scope["path"], scope["method"]
    if method == "POST":
        return path in (
            "/auth/register",
            "/auth/login",
            "/auth/refresh",
            "/auth/password/reset",
            "/auth/password/reset/send-code",
            "/users",
            "/roles",
            "/permissions",
        )
    parts = path.split("/")
    return method == "PUT" and (
        _management_static(parts, method) or _management_parameter(parts, method) is not None
    )
