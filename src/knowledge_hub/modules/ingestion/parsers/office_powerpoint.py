# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Default PowerPointParser 7.3.0 shape/list/table/notes rules (MIT-derived)."""

import re
from dataclasses import dataclass, field
from xml.dom.minidom import Element

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.parsers.office_nodes import Formatting, Metadata, OfficeNode
from knowledge_hub.modules.ingestion.parsers.office_xml import (
    attr,
    direct,
    elements,
    first,
    parse_xml,
)
from knowledge_hub.modules.ingestion.parsers.office_zip import OfficeFiles

_REL = re.compile(r"ppt/slides/_rels/slide([0-9]+)\.xml\.rels")
_NUMBER = re.compile(r"lide([0-9]+)\.xml")
_ALIGN = {"l": "left", "ctr": "center", "r": "right", "just": "justify"}


@dataclass
class _Lists:
    last_type: str = ""
    last_indent: int = 0
    counters: dict[int, int] = field(default_factory=dict)
    list_id: int = 0

    def metadata(self, kind: str, level: int, alignment: str) -> Metadata:
        if kind != self.last_type:
            self.list_id += 1
            self.counters.clear()
            self.counters[level] = 0
        elif level > self.last_indent:
            self.counters[level] = 0
        else:
            self.counters = {key: value for key, value in self.counters.items() if key <= level}
            self.counters[level] = self.counters.get(level, 0) + 1
        self.last_type, self.last_indent = kind, level
        return {
            "listType": kind,
            "indentation": level,
            "listId": str(self.list_id),
            "itemIndex": self.counters[level],
            "alignment": alignment or "left",
        }

    def reset(self) -> None:
        self.last_type = ""
        self.last_indent = 0


def parse_powerpoint(files: OfficeFiles) -> list[OfficeNode]:
    ordered = sorted(files, key=lambda item: _slide_number(item[0]))
    relations = _relationships(ordered)
    lists = _Lists()
    slides: dict[int, OfficeNode] = {}
    _validate_authors(ordered)
    for name, data in ordered:
        if _skip(name):
            continue
        document = parse_xml(data)
        number = _slide_number(name)
        note, master = "notesSlide" in name, "slideMaster" in name
        tree = first(document, "p:spTree")
        children = _tree(tree, relations.get(number, {}), lists) if tree is not None else []
        if not children or master:
            continue
        if note:
            target = slides.setdefault(
                number, OfficeNode("slide", metadata={"slideNumber": number})
            )
            target.notes.append(
                OfficeNode(
                    "note",
                    children=children,
                    metadata={"slideNumber": number, "noteId": f"slide-note-{number}"},
                )
            )
        else:
            if number in slides:
                slides[number].children = children
            else:
                slides[number] = OfficeNode(
                    "slide", children=children, metadata={"slideNumber": number}
                )
            _validate_comments(ordered, relations.get(number, {}))
    return [slides[number] for number in sorted(slides)]


def _skip(name: str) -> bool:
    return bool(
        re.search(r"ppt/(?:media/|charts/chart\d+\.xml)", name)
        or _REL.search(name)
        or re.search(r"docProps/core\.xml", name)
        or "comment" in name
    )


def _slide_number(name: str) -> int:
    match = _NUMBER.search(name)
    return int(match[1]) if match else 0


def _relationships(files: OfficeFiles) -> dict[int, dict[str, tuple[str, str]]]:
    result: dict[int, dict[str, tuple[str, str]]] = {}
    for name, data in files:
        match = _REL.search(name)
        if match is None:
            continue
        current: dict[str, tuple[str, str]] = {}
        result[int(match[1])] = current
        for rel in elements(parse_xml(data), "Relationship"):
            key, kind, target = attr(rel, "Id"), attr(rel, "Type"), attr(rel, "Target")
            if not key or not kind or not target:
                continue
            category = next(
                (
                    item
                    for item in ("image", "hyperlink", "chart", "slide", "notesSlide", "comments")
                    if "relationships/" + item in kind
                ),
                "other",
            )
            target = target if target.startswith(("http://", "https://")) else target.split("/")[-1]
            current[key] = category, target
    return result


def _tree(
    tree: Element, relationships: dict[str, tuple[str, str]], lists: _Lists
) -> list[OfficeNode]:
    nodes: list[OfficeNode] = []
    for child in direct(tree):
        if child.tagName == "p:sp":
            nodes.extend(_shape(child, relationships, lists))
        elif child.tagName == "p:pic":
            image = _image(child, relationships)
            if image is not None:
                nodes.append(image)
        elif child.tagName == "p:graphicFrame":
            table = first(child, "a:tbl")
            if table is not None:
                parsed = _table(table)
                if parsed.children:
                    nodes.append(parsed)
        elif child.tagName == "p:grpSp":
            nested = first(child, "p:spTree")
            if nested is not None:
                nodes.extend(_tree(nested, relationships, lists))
    return nodes


def _image(node: Element, relationships: dict[str, tuple[str, str]]) -> OfficeNode | None:
    identifier = attr(first(node, "a:blip"), "r:embed")
    relation = relationships.get(identifier)
    if relation is None or relation[0] != "image":
        return None
    description = attr(first(first(node, "p:nvPicPr"), "p:cNvPr"), "descr")
    metadata: Metadata = {"attachmentName": relation[1]}
    if description:
        metadata["altText"] = description
    return OfficeNode("image", metadata=metadata)


