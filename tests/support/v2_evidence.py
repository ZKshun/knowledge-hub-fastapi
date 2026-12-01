"""Read original v2 observations and reproduce their exact synthetic request bytes.

This module has no production imports. It verifies archived facts, never generates
expected responses from the Python port.
"""

import base64
import binascii
import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import cast

SOURCE_SHA = "4e4610079bf9fe43d7ee3bf9e2765996556a91e1"
HTTP_ROOT = Path(__file__).parents[1] / "fixtures/contracts/v2/http"


def object_dict(value: object) -> dict[str, object]:
    """Narrow an untrusted JSON object without exporting Any to callers."""
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError("Expected a JSON object")
    return cast(dict[str, object], value)


def object_list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array")
    return cast(list[object], value)


def string(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Expected a string")
    return value


def integer(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected an integer")
    return value


def load_json(path: Path) -> dict[str, object]:
    return object_dict(json.loads(path.read_bytes()))


def _check_bytes(data: bytes, length: object, digest: object) -> bytes:
    if len(data) != integer(length) or hashlib.sha256(data).hexdigest() != string(digest):
        raise ValueError("Evidence length or SHA256 mismatch")
    return data


def decode_recipe(value: object) -> bytes:
    """Decode the two observed byte recipes, checking the stored digest."""
    recipe = object_dict(value)
    kind = recipe.get("kind")
    if kind == "base64":
        try:
            data = base64.b64decode(string(recipe.get("value")), validate=True)
        except (binascii.Error, UnicodeEncodeError) as exc:
            raise ValueError("Invalid base64 recipe") from exc
        length = integer(recipe.get("length"))
    elif kind == "repeat-byte":
        byte, length = integer(recipe.get("byte")), integer(recipe.get("count"))
        if not 0 <= byte <= 255 or not 0 <= length <= 50 * 1024 * 1024 + 1:
            raise ValueError("Invalid repeat-byte recipe")
        data = bytes([byte]) * length
    else:
        raise ValueError("Unknown byte recipe")
    return _check_bytes(data, length, recipe.get("sha256"))


def _multipart(builder: Mapping[str, object]) -> bytes:
    boundary = string(builder.get("boundary")).encode("utf-8")
    chunks: list[bytes] = []
    for entry in object_list(builder.get("fields")):
        field = object_dict(entry)
        name = string(field.get("name")).encode("utf-8")
        chunks.extend(
            [
                b"--" + boundary + b"\r\n",
                b'Content-Disposition: form-data; name="' + name + b'"\r\n\r\n',
                decode_recipe(field.get("value")),
                b"\r\n",
            ]
        )
    for entry in object_list(builder.get("files")):
        file = object_dict(entry)
        name = string(file.get("field")).encode("utf-8")
        chunks.extend(
            [
                b"--" + boundary + b"\r\n",
                b'Content-Disposition: form-data; name="'
                + name
                + b'"; filename="'
                + decode_recipe(file.get("filename_bytes"))
                + b'"\r\n',
                b"Content-Type: " + string(file.get("content_type")).encode("utf-8") + b"\r\n\r\n",
                decode_recipe(file.get("content")),
                b"\r\n",
            ]
        )
    ending = builder.get("ending")
    if not isinstance(ending, bool):
        raise ValueError("Multipart ending must be boolean")
    if ending:
        chunks.append(b"--" + boundary + b"--\r\n")
    return b"".join(chunks)


def build_request_body(case: Mapping[str, object]) -> bytes:
    """Rebuild and verify bytes, retaining raw filenames, order and CRLF framing."""
    request = object_dict(case.get("request"))
    builder = object_dict(request.get("builder"))
    if builder.get("kind") == "raw":
        body = decode_recipe(builder.get("body"))
    elif builder.get("kind") == "multipart":
        body = _multipart(builder)
    else:
        raise ValueError("Unknown request builder")
    return _check_bytes(body, request.get("body_length"), request.get("body_sha256"))


def content_facts(text: str) -> dict[str, object]:
    """Match the archived UTF8-surrogatepass/JavaScript UTF16 content facts."""
    data = text.encode("utf-8", errors="surrogatepass")
    units = text.encode("utf-16-le", errors="surrogatepass")
    return {
        "utf8_sha256": hashlib.sha256(data).hexdigest(),
        "utf8_length": len(data),
        "utf16_length": len(units) // 2,
        "preview_utf16_200": units[:400].decode("utf-16-le", errors="surrogatepass"),
    }


def _validate_source(manifest: Mapping[str, object]) -> None:
    source = object_dict(manifest.get("source_manifest"))
    if manifest.get("source_sha") != SOURCE_SHA or source.get("source_sha") != SOURCE_SHA:
        raise ValueError("Evidence is not bound to fixed Nest v2 source")
    files = {
        string(item.get("path")): item
        for item in map(object_dict, object_list(source.get("source_files")))
    }
    for path, field in (
        ("package.json", "package_json_sha256"),
        ("pnpm-lock.yaml", "pnpm_lock_sha256"),
    ):
        if path not in files or files[path].get("sha256") != manifest.get(field):
            raise ValueError("Source package/lock hash binding mismatch")


def load_http_cases(root: Path | None = None) -> list[dict[str, object]]:
    """Load only hash-verified, source-bound observations with valid input recipes."""
    directory = root if root is not None else HTTP_ROOT
    manifest = load_json(directory / "manifest.json")
    _validate_source(manifest)
    cases: list[dict[str, object]] = []
    names: set[str] = set()
    filenames: set[str] = set()
    for value in object_list(manifest.get("cases")):
        item = object_dict(value)
        name, filename = string(item.get("name")), string(item.get("file"))
        if name.casefold() in names or filename.casefold() in filenames:
            raise ValueError("Duplicate evidence case name or filename")
        names.add(name.casefold())
        filenames.add(filename.casefold())
        if Path(filename).name != filename or not filename.endswith(".json"):
            raise ValueError("Case path must be a local JSON filename")
        raw = (directory / filename).read_bytes()
        if hashlib.sha256(raw).hexdigest() != item.get("file_sha256"):
            raise ValueError("Case file SHA256 mismatch")
        case = object_dict(json.loads(raw))
        response = object_dict(case.get("response"))
        if case.get("name") != name or response.get("status") != item.get("status"):
            raise ValueError("Case/manifest name or status mismatch")
        if case.get("count_delta") != item.get("count_delta"):
            raise ValueError("Case/manifest count delta mismatch")
        build_request_body(case)
        cases.append(case)
    return cases
