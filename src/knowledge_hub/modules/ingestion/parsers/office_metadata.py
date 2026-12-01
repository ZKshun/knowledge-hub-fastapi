# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Default OOXML frontmatter fields from OfficeParser 7.3.0 xml/date utilities."""

import math
import re
from datetime import UTC, datetime
from xml.dom.minidom import Element

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.parsers.office_xml import elements, parse_xml, text_content


def read_metadata(files: list[tuple[str, bytes]]) -> dict[str, object]:
    core = next((data for name, data in files if re.search(r"docProps/core\.xml", name)), None)
    metadata = _core(core) if core is not None else {}
    custom = next((data for name, data in files if re.search(r"docProps/custom\.xml", name)), None)
    if custom is not None:
        values: dict[str, object] = {}
        for prop in elements(parse_xml(custom), "property"):
            name = prop.getAttribute("name")
            children = [child for child in prop.childNodes if child.nodeType == child.ELEMENT_NODE]
            if not name or not children:
                continue
            child = children[0]
            value = _custom_value(child.nodeName, text_content(child))
            if value is not None:
                values[name] = value
        if values:
            metadata["customProperties"] = values
    app = next((data for name, data in files if re.search(r"docProps/app\.xml", name)), None)
    if app is not None:
        # Native properties aren't rendered to MD, but parsing still may fail.
        parse_xml(app)
    return metadata


def _core(data: bytes) -> dict[str, object]:
    roots = elements(parse_xml(data), "cp:coreProperties")
    result: dict[str, object] = {}
    if not roots:
        return result
    for tag, field in (
        ("dc:title", "title"),
        ("dc:creator", "author"),
        ("dc:description", "description"),
        ("dcterms:created", "created"),
        ("dcterms:modified", "modified"),
    ):
        value = _element_text(roots[0], tag)
        if value:
            parsed = office_date(value) if field in {"created", "modified"} else value
            if parsed is not None:
                result[field] = parsed
    return result


def _element_text(node: Element, tag: str) -> str:
    found = elements(node, tag)
    return text_content(found[0]) if found else ""


def _custom_value(tag: str, value: str) -> object:
    if re.search(r"vt:lpwstr|vt:lpstr|vt:bstr", tag):
        return value
    if re.search(r"vt:bool", tag):
        return value.lower() == "true"
    if re.search(r"vt:(i[1248]|ui[1248]|int|uint|r4|r8|decimal)", tag):
        return _number(value)
    if re.search(r"vt:filetime|vt:date", tag):
        return office_date(value) or value
    return value or None


def office_date(value: str) -> str | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except ValueError:
        return None


def _number(value: str) -> float | int | None:
    value = javascript_trim(value)
    try:
        if re.fullmatch(r"0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+", value):
            return int(value, 0)
        if value in {"Infinity", "+Infinity", "-Infinity"}:
            return float(value)
        if (
            value
            and re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", value)
            is None
        ):
            return None
        result = float(value or "0")
        if math.isnan(result):
            return None
        return int(result) if math.isfinite(result) and result.is_integer() else result
    except ValueError:
        return None
