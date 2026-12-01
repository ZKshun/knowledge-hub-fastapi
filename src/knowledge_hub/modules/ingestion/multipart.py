import json
import re

from fastapi import Request

from knowledge_hub.modules.ingestion.errors import UploadError
from knowledge_hub.modules.ingestion.models import UploadedDocument
from knowledge_hub.modules.ingestion.multipart_headers import decode_field, parse_header
from knowledge_hub.modules.ingestion.multipart_stream import MultipartStream

FILE_LIMIT = 50 * 1024 * 1024
FIELD_LIMIT = 1024 * 1024


class _Parts:
    def __init__(self) -> None:
        self.fields: dict[str, object] = {}
        self.file: UploadedDocument | None = None
        self.begin()

    def begin(self) -> None:
        self.headers: dict[bytes, bytes] = {}
        self.data = bytearray()
        self.name = ""
        self.filename: str | None = None
        self.mime = "text/plain"
        self.charset = "utf-8"
        self.is_file = False
        self.ignore = False

    def headers_finished(self, headers: dict[bytes, bytes]) -> None:
        self.begin()
        self.headers = headers
        parsed = parse_header(self.headers.get(b"content-disposition", b""))
        if parsed is None or parsed[0] != "form-data":
            self.ignore = True
            return
        _, options = parsed
        self.name = options.get("name", "")
        if not self.name:
            raise UploadError("Field name missing")
        filename = options.get("filename*") or options.get("filename")
        if filename:
            self.filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
            if self.filename in (".", ".."):
                self.filename = ""
        parsed_type = parse_header(
            self.headers.get(b"content-type", b"text/plain"), content_type=True
        )
        if parsed_type is not None:
            self.mime = parsed_type[0]
            self.charset = parsed_type[1].get("charset", "utf-8")
        self.is_file = self.filename is not None or self.mime == "application/octet-stream"
        if self.is_file:
            if not self.filename:
                self.ignore = True
            elif self.name != "file" or self.file is not None:
                raise UploadError(f"Unexpected field - {self.name}")

    def part_data(self, data: bytes, start: int, end: int) -> None:
        if self.ignore:
            return
        size = len(self.data) + end - start
        if self.is_file and size >= FILE_LIMIT:
            raise UploadError("File too large", 413)
        if not self.is_file and size >= FIELD_LIMIT:
            raise UploadError(f"Field value too long - {self.name}")
        self.data.extend(data[start:end])

    def part_end(self) -> None:
        if self.ignore:
            return
        if self.is_file:
            assert self.filename is not None
            self.file = UploadedDocument(self.filename, bytes(self.data), self.mime)
        else:
            value = decode_field(bytes(self.data), self.charset)
            _append_field(self.fields, self.name, value)


def _append_field(fields: dict[str, object], name: str, value: str | None) -> None:
    # Upload DTO fields are scalar; preserve nested/duplicate shapes for validation.
    match = re.fullmatch(r"([^\[\]]+)((?:\[[^\]]*\])*)", name)
    if "[]" in name and not name.endswith("[]") or "[]" in name[:-2]:
        match = None
    root = match[1] if match else name
    item: object = value
    if match and match[2]:
        item = {"nested": value} if re.search(r"\[[^]0-9][^]]*\]", match[2]) else [value]
    if root in fields:
        previous = fields[root]
        fields[root] = [*previous, item] if isinstance(previous, list) else [previous, item]
    else:
        fields[root] = item


async def read_upload(request: Request) -> tuple[UploadedDocument | None, object]:
    parsed = parse_header(
        request.headers.get("content-type", "").encode("latin-1"), content_type=True
    )
    media_type, options = parsed if parsed is not None else ("", {})
    if media_type != "multipart/form-data":
        body = await request.body()
        return None, json.loads(body) if body and media_type == "application/json" else {}
    boundary = options.get("boundary")
    if boundary is None:
        raise UploadError("Multipart: Boundary not found")
    parts = _Parts()
    parser = MultipartStream(
        boundary.encode("latin-1"), parts.headers_finished, parts.part_data, parts.part_end
    )
    async for chunk in request.stream():
        parser.write(chunk)
    if not parser.complete:
        raise UploadError("Multipart: Unexpected end of form")
    return parts.file, parts.fields
