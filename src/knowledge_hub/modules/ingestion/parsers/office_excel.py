# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Port of the default, attachment-disabled OfficeParser 7.3.0 ExcelParser path."""

import re
from dataclasses import replace
from xml.dom.minidom import Element

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.parsers.office_nodes import Formatting, OfficeNode
from knowledge_hub.modules.ingestion.parsers.office_xml import (
    attr,
    decode_entities,
    elements,
    first,
    parse_xml,
    text_content,
)
from knowledge_hub.modules.ingestion.parsers.office_zip import OfficeFiles

_ROW = re.compile(r"<row\b([^>]*?)(?:(/>)|(>([\s\S]*?)</row>))")
_CELL = re.compile(r"<c\b([^>]*?)(?:(/>)|(>([\s\S]*?)</c>))")
_SHEET = re.compile(r"xl/worksheets/sheet\d+.xml")


def parse_excel(files: OfficeFiles) -> list[OfficeNode]:
    # fflate retains duplicate paths; original auxiliary lookups use files.find.
    by_name: dict[str, bytes] = {}
    for name, data in files:
        by_name.setdefault(name, data)
    strings = _shared_strings(by_name.get("xl/sharedStrings.xml"))
    styles = _styles(by_name.get("xl/styles.xml"))
    if "xl/workbook.xml" in by_name and "xl/_rels/workbook.xml.rels" in by_name:
        parse_xml(by_name["xl/_rels/workbook.xml.rels"])
        parse_xml(by_name["xl/workbook.xml"])
    content: list[OfficeNode] = []
    for name, data in files:
        if _SHEET.search(name) is None or "/_rels/" in name:
            continue
        filename = name.split("/")[-1]
        _validate_comments(by_name, filename)
        rows: list[OfficeNode] = []
        last_row = -1
        for match in _ROW.finditer(data.decode("utf-8", errors="replace")):
            body = match[4] or ""
            if not match[2] and "<c" not in body:
                continue
            reference = re.search(r'r="([0-9]+)"', match[1])
            last_row = int(reference[1]) - 1 if reference else last_row + 1
            cells = _row_cells(body, last_row, strings, styles)
            if cells:
                rows.append(OfficeNode("row", children=cells))
        content.append(OfficeNode("sheet", children=rows, metadata={"sheetName": filename}))
    return content


def _shared_strings(data: bytes | None) -> list[str | list[OfficeNode]]:
    result: list[str | list[OfficeNode]] = []
    if data is None:
        return result
    for item in elements(parse_xml(data), "si"):
        runs = elements(item, "r")
        if runs:
            nodes: list[OfficeNode] = []
            for run in runs:
                text = first(run, "t")
                if text is not None:
                    formatting = _font_format(first(run, "rPr"), rich=True)
                    nodes.append(
                        OfficeNode("text", text_content(text), formatting=formatting or None)
                    )
            result.append(nodes)
        else:
            result.append("".join(text_content(node) for node in elements(item, "t")))
    return result


def _font_format(node: Element | None, *, rich: bool = False) -> Formatting:
    result: Formatting = {}
    if node is None:
        return result
    for tag, key in (
        ("b", "bold"),
        ("i", "italic"),
        ("u", "underline"),
        ("strike", "strikethrough"),
    ):
        if elements(node, tag):
            result[key] = True
    size = first(node, "sz")
    if size is not None:
        result["size"] = (attr(size, "val") or ("null" if rich else "")) + "pt"
    color = attr(first(node, "color"), "rgb")
    if color:
        result["color"] = "#" + color[2:]
    font = attr(first(node, "rFont" if rich else "name"), "val")
    if font:
        result["font"] = font
    alignment = attr(first(node, "vertAlign"), "val")
    if alignment in {"subscript", "superscript"}:
        result[alignment] = True
    return result


