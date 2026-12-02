"""Original auth routes match literal static segments, case-insensitively."""

from starlette.types import Scope

_ENDPOINTS = frozenset({"register", "login", "refresh", "me", "reviewer-ids"})


def _literal_route(parts: list[str]) -> bool:
    return len(parts) == 3 and parts[1].lower() == "auth" and parts[2].lower() in _ENDPOINTS


def normalize_identity_path(scope: Scope) -> None:
    raw = scope.get("raw_path", scope["path"].encode()).decode("ascii", errors="surrogateescape")
    parts = raw.removesuffix("/").split("/")
    decoded = scope["path"].removesuffix("/").split("/")
    if _literal_route(parts):
        scope["legacy_original_path"] = raw
        scope["path"] = "/auth/" + parts[2].lower()
    elif _literal_route(decoded):
        scope["legacy_original_path"] = raw
        scope["path"] = raw


def identity_requires_body(scope: Scope) -> bool:
    return scope["method"] == "POST" and scope["path"] in (
        "/auth/register",
        "/auth/login",
        "/auth/refresh",
    )
