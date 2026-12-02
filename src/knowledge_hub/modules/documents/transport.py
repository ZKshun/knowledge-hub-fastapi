import re
from urllib.parse import unquote

from starlette.types import Scope

from knowledge_hub.integrations.http.errors import BodyDecodingError


def _v6_parameter(parts: list[str]) -> tuple[str, int] | None:
    """Identify original literal route segments before decoding their parameters."""
    lowered = [part.lower() for part in parts]
    if lowered[:2] != ["", "documents"]:
        return None
    if len(parts) == 4 and lowered[3] in ("archive", "save-draft"):
        return "document_id", 2
    if (
        len(parts) == 5
        and lowered[3] == "reviews"
        and lowered[4] in ("submit", "current", "history")
    ):
        return "document_id", 2
    if (
        len(parts) == 6
        and lowered[2:4] == ["reviews", "tasks"]
        and lowered[5] in ("approve", "reject")
    ):
        return "review_id", 4
    return None


def _v6_route(parts: list[str]) -> bool:
    lowered = [part.lower() for part in parts]
    return _v6_parameter(parts) is not None or lowered in (
        ["", "documents", "reviews", "tasks"],
        ["", "documents", "reviews", "tasks", "pending-count"],
    )


def _normalize_v6_path(scope: Scope) -> bool:
    raw = scope.get("raw_path", scope["path"].encode()).decode("ascii", errors="surrogateescape")
    raw_parts = raw.removesuffix("/").split("/")
    decoded_parts = scope["path"].removesuffix("/").split("/")
    raw_matches = _v6_route(raw_parts)
    if not raw_matches and not _v6_route(decoded_parts):
        return False
    scope["legacy_original_path"] = raw
    # Express matches literal static segments, then decodes only captured parameters.
    if not raw_matches:
        scope["path"] = raw
        return True
    parameter = _v6_parameter(raw_parts)
    normalized = [part.lower() for part in raw_parts]
    if parameter is not None:
        name, index = parameter
        if not raw_parts[index]:
            return False
        normalized[index] = raw_parts[index]
        scope["legacy_v6_raw_parameter"] = (name, raw_parts[index])
    scope["path"] = "/".join(normalized)
    return True


def normalize_document_path(scope: Scope) -> None:
    if _normalize_v6_path(scope):
        return
    if _normalize_v7_id_path(scope):
        return
    path = scope["path"]
    if path.split("/")[1:2] and path.split("/")[1].lower() == "documents":
        scope["legacy_original_path"] = path
        normalized = "/documents" + path[len("/documents") :]
        normalized = normalized[:-1] if normalized.endswith("/") else normalized
        parts = normalized.split("/")
        if len(parts) == 4 and parts[-1].lower() == "publish":
            normalized = normalized[: -len(parts[-1])] + "publish"
        scope["path"] = (
            "/documents/upload/parse"
            if normalized.lower() == "/documents/upload/parse"
            else normalized
        )


def _generic_id_route(parts: list[str]) -> bool:
    return (
        len(parts) in (3, 4)
        and parts[1].lower() == "documents"
        and bool(parts[2])
        and (len(parts) == 3 or parts[3].lower() == "publish")
    )


def _normalize_v7_id_path(scope: Scope) -> bool:
    raw = scope.get("raw_path", scope["path"].encode()).decode("ascii", errors="surrogateescape")
    parts = raw.removesuffix("/").split("/")
    decoded = scope["path"].removesuffix("/").split("/")
    if not _generic_id_route(parts):
        if not _generic_id_route(decoded):
            return False
        scope["legacy_original_path"] = raw
        scope["path"] = raw
        return True
    scope["legacy_original_path"] = raw
    scope["legacy_v6_raw_parameter"] = ("document_id", parts[2])
    scope["path"] = "/documents/" + parts[2] + ("/publish" if len(parts) == 4 else "")
    return True


def validate_document_path(scope: Scope) -> None:
    """Run after global body parsing, including when the matched method is wrong."""
    parameter = scope.get("legacy_v6_raw_parameter")
    if parameter is None:
        return
    name, raw = parameter
    try:
        if re.search(r"%(?![0-9a-fA-F]{2})", raw):
            raise ValueError("Invalid percent escape")
        decoded = unquote(raw, encoding="utf-8", errors="strict")
    except (ValueError, UnicodeError) as error:
        raise BodyDecodingError(
            400, f"Failed to decode param '{raw}'", error_label="Bad Request"
        ) from error
    scope["legacy_v6_parameter"] = (name, decoded)


def document_path_parameter(scope: Scope, name: str, value: str) -> str:
    parameter = scope.get("legacy_v6_parameter")
    return parameter[1] if parameter is not None and parameter[0] == name else value


def document_requires_body(scope: Scope) -> bool:
    path = scope["path"].split("/")
    return (
        scope["method"] == "POST"
        and path == ["", "documents"]
        or scope["method"] == "PATCH"
        and len(path) == 3
        and path[1] == "documents"
        or scope["method"] == "POST"
        and len(path) == 6
        and path[1:4] == ["documents", "reviews", "tasks"]
        and path[5] in ("approve", "reject")
    )
