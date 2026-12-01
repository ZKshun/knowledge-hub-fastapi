"""Streaming boundary handling matching Busboy 1.6.0's reachable states.

Adapted 2026-12-01. Copyright Brian White. MIT; see THIRD_PARTY_NOTICES.md.
"""

from collections.abc import Callable

from knowledge_hub.modules.ingestion.multipart_headers import HeaderParser


class MultipartStream:
    def __init__(
        self,
        boundary: bytes,
        headers: Callable[[dict[bytes, bytes]], None],
        data: Callable[[bytes, int, int], None],
        end: Callable[[], None],
    ) -> None:
        self.marker = b"\r\n--" + boundary
        self.buffer = b"\r\n"
        self.state = "seek"
        self.header_parser: HeaderParser | None = None
        self.on_headers, self.on_data, self.on_end = headers, data, end
        self.complete = False

    def write(self, data: bytes) -> None:
        if self.complete:
            return
        self.buffer += data
        while self.buffer and not self.complete:
            if self.state == "header":
                assert self.header_parser is not None
                consumed = self.header_parser.push(self.buffer)
                if consumed is None:
                    self.buffer = b""
                    return
                self.buffer = self.buffer[consumed:]
                self.on_headers(self.header_parser.headers)
                self.state = "body"
            elif self.state == "suffix":
                if not self._suffix():
                    return
            elif not self._find_boundary():
                return

    def _suffix(self) -> bool:
        if len(self.buffer) < 2:
            return False
        suffix = self.buffer[:2]
        if suffix == b"--":
            self.complete = True
            self.buffer = b""
        elif suffix == b"\r\n":
            self.buffer = self.buffer[2:]
            self.header_parser = HeaderParser()
            self.state = "header"
        else:
            # Busboy ends the previous part on the marker itself. A non-header
            # suffix is ignored until another marker, not appended to that file.
            self.state = "seek"
        return True

    def _find_boundary(self) -> bool:
        found = self.buffer.find(self.marker)
        if found < 0:
            safe = max(0, len(self.buffer) - len(self.marker) + 1)
            if self.state == "body" and safe:
                self.on_data(self.buffer, 0, safe)
            self.buffer = self.buffer[safe:]
            return False
        if self.state == "body":
            self.on_data(self.buffer, 0, found)
            self.on_end()
        self.buffer = self.buffer[found + len(self.marker) :]
        self.state = "suffix"
        return True
