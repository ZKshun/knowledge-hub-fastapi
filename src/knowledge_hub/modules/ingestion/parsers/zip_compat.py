# Portions adapted to Python on 2026-12-01 from:
# JSZip 3.10.1 (MIT option)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""JSZip 3.10 read semantics shared by the original Office parsers."""

import struct
import zlib
from io import BytesIO
from typing import IO, Literal
from zipfile import ZipFile, ZipInfo


def _load_entry(data: bytes, entry: ZipInfo) -> tuple[str, bytes]:
    # JSZip validates each local entry at load time, but only inflates requested files.
    offset = entry.header_offset
    if entry.flag_bits & 1:
        raise ValueError("Encrypted zip are not supported")
    if data[offset : offset + 4] != b"PK\x03\x04":
        raise ValueError("Invalid or encrypted ZIP entry")
    name_length, extra_length = struct.unpack_from("<HH", data, offset + 26)
    start = offset + 30 + name_length + extra_length
    if start > len(data):
        raise ValueError("Truncated ZIP entry")
    block = data[start : start + entry.compress_size]
    if len(block) != entry.compress_size:
        raise ValueError("Truncated ZIP entry")
    name = data[offset + 30 : offset + 30 + name_length]
    if entry.compress_type not in (0, 8):
        method = "".join(f"\\x{byte:02X}" for byte in entry.compress_type.to_bytes(2, "little"))
        raise ValueError(
            f"Corrupted zip : compression {method} unknown (inner file : {name.decode('latin-1')})"
        )
    return _local_name(name, entry), block


def _local_name(name: bytes, entry: ZipInfo) -> str:
    unicode_path: bytes | None = None
    if not entry.flag_bits & 0x800:
        index = 0
        while index + 4 < len(entry.extra):
            kind, length = struct.unpack_from("<HH", entry.extra, index)
            value = entry.extra[index + 4 : index + 4 + length]
            if kind == 0x7075:
                unicode_path = value
            index += length + 4
    if (
        unicode_path is not None
        and len(unicode_path) >= 5
        and unicode_path[0] == 1
        and struct.unpack_from("<I", unicode_path, 1)[0] == zlib.crc32(name)
    ):
        name = unicode_path[5:]
    return name.decode("utf-8", errors="replace")


def _read_entry(loaded: tuple[ZipInfo, bytes]) -> bytes:
    entry, block = loaded
    if entry.compress_type == 0:
        result = block
    else:
        try:
            result = zlib.decompress(block, -15)
        except zlib.error as exc:
            # JSZip's pako worker leaves malformed blocks to its output-length probe.
            raise ValueError("Bug : uncompressed data size mismatch") from exc
    if len(result) != entry.file_size:
        raise ValueError("Bug : uncompressed data size mismatch")
    return result


def _entries(archive: ZipFile, data: bytes) -> dict[str, tuple[ZipInfo, bytes]]:
    # JSZip 3.10 resolves relative components and retains the last colliding file.
    entries: dict[str, tuple[ZipInfo, bytes]] = {}
    for entry in archive.infolist():
        name, block = _load_entry(data, entry)
        parts = name.split("/")
        resolved: list[str] = []
        for index, part in enumerate(parts):
            if part == "." or (part == "" and index not in (0, len(parts) - 1)):
                continue
            if part == "..":
                if resolved:
                    resolved.pop()
            else:
                resolved.append(part)
        entries["/".join(resolved)] = entry, block
    return entries


def load_entries(data: bytes) -> dict[str, tuple[ZipInfo, bytes]]:
    with ZipFile(BytesIO(data)) as archive:
        return _entries(archive, data)


read_entry = _read_entry


class JSZipArchive(ZipFile):
    """A per-reader archive for Python Office SDKs, without global patches."""

    def __init__(self, data: bytes) -> None:
        super().__init__(BytesIO(data))
        try:
            self._loaded = _entries(self, data)
        except Exception:
            self.close()
            raise
        self._local_names = {entry.header_offset: name for name, (entry, _) in self._loaded.items()}

    def namelist(self) -> list[str]:
        return list(self._loaded)

    def getinfo(self, name: str) -> ZipInfo:
        return self._loaded[name][0]

    def read(self, name: str | ZipInfo, pwd: bytes | None = None) -> bytes:
        if self.fp is None:
            raise ValueError("Attempt to use ZIP archive that was already closed")
        key = self._local_names[name.header_offset] if isinstance(name, ZipInfo) else name
        return read_entry(self._loaded[key])

    def open(
        self,
        name: str | ZipInfo,
        mode: Literal["r", "w"] = "r",
        pwd: bytes | None = None,
        *,
        force_zip64: bool = False,
    ) -> IO[bytes]:
        if mode != "r":
            raise ValueError("The original parser archive is read-only")
        return BytesIO(self.read(name, pwd))
