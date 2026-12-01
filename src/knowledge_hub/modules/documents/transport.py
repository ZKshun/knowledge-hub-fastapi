from starlette.types import Scope


def normalize_document_path(scope: Scope) -> None:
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


def document_requires_body(scope: Scope) -> bool:
    path = scope["path"].split("/")
    return (
        scope["method"] == "POST"
        and path == ["", "documents"]
        or scope["method"] == "PATCH"
        and len(path) == 3
        and path[1] == "documents"
    )
