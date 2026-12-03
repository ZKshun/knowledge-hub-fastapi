import json
import re
from email.message import Message
from urllib.parse import unquote_plus

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import Receive, Scope

from knowledge_hub.app.json_errors import validate_json
from knowledge_hub.integrations.http.compression import BodyDecompressor
from knowledge_hub.integrations.http.errors import BodyDecodingError
from knowledge_hub.modules.documents.transport import document_requires_body
from knowledge_hub.modules.identity.transport import identity_requires_body
from knowledge_hub.modules.teams.transport import team_requires_body


def parse_form(text: str, charset: str) -> dict[str, object]:
    if not text:
        return {}
    pairs = text.split("&")
    if len(pairs) > 1000:
        raise BodyDecodingError(413, "too many parameters")
    result: dict[str, object] = {}
    for pair in pairs:
        raw_key, _, raw_value = pair.partition("=")
        key, value = _decode_form_value(raw_key, charset), _decode_form_value(raw_value, charset)
        if key.count("[") > 32:
            raise BodyDecodingError(400, "The input exceeded the depth")
        root, key = _root_key(key, result)
        if not root or root == "__proto__":
            continue
        if "[" in key:
            # Preserve the bracket shape before DTO validation. v8 also accepts
            # string arrays; repeated [] values combine at the same array level.
            value_object: object = (
                {"nested": value} if re.search(r"\[[^]0-9][^]]*\]", key) else [value]
            )
        else:
            value_object = value
        if root in result:
            previous = result[root]
            if isinstance(previous, list) and isinstance(value_object, list):
                result[root] = [*previous, *value_object]
                continue
            result[root] = (
                [*previous, value_object]
                if isinstance(previous, list)
                else [previous, value_object]
            )
        else:
            result[root] = value_object
    return result


def _root_key(key: str, result: dict[str, object]) -> tuple[str, str]:
    root = key.split("[", 1)[0]
    if root or not key.startswith("["):
        return root, key
    closing = key.find("]")
    if closing <= 0:
        return "", key
    root = key[1:closing]
    if not root:
        index = 0
        while str(index) in result:
            index += 1
        root = str(index)
    return root, root + key[closing + 1 :]


def _decode_form_value(value: str, charset: str) -> str:
    try:
        return unquote_plus(value, encoding=charset, errors="strict")
    except UnicodeDecodeError:
        return value.replace("+", " ")


_CODECS = {
    "utf8": "utf-8",
    "utf16le": "utf-16-le",
    "utf16be": "utf-16-be",
    "utf32le": "utf-32-le",
    "utf32be": "utf-32-be",
    "utf7": "utf-7",
    "utf16": "utf-16",
    "utf32": "utf-32",
}


async def prepare_request_body(scope: Scope, receive: Receive) -> tuple[bool, bytes | None]:
    headers = Headers(scope=scope)
    content_type = headers.get("content-type", "")
    media_type = content_type.split(";", 1)[0].strip().lower()
    recognized = media_type in ("application/json", "application/x-www-form-urlencoded")
    has_body = "content-length" in headers or "transfer-encoding" in headers
    if not recognized or not has_body:
        required = (
            document_requires_body(scope)
            or identity_requires_body(scope)
            or team_requires_body(scope)
        )
        return (True, b"") if required else (False, None)
    form = media_type == "application/x-www-form-urlencoded"
    charset = _charset(content_type, form=form)
    body = await _read_body(receive, headers.get("content-encoding", "identity").lower())
    if body is None:
        return True, None
    text = _decode(body, charset)
    if form:
        data: object = parse_form(text, charset)
        MutableHeaders(scope=scope)["content-type"] = "application/json"
    else:
        error = validate_json(text)
        if error:
            raise BodyDecodingError(400, error, error_label="Bad Request")
        data = json.loads(text, parse_int=float, parse_float=float) if text else {}
    # Replay decoded values, so charset replacement and JS Number survive FastAPI's parser.
    return True, json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode("utf-8")


def _charset(content_type: str, *, form: bool) -> str:
    message = Message()
    message["content-type"] = content_type
    charset = message.get_content_charset("utf-8")
    supported = (
        charset in ("utf-8", "iso-8859-1")
        if form
        else charset.startswith("utf-") and charset.replace("-", "").replace("_", "") in _CODECS
    )
    if not supported:
        raise BodyDecodingError(415, f'unsupported charset "{charset.upper()}"')
    return charset


def _decode(body: bytes, charset: str) -> str:
    key = charset.replace("-", "").replace("_", "")
    codec = _CODECS.get(key, charset)
    if key == "utf16" and not body.startswith((b"\xff\xfe", b"\xfe\xff")):
        codec = "utf-16-be" if body[:2].startswith(b"\0") else "utf-16-le"
    if key == "utf32" and not body.startswith((b"\xff\xfe\0\0", b"\0\0\xfe\xff")):
        codec = "utf-32-be" if body[:4].startswith(b"\0\0") else "utf-32-le"
    return body.decode(codec, errors="replace").removeprefix("\ufeff")


async def _read_body(receive: Receive, encoding: str) -> bytes | None:
    decoder = BodyDecompressor(encoding)
    chunks = []
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            return None
        decoded = decoder.feed(message.get("body", b""))
        if decoded:
            chunks.append(decoded)
        if not message.get("more_body", False):
            decoder.finish()
            return b"".join(chunks)
