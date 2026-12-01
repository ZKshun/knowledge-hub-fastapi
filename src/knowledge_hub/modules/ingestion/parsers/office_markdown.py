# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Reachable default XLSX/PPTX rules from OfficeParser's MIT MarkdownGenerator."""

import json
import math
import re
from dataclasses import replace
from decimal import Decimal

from knowledge_hub.core.text import JS_WHITESPACE, javascript_trim
from knowledge_hub.modules.ingestion.parsers.office_nodes import (
    OfficeFallbackError,
    OfficeNode,
    node_text,
)

_SPACE = re.escape(JS_WHITESPACE)


def render_markdown(content: list[OfficeNode], metadata: dict[str, object]) -> str:
    output = _frontmatter(metadata)
    optimized = _optimize(content)
    for index, node in enumerate(optimized):
        result = _render(node)
        if index + 1 < len(optimized):
            both_lists = node.kind == optimized[index + 1].kind == "list"
            if not both_lists and not result.endswith("\n\n"):
                result += "\n" if result.endswith("\n") else "\n\n"
        output += result
    return javascript_trim(output + "\n\n")


def _frontmatter(metadata: dict[str, object]) -> str:
    result = "---\n"
    for name in ("title", "author", "created", "modified", "description"):
        value = metadata.get(name)
        if value:
            encoded = str(value) if name in {"created", "modified"} else _json(value)
            result += name + ": " + encoded + "\n"
    custom = metadata.get("customProperties")
    if isinstance(custom, dict):
        for key in _object_keys(custom):
            value = custom[key]
            name = javascript_trim(re.sub(r"[\r\n:]+", " ", str(key)))
            result += name + ": " + _json(value) + "\n"
    return result + "---\n\n"


def _json(value: object) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _number_text(float(value))
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _object_keys(value: dict[str, object]) -> list[str]:
    numeric = [
        key for key in value if re.fullmatch(r"0|[1-9][0-9]*", key) and int(key) < 4294967295
    ]
    return sorted(numeric, key=int) + [key for key in value if key not in numeric]


def _number_text(value: float) -> str:
    if not math.isfinite(value):
        return "null"
    if value == 0:
        return "0"
    if 1e-6 <= abs(value) < 1e21:
        text = format(Decimal(repr(value)), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    coefficient, exponent = repr(value).split("e")
    return coefficient.removesuffix(".0") + "e" + f"{int(exponent):+d}"


def _optimize(nodes: list[OfficeNode]) -> list[OfficeNode]:
    result: list[OfficeNode] = []
    for node in nodes:
        previous = result[-1] if result else None
        if (
            previous is not None
            and node.kind == previous.kind == "text"
            and node.formatting == previous.formatting
            and list(node.metadata.items()) == list(previous.metadata.items())
        ):
            previous.text += node.text
            previous.notes.extend(node.notes)
        else:
            result.append(replace(node, notes=list(node.notes)))
    return result


def _render(node: OfficeNode) -> str:
    children = "".join(_render(child) for child in _optimize(node.children))
    if node.kind == "text":
        result = _text(node)
    elif node.kind == "heading":
        level = node.metadata.get("level", 1)
        result = (
            "#" * min(max(int(level), 1), 6) + " " + children + " {#" + _slug(node_text(node)) + "}"
        )
        alignment = node.metadata.get("alignment")
        if alignment and alignment != "left":
            result = f'<div style="text-align: {alignment}">\n\n{result}\n\n</div>'
        result += "\n\n"
    elif node.kind == "paragraph":
        alignment = node.metadata.get("alignment")
        result = (
            f'<div style="text-align: {alignment}">{children}</div>'
            if alignment and alignment != "left"
            else children
        )
        result = result + "\n\n" if children else ""
    else:
        result = _container(node, children)
    if node.kind == "slide":
        result += "".join(_render(note) for note in node.notes)
    return result


def _container(node: OfficeNode, children: str) -> str:
    if node.kind == "list":
        indentation = int(node.metadata.get("indentation", 0))
        if indentation < 0:
            # This is thrown by ast.to('md'), outside parseOffice's error wrapper.
            raise OfficeFallbackError(f"Invalid count value: {indentation}", prefix=False)
        marker = (
            str(int(node.metadata.get("itemIndex", 0)) + 1) + ". "
            if node.metadata.get("listType") == "ordered"
            else "- "
        )
        return " " * (4 * indentation) + marker + children + "\n"
    if node.kind == "image":
        alt = (
            _escape_text(str(node.metadata.get("altText") or "image"))
            .replace("[", "")
            .replace("]", "")
        )
        source = str(node.metadata.get("attachmentName") or "")
        return "![" + alt + "](" + _url(source) + ")"
    if node.kind == "table":
        return _table(node)
    if node.kind == "sheet":
        return "\n---\n\n" + _table(node) + "\n\n"
    if node.kind == "slide":
        return "\n---\n\n" + children + "\n\n"
    if node.kind == "note":
        return "> **Note:** " + javascript_trim(children) + "\n\n"
    return children


def _text(node: OfficeNode) -> str:
    result = _escape_text(node.text)
    formatting = node.formatting or {}
    for name, prefix, suffix in (
        ("bold", "**", "**"),
        ("italic", "*", "*"),
        ("strikethrough", "~~", "~~"),
        ("underline", "<u>", "</u>"),
        ("subscript", "<sub>", "</sub>"),
        ("superscript", "<sup>", "</sup>"),
    ):
        if formatting.get(name):
            result = prefix + result + suffix
    link = node.metadata.get("link")
    if link:
        destination = str(link)
        if node.metadata.get("linkType") != "external" and destination.startswith("#"):
            destination = "#" + _slug(destination[1:])
        result = "[" + result + "](" + _url(destination) + ")"
    return result


def _table(node: OfficeNode) -> str:
    if not node.children:
        return ""
    rows: list[list[str]] = []
    for row_node in node.children:
        cells: list[str] = []
        last_col = -1
        for cell in (child for child in row_node.children if child.kind == "cell"):
            current_col = int(cell.metadata.get("col", last_col + 1))
            while last_col < current_col - 1:
                cells.append(" ")
                last_col += 1
            text = re.sub(r"\n+", "<br>", javascript_trim(_render(cell))).replace("|", "\\|")
            cells.append(text)
            last_col = current_col
        rows.append(cells)
    width = max(map(len, rows), default=0)
    lines: list[str] = []
    for index, row in enumerate(rows):
        row += [" "] * (width - len(row))
        lines.append("| " + " | ".join(row) + " |\n")
        if index == 0:
            lines.append("| " + " | ".join([" --- "] * width) + " |\n")
    return "\n" + "".join(lines) + "\n"


def _slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_" + _SPACE + r"-]", "", value.lower())
    return re.sub(r"[" + _SPACE + r"_-]+", "-", value).strip("-")


def _escape_text(value: str) -> str:
    return re.sub(r"<(?=[a-zA-Z/!?])", "&lt;", value)


def _url(value: str) -> str:
    value = re.sub(r"[\x00-\x1f\x7f]+", "", javascript_trim(value))
    scheme = re.match(r"^([a-z][a-z0-9+.-]*):", value, re.IGNORECASE | re.ASCII)
    if scheme and scheme[1].lower() not in {"http", "https", "mailto", "tel"}:
        return ""
    return re.sub(r"[" + _SPACE + r"()<>\"`\\]", lambda match: f"%{ord(match[0]):02X}", value)
