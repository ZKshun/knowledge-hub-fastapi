"""Literal Express route matching and unvalidated Array body boundary."""

from fastapi import Request
from starlette.types import Scope

from knowledge_hub.core.json_values import UNDEFINED


def _static(parts: list[str], method: str) -> bool:
    path = "/".join(parts).lower()
    return (method == "POST" and path == "/teams") or (
        method in ("GET", "HEAD") and path in ("/teams/page", "/teams/tree")
    )


def _parameter(parts: list[str], method: str) -> bool:
    if len(parts) < 3 or parts[1].lower() != "teams" or not parts[2] or _static(parts, method):
        return False
    return (len(parts) == 3 and method in ("GET", "HEAD", "PUT", "DELETE")) or (
        len(parts) == 4
        and parts[3].lower() == "members"
        and method in ("GET", "HEAD", "POST", "DELETE")
    )


def normalize_team_path(scope: Scope) -> None:
    raw = scope.get("raw_path", scope["path"].encode()).decode("ascii", errors="surrogateescape")
    parts = raw.removesuffix("/").split("/")
    decoded = scope["path"].removesuffix("/").split("/")
    if len(parts) > 1 and parts[1].lower() == "teams":
        scope["legacy_original_path"] = raw
        if _static(parts, scope["method"]):
            scope["path"] = "/".join(parts).lower()
        elif _parameter(parts, scope["method"]):
            normalized = [part.lower() for part in parts]
            normalized[2] = parts[2]
            scope["path"] = "/".join(normalized)
            scope["legacy_v6_raw_parameter"] = ("team_id", parts[2])
        else:
            scope["path"] = raw
    elif len(decoded) > 1 and decoded[1].lower() == "teams":
        scope["legacy_original_path"] = raw
        scope["path"] = raw


def team_requires_body(scope: Scope) -> bool:
    parts, method = scope["path"].split("/"), scope["method"]
    return (
        method == "POST"
        and _static(parts, method)
        or (method in ("PUT", "POST", "DELETE") and _parameter(parts, method))
    )


async def raw_member_body(request: Request) -> object:
    # Array design metadata skips ValidationPipe; absent/unrecognized bodies stay undefined.
    return await request.json() if await request.body() else UNDEFINED