def _shape(
    node: Element, relationships: dict[str, tuple[str, str]], lists: _Lists
) -> list[OfficeNode]:
    ph = first(first(first(node, "p:nvSpPr"), "p:nvPr"), "p:ph")
    title = attr(ph, "type") in {"title", "ctrTitle"}
    body = first(node, "p:txBody")
    if body is None:
        return []
    result: list[OfficeNode] = []
    for paragraph in elements(body, "a:p"):
        props = first(paragraph, "a:pPr")
        alignment = _ALIGN.get(attr(props, "algn"), "")
        kind, level = _list_kind(props)
        metadata: Metadata = {"level": 1} if title else {}
        if alignment:
            metadata["alignment"] = alignment
        active = OfficeNode("heading" if title else "paragraph", metadata=metadata)
        if kind:
            active.kind = "list"
            active.metadata = lists.metadata(kind, level, alignment)
        else:
            lists.reset()
        result.append(active)
        result.extend(_paragraph(paragraph, active, relationships, kind, alignment))
    return [item for item in result if javascript_trim(item.text) or item.children]


def _list_kind(props: Element | None) -> tuple[str, int]:
    level = attr(props, "lvl")
    number = re.match(r"[+-]?[0-9]+", level)
    value = int(number[0]) if number else 0
    if first(props, "a:buAutoNum") is not None:
        return "ordered", value
    if any(first(props, tag) is not None for tag in ("a:buChar", "a:buBlip", "a:bu")):
        return "unordered", value
    return "", value


def _paragraph(
    paragraph: Element,
    active: OfficeNode,
    relationships: dict[str, tuple[str, str]],
    list_kind: str,
    alignment: str,
) -> list[OfficeNode]:
    additional: list[OfficeNode] = []
    for child in direct(paragraph):
        if child.tagName in {"a:r", "a:fld"}:
            text = first(child, "a:t")
            if text is not None and text.firstChild is not None:
                value = text.firstChild.nodeValue or ""
                active.text += value
                item = OfficeNode("text", value, formatting=_run_format(first(child, "a:rPr")))
                item.metadata = _link(child, relationships)
                active.children.append(item)
        elif child.tagName == "a:br":
            if list_kind:
                active = OfficeNode("paragraph", metadata={"alignment": alignment or "left"})
                additional.append(active)
            else:
                active.text += "\n"
                active.children.append(OfficeNode("text", "\n"))
    return additional


def _link(run: Element, relationships: dict[str, tuple[str, str]]) -> Metadata:
    click = first(run, "a:hlinkClick")
    if click is None:
        return {}
    relation = relationships.get(attr(click, "r:id"))
    if relation is not None and relation[0] in {"hyperlink", "slide"}:
        return {
            "link": relation[1],
            "linkType": "external" if relation[0] == "hyperlink" else "internal",
        }
    action = attr(click, "action")
    return {"link": action, "linkType": "internal"} if action else {}


def _run_format(props: Element | None, *, table: bool = False) -> Formatting:
    result: Formatting = {}
    for attribute, expected, name in (
        ("b", "1", "bold"),
        ("i", "1", "italic"),
        ("u", "sng", "underline"),
        ("strike", "sngStrike", "strikethrough"),
    ):
        if attr(props, attribute) == expected:
            result[name] = True
    for tag, name in (("a:solidFill", "color"), ("a:highlight", "backgroundColor")):
        if table and name == "backgroundColor":
            continue
        color = attr(first(first(props, tag), "a:srgbClr"), "val")
        if color:
            result[name] = "#" + color
    font = attr(first(props, "a:latin"), "typeface")
    if font:
        result["font"] = font
    size = attr(props, "sz")
    if size:
        result["size"] = str(int(size) / 100).removesuffix(".0") + "pt"
    baseline = attr(props, "baseline")
    if baseline and not table:
        number = int(baseline)
        if number:
            result["subscript" if number < 0 else "superscript"] = True
    return result


def _table(table: Element) -> OfficeNode:
    rows: list[OfficeNode] = []
    for row_index, row in enumerate(elements(table, "a:tr")):
        cells: list[OfficeNode] = []
        for col, cell in enumerate(elements(row, "a:tc")):
            paragraphs: list[OfficeNode] = []
            body = first(cell, "a:txBody")
            for paragraph in elements(body, "a:p") if body is not None else []:
                runs: list[OfficeNode] = []
                for run in elements(paragraph, "a:r"):
                    text = first(run, "a:t")
                    if text is not None and text.firstChild is not None:
                        runs.append(
                            OfficeNode(
                                "text",
                                text.firstChild.nodeValue or "",
                                formatting=_run_format(first(run, "a:rPr"), table=True),
                            )
                        )
                paragraphs.append(OfficeNode("paragraph", "".join(run.text for run in runs), runs))
            cells.append(
                OfficeNode(
                    "cell",
                    "".join(item.text for item in paragraphs),
                    paragraphs,
                    metadata={"row": row_index, "col": col},
                )
            )
        rows.append(OfficeNode("row", children=cells))
    return OfficeNode("table", children=rows)


def _validate_authors(files: OfficeFiles) -> None:
    data = next((data for name, data in files if name == "ppt/commentAuthors.xml"), None)
    if data is not None:
        parse_xml(data)


def _validate_comments(files: OfficeFiles, relationships: dict[str, tuple[str, str]]) -> None:
    for kind, target in relationships.values():
        if kind == "comments":
            data = next((data for name, data in files if name.endswith(target)), None)
            if data is not None:
                parse_xml(data)
