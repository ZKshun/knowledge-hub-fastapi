import re
from io import BytesIO
from zipfile import ZipFile

from knowledge_hub.core.text import JS_WHITESPACE, javascript_trim
from knowledge_hub.modules.ingestion.markdown import clean_markdown, to_markdown_table
from knowledge_hub.modules.ingestion.parsers.zip_compat import (
    _entries as _entries,
)
from knowledge_hub.modules.ingestion.parsers.zip_compat import (
    _read_entry as _read_entry,
)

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


def parse_pptx(data: bytes) -> str:
    """Retain the original primary ZIP path followed by OfficeParser fallback."""
    from knowledge_hub.modules.ingestion.parsers.office_fallback import parse_office_fallback

    try:
        return parse_pptx_zip(data)
    except Exception:
        # Original parsePptx catches every primary-path failure before fallback.
        return clean_markdown(parse_office_fallback(data, "pptx"))