def _styles(data: bytes | None) -> list[Formatting]:
    if data is None:
        return []
    document = parse_xml(data)
    font_root, fills_root = first(document, "fonts"), first(document, "fills")
    fonts = [_font_format(node) for node in elements(font_root, "font")] if font_root else []
    fills = [_fill(node) for node in elements(fills_root, "fill")] if fills_root else []
    xfs = first(document, "cellXfs")
    result: list[Formatting] = []
    for xf in elements(xfs, "xf") if xfs is not None else []:
        formatting: Formatting = {}
        font_id, fill_id = attr(xf, "fontId"), attr(xf, "fillId")
        if font_id.isdigit() and int(font_id) < len(fonts):
            formatting.update(fonts[int(font_id)])
        if fill_id.isdigit() and int(fill_id) < len(fills) and fills[int(fill_id)]:
            formatting["backgroundColor"] = fills[int(fill_id)]
        alignment = attr(first(xf, "alignment"), "horizontal")
        if alignment in {"center", "right", "justify", "left"}:
            formatting["alignment"] = alignment
        result.append(formatting)
    return result


def _fill(node: Element) -> str:
    foreground = first(first(node, "patternFill"), "fgColor")
    rgb, theme = attr(foreground, "rgb"), attr(foreground, "theme")
    if rgb and rgb != "00000000":
        return "#" + rgb[2:]
    return {"0": "#FFFFFF", "1": "#000000", "2": "#EEECE1", "3": "#1F497D"}.get(theme, "")


def _row_cells(
    body: str, row: int, strings: list[str | list[OfficeNode]], styles: list[Formatting]
) -> list[OfficeNode]:
    cells: list[OfficeNode] = []
    last_col = -1
    for match in _CELL.finditer(body):
        attrs, content = match[1], match[4] or ""
        text, nodes = _cell_value(attrs, content, strings)
        coordinate = re.search(r'r="([A-Z]+)([0-9]+)"', attrs)
        col = _column_number(coordinate[1]) if coordinate else last_col + 1
        last_col = col
        if not text and not nodes:
            continue
        index = re.search(r's="([0-9]+)"', attrs)
        formatting = styles[int(index[1])] if index and int(index[1]) < len(styles) else {}
        if nodes:
            nodes = _merge_runs(nodes, formatting)
        else:
            nodes = [OfficeNode("text", text, formatting=formatting)]
        cells.append(OfficeNode("cell", text, nodes, metadata={"row": row, "col": col}))
    return cells


def _cell_value(
    attrs: str, content: str, strings: list[str | list[OfficeNode]]
) -> tuple[str, list[OfficeNode]]:
    kind = re.search(r't="([a-zA-Z]+)"', attrs)
    value = re.search(r"<v>([\s\S]*?)</v>", content)
    text = re.search(r"<t\b[^>]*>([\s\S]*?)</t>", content)
    if kind and kind[1] == "s" and value:
        number = re.match(r"\s*([+-]?[0-9]+)", value[1])
        index = int(number[1]) if number else -1
        stored = strings[index] if 0 <= index < len(strings) else ""
        if isinstance(stored, list):
            return "".join(node.text for node in stored), stored
        return stored, []
    if kind and kind[1] == "inlineStr" and text:
        return decode_entities(javascript_trim(text[1])), []
    return javascript_trim(value[1]) if value else "", []


def _merge_runs(nodes: list[OfficeNode], cell: Formatting) -> list[OfficeNode]:
    result: list[OfficeNode] = []
    for node in nodes:
        formatting = dict(node.formatting or {})
        for key in ("backgroundColor", "alignment"):
            if cell.get(key):
                formatting[key] = cell[key]
        for key in ("font", "size"):
            if not formatting.get(key) and cell.get(key):
                formatting[key] = cell[key]
        result.append(replace(node, formatting=formatting))
    return result


def _column_number(name: str) -> int:
    result = 0
    for char in name:
        result = result * 26 + ord(char) - ord("A") + 1
    return result - 1


def _validate_comments(files: dict[str, bytes], filename: str) -> None:
    data = files.get("xl/worksheets/_rels/" + filename + ".rels")
    if data is None:
        return
    for relationship in elements(parse_xml(data), "Relationship"):
        if attr(relationship, "Id") and "comments" in attr(relationship, "Type"):
            target = "xl/" + attr(relationship, "Target").replace("../", "", 1)
            if target in files:
                parse_xml(files[target])
