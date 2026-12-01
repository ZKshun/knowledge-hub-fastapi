"""Busboy 1.6.0 header rules, adapted to Python on 2026-12-01.

Copyright Brian White. MIT; see licenses/third-party/busboy-1.6.0.txt.
"""

import base64
import re
from urllib.parse import unquote_to_bytes

from knowledge_hub.modules.ingestion.errors import UploadError

TOKEN = frozenset(b"!#$%&'*+-.^_`|~0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")


def malformed() -> UploadError:
    return UploadError("Multipart: Malformed part header")


class HeaderParser:
    def __init__(self) -> None:
        self.headers: dict[bytes, bytes] = {}
        self.name = bytearray()
        self.value = bytearray()
        self.state = "name"
        self.byte_count = 0
        self.pairs = 0

    def push(self, data: bytes) -> int | None:
        index = 0
        while index < len(data):
            if self.byte_count == 16384:
                raise malformed()
            self.byte_count += 1
            byte = data[index]
            consume = self._byte(byte)
            if self.state == "done":
                return index + 1
            if consume:
                index += 1
        return None

    def _byte(self, byte: int) -> bool:
        if self.state == "name":
            if byte in TOKEN:
                self.name.append(byte)
            elif byte == 58 and self.name:
                self.state = "ows"
            else:
                raise malformed()
        elif self.state == "ows":
            if byte not in (32, 9):
                self.state = "value"
                return False
        elif self.state == "value":
            if byte == 13:
                self.state = "lf"
            elif byte == 9 or 32 <= byte <= 126 or byte >= 128:
                self.value.append(byte)
            else:
                raise malformed()
        else:
            return self._newline(byte)
        return True

    def _newline(self, byte: int) -> bool:
        if self.state == "lf":
            if byte != 10:
                raise malformed()
            self.state = "fold"
        elif self.state == "fold":
            if byte in (32, 9):
                self.state = "value"
                return False
            self.pairs += 1
            if self.pairs < 2000:
                self.headers.setdefault(bytes(self.name).lower(), bytes(self.value))
            self.name.clear()
            self.value.clear()
            self.state = "final_lf" if byte == 13 else "name"
            return byte == 13
        elif self.state == "final_lf":
            if byte != 10:
                raise malformed()
            self.state = "done"
        return True


def decode_field(data: bytes, charset: str) -> str | None:
    charset = charset.lower()
    if charset in {
        "latin1",
        "ascii",
        "us-ascii",
        "iso-8859-1",
        "iso8859-1",
        "iso88591",
        "iso_8859-1",
        "windows-1252",
        "iso_8859-1:1987",
        "cp1252",
        "x-cp1252",
    }:
        return data.decode("latin-1")
    if charset == "base64":
        return base64.b64encode(data).decode("ascii")
    if charset in {"utf16le", "utf-16le", "ucs2", "ucs-2"}:
        return data[: len(data) // 2 * 2].decode("utf-16-le", errors="surrogatepass")
    if charset in {"utf-8", "utf8"}:
        return data.decode("utf-8", errors="replace")
    # Original Busboy's `other` arrow function cannot acquire bind(charset)'s
    # receiver; TextDecoder fails and it returns undefined even for valid names.
    return None


def parse_header(raw: bytes, *, content_type: bool = False) -> tuple[str, dict[str, str]] | None:
    text = raw.decode("latin-1")
    match = re.match(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+(?:/[!#$%&'*+.^_`|~0-9A-Za-z-]+)?", text)
    if match is None or (("/" in match[0]) != content_type):
        return None
    params: dict[str, str] = {}
    index = match.end()
    while index < len(text):
        index = _skip_ows(text, index)
        if index == len(text):
            break
        if text[index] != ";":
            return None
        index = _skip_ows(text, index + 1)
        name_end = index
        while name_end < len(text) and ord(text[name_end]) in TOKEN:
            name_end += 1
        if name_end == len(text) or text[name_end] != "=":
            return None
        name = text[index:name_end].lower()
        parsed = _parameter(text, name_end + 1, extended=name.endswith("*") and not content_type)
        if parsed is None:
            return None
        value, index = parsed
        params.setdefault(name, value)
    return match[0].lower(), params


def _skip_ows(text: str, index: int) -> int:
    while index < len(text) and text[index] in " \t":
        index += 1
    return index


def _parameter(text: str, index: int, *, extended: bool) -> tuple[str, int] | None:
    if index == len(text):
        return None
    if extended:
        return _extended(text, index)
    if text[index] == '"':
        return _quoted(text, index + 1)
    start = index
    while index < len(text) and ord(text[index]) in TOKEN:
        index += 1
    return (text[start:index], index) if index > start else None


def _quoted(text: str, index: int) -> tuple[str, int] | None:
    value: list[str] = []
    while index < len(text):
        char = text[index]
        if char == '"':
            return "".join(value), index + 1
        if char == "\\" and index + 1 < len(text) and text[index + 1] in '\\"':
            index += 1
            char = text[index]
        elif char != "\t" and not (32 <= ord(char) <= 126 or ord(char) >= 128):
            return None
        value.append(char)
        index += 1
    return None


def _extended(text: str, index: int) -> tuple[str, int] | None:
    match = re.match(r"([^'\s]*)'([^']*)'([^;\s]+)", text[index:])
    if match is None:
        return None
    encoded = match[3]
    if re.fullmatch(r"(?:[!#$&+.^_`|~0-9A-Za-z-]|%[0-9a-fA-F]{2})+", encoded) is None:
        return None
    decoded = decode_field(unquote_to_bytes(encoded), match[1])
    return (decoded, index + match.end()) if decoded is not None else None
