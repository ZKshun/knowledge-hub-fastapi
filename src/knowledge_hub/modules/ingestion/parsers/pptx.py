import re
import struct
import zlib
from io import BytesIO
from zipfile import ZipFile, ZipInfo

from knowledge_hub.core.text import JS_WHITESPACE, javascript_trim
from knowledge_hub.modules.ingestion.markdown import clean_markdown, to_markdown_table

_SPACE = re.escape(JS_WHITESPACE)
_SLIDE = re.compile(r"^ppt/slides/slide([0-9]+)\.xml$", re.IGNORECASE | re.ASCII)
_TABLE = re.compile(r"<a:tbl.*?</a:tbl>", re.DOTALL)
_ROW = re.compile(r"<a:tr.*?</a:tr>", re.DOTALL)
_CELL = re.compile(r"<a:tc.*?</a:tc>", re.DOTALL)
_PARAGRAPH = re.compile(r"<a:p[" + _SPACE + r">].*?</a:p>", re.DOTALL)
_SHAPE = re.compile(r"<p:sp[" + _SPACE + r">]")
_PLACEHOLDER = re.compile(r'<p:ph[^>]*\btype="([^"]+)"', re.IGNORECASE | re.ASCII)
_TITLE = re.compile(r"ctrTitle|title", re.IGNORECASE | re.ASCII)
_RUN = re.compile(
    r"<a:br[" + _SPACE + r"]*/>|<a:t(?:[" + _SPACE + r"][^>]*)?>(.*?)</a:t>", re.DOTALL
)


def parse_pptx_zip(data: bytes) -> str:
    """Port the original ZIP/regex path; its caller owns the office fallback."""
    with ZipFile(BytesIO(data)) as archive:
        entries = _entries(archive, data)
        slides = [path for path in entries if _SLIDE.fullmatch(path)]
        slides.sort(key=_slide_number)
        if not slides:
            raise ValueError("未找到 PPTX slide")
        parts: list[str] = []
        for index, path in enumerate(slides, 1):
            xml = _read_entry(entries[path]).decode("utf-8", errors="replace")
            parts.extend(_slide_parts(xml, index))
        result = clean_markdown("\n".join(parts))
        if not result:
            raise ValueError("PPTX 提取结果为空")
        return result


def _load_entry(data: bytes, entry: ZipInfo) -> tuple[str, bytes]:
    # JSZip validates each local entry at load time, but only inflates requested files.
    offset = entry.header_offset
    if data[offset : offset + 4] != b"PK\x03\x04" or entry.flag_bits & 1:
        raise ValueError("Invalid or encrypted ZIP entry")
    name_length, extra_length = struct.unpack_from("<HH", data, offset + 26)
    start = offset + 30 + name_length + extra_length
    if start > len(data):
        raise ValueError("Truncated ZIP entry")
    block = data[start : start + entry.compress_size]
    if len(block) != entry.compress_size:
        raise ValueError("Truncated ZIP entry")
    if entry.compress_type not in (0, 8):
        raise ValueError("Unsupported ZIP compression")
    name = data[offset + 30 : offset + 30 + name_length]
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
        result = zlib.decompress(block, -15)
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


def _slide_number(path: str) -> int:
    match = _SLIDE.fullmatch(path)
    assert match is not None
    return int(match[1])


def _slide_parts(xml: str, number: int) -> list[str]:
    parts = [f"## 幻灯片 {number}\n"]
    parts.extend(to_markdown_table(table) for table in _tables(xml))
    body = _TABLE.sub("", xml)
    titles = _titles(body)
    used = {javascript_trim(title) for title in titles if javascript_trim(title)}
    parts.extend(f"### {javascript_trim(title)}\n" for title in titles if javascript_trim(title))
    lines = [
        text
        for paragraph in _paragraphs(body)
        if (text := javascript_trim(paragraph)) and text not in used
    ]
    if lines:
        parts.append("\n".join(lines) + "\n\n")
    return parts


def _paragraphs(xml: str) -> list[str]:
    result = []
    for paragraph in _PARAGRAPH.findall(xml):
        text = "".join(
            "\n" if run[0].startswith("<a:br") else _decode_xml(run[1])
            for run in _RUN.finditer(paragraph)
        )
        if javascript_trim(text):
            result.append(text)
    return result


def _titles(xml: str) -> list[str]:
    result = []
    for shape in _SHAPE.split(xml)[1:]:
        placeholder = _PLACEHOLDER.search(shape)
        if placeholder and _TITLE.search(placeholder[1]):
            text = javascript_trim("\n".join(_paragraphs(shape)))
            if text:
                result.append(text)
    return result


def _tables(xml: str) -> list[list[list[str]]]:
    tables = []
    for table in _TABLE.findall(xml):
        rows = []
        for row in _ROW.findall(table):
            cells = [javascript_trim(" ".join(_paragraphs(cell))) for cell in _CELL.findall(row)]
            if cells:
                rows.append(cells)
        if rows:
            tables.append(rows)
    return tables


def _decode_xml(text: str) -> str:
    for entity, value in (
        ("&lt;", "<"),
        ("&gt;", ">"),
        ("&amp;", "&"),
        ("&quot;", '"'),
        ("&apos;", "'"),
    ):
        text = text.replace(entity, value)
    return text
