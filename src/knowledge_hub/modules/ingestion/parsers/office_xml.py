# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT) / xmldom 0.9.10 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""OfficeParser's tag-name DOM helpers and XML boundary, separate from DOCX DOM."""

import re
from xml.dom.minidom import Document, Element, Node, parseString
from xml.parsers.expat import ExpatError

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.parsers.office_nodes import OfficeFallbackError


def parse_xml(data: bytes | str) -> Document:
    text = data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data
    text = text[1:] if text.startswith("\ufeff") else javascript_trim(text)
    text = re.sub("[\r\u0085\u2028]", "\n", re.sub("\r[\n\u0085]", "\n", text))
    try:
        return parseString(_protect_entities(text))
    except ExpatError as exc:
        raise OfficeFallbackError(_xml_failure(text, exc)) from exc


def _protect_entities(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        name = match[1]
        if name and name not in {"amp", "lt", "gt", "quot", "apos"}:
            # xmldom logs this recoverable XML error and retains the literal text.
            return "&amp;" + name + ";"
        return match[0]

    return re.sub(r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|&([A-Za-z_][\w.-]*);", replace, text)


def _xml_failure(text: str, error: ExpatError) -> str:
    tags = list(re.finditer(r"<(/?)([\w:.-]+)\b([^<>]*?)>", text))
    if not tags:
        return "missing root element"
    if error.code == 27:
        return "NamespaceError: prefix is non-null and namespace is null"
    if error.code == 8:
        return _duplicate_attribute(tags)
    stack: list[str] = []
    for tag in tags:
        if tag[1]:
            if stack and stack[-1] != tag[2]:
                return f'Opening and ending tag mismatch: "{stack[-1]}" != "{tag[2]}"'
            if stack:
                stack.pop()
        elif not tag[3].endswith("/"):
            stack.append(tag[2])
    return "unclosed xml tag(s): " + ", ".join(stack) if stack else "invalid XML"


def _duplicate_attribute(tags: list[re.Match[str]]) -> str:
    for tag in tags:
        seen: set[str] = set()
        for name in re.findall(r"([\w:.-]+)\s*=\s*['\"]", tag[3]):
            if name in seen:
                return f"Attribute {name} redefined"
            seen.add(name)
    return "invalid XML"


def elements(node: Document | Element, tag: str) -> list[Element]:
    found = list(node.getElementsByTagName(tag))
    if not found and ":" in tag:
        found = list(node.getElementsByTagName(tag.split(":")[-1]))
    return found


def first(node: Document | Element | None, tag: str) -> Element | None:
    if node is None:
        return None
    # getFirstElementByTagName uses the exact tag, unlike getElementsByTagName.
    found = node.getElementsByTagName(tag)
    return found[0] if found else None


def direct(node: Element) -> list[Element]:
    return [child for child in node.childNodes if isinstance(child, Element)]


def text_content(node: Node | None) -> str:
    if node is None:
        return ""
    if node.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
        return node.nodeValue or ""
    return "".join(
        text_content(child) for child in node.childNodes if child.nodeType != Node.COMMENT_NODE
    )


def attr(node: Element | None, name: str) -> str:
    return node.getAttribute(name) if node is not None else ""


def decode_entities(text: str) -> str:
    named = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}

    def replace(match: re.Match[str]) -> str:
        entity = match[1]
        if entity.startswith("#"):
            hexadecimal = entity[1:2].lower() == "x"
            digits = entity[2:] if hexadecimal else entity[1:]
            prefix = re.match(r"[0-9a-fA-F]+" if hexadecimal else r"[0-9]+", digits)
            if prefix:
                try:
                    return chr(int(prefix[0], 16 if hexadecimal else 10))
                except ValueError as exc:
                    raise OfficeFallbackError("Invalid code point") from exc
        return named.get(entity, match[0])

    return re.sub(r"&([^;]+);", replace, text)
