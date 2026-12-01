# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT) / fflate 0.8.3 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Local-header ZIP stream semantics used by OfficeParser's fflate 0.8.3 path.

Derived from officeparser zipUtils/fflate Unzip, both MIT; see project notices.
Central-directory consistency and CRC are deliberately not checked by this path.
"""

import re
import struct
import zlib
from typing import Literal

from knowledge_hub.modules.ingestion.parsers.office_nodes import OfficeFallbackError

type OfficeFiles = list[tuple[str, bytes]]
_XLSX = re.compile(
    r"xl/(?:worksheets/sheet\d+.xml|drawings/drawing\d+.xml|charts/chart\d+.xml|comments\d+.xml|worksheets/_rels/sheet\d+\.xml\.rels)"
)
_PPTX = re.compile(
    r"ppt/(?:(?:notesSlides|slides)/(?:notesSlide|slide)\d+.xml|slides/_rels/slide\d+\.xml\.rels|comments/comment\d+\.xml|commentAuthors\.xml|slideMasters/slideMaster\d+\.xml)"
)
_PROPS = re.compile(r"docProps/(?:core|custom|app)\.xml")


def _selected(name: str, file_type: Literal["xlsx", "pptx"]) -> bool:
    if _PROPS.search(name):
        return True
    if file_type == "pptx":
        return _PPTX.search(name) is not None
    return _XLSX.search(name) is not None or name in {
        "xl/sharedStrings.xml",
        "xl/styles.xml",
        "xl/workbook.xml",
        "xl/_rels/workbook.xml.rels",
    }


def extract_files(data: bytes, file_type: Literal["xlsx", "pptx"]) -> OfficeFiles:
    files: OfficeFiles = []
    offset = count = total = 0
    while (at := data.find(b"PK\x03\x04", offset)) >= 0:
        if at + 30 >= len(data):
            break
        flags, compression = struct.unpack_from("<HH", data, at + 6)
        size = struct.unpack_from("<I", data, at + 18)[0]
        name_length, extra_length = struct.unpack_from("<HH", data, at + 26)
        start = at + 30 + name_length + extra_length
        if start >= len(data):
            break
        name_bytes = data[at + 30 : at + 30 + name_length]
        name = name_bytes.decode("utf-8" if flags & 2048 else "latin-1", errors="replace")
        count += 1
        if count > 10000:
            raise OfficeFallbackError("ZIP entry count exceeds limit (10000)")
        if flags & 8:
            end, offset = _descriptor_end(data, start)
        else:
            end = start + size
            offset = end
            if end > len(data):
                raise OfficeFallbackError("invalid zip data")
        if not _selected(name, file_type):
            continue
        content = _inflate(
            data[start:end], compression, bool(size) or bool(flags & 8), 512 * 1024 * 1024 - total
        )
        total += len(content)
        if total > 512 * 1024 * 1024:
            raise OfficeFallbackError("ZIP uncompressed size limit exceeded (536870912 bytes)")
        files.append((name, content))
    return files


def _descriptor_end(data: bytes, start: int) -> tuple[int, int]:
    descriptor = data.find(b"PK\x07\x08", start)
    next_header = data.find(b"PK\x03\x04", start)
    central = data.find(b"PK\x01\x02", start)
    candidates = [value for value in (descriptor, next_header, central) if value >= 0]
    if not candidates:
        raise OfficeFallbackError("invalid zip data")
    found = min(candidates)
    if found == descriptor:
        return found, found + 16
    return found - 12, found


def _inflate(block: bytes, compression: int, nonempty: bool, allowance: int) -> bytes:
    if not nonempty:
        return b""
    if compression == 0:
        return block
    if compression != 8:
        raise OfficeFallbackError(f"unknown compression type {compression}")
    try:
        inflater = zlib.decompressobj(-15)
        result = inflater.decompress(block, allowance + 1)
        if inflater.unconsumed_tail or len(result) > allowance:
            raise OfficeFallbackError("ZIP uncompressed size limit exceeded (536870912 bytes)")
        return result
    except zlib.error as exc:
        # fflate reports these decoder categories without zlib/Python prefixes.
        message = "invalid distance" if "distance" in str(exc) else "invalid block type"
        raise OfficeFallbackError(message) from exc
