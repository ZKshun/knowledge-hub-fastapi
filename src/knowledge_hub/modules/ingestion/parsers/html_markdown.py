# Portions adapted to Python on 2026-12-01 from:
# Turndown 7.2.4 / turndown-plugin-gfm 1.0.2 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Fixed Turndown 7.2.4/GFM 1.0.2 rules used by the original DOCX parser.

Derived from Dom Christie's MIT-licensed Turndown and GFM rules; see project
THIRD_PARTY_NOTICES and docs/versions/v2/docx-implementation.md for exact sources.
"""

import math
import re
from collections.abc import Callable
from decimal import Decimal

from knowledge_hub.core.text import JS_WHITESPACE, javascript_trim
from knowledge_hub.modules.ingestion.parsers.html_dom import (
    BLOCK,
    Node,
    flanking_whitespace,
    is_blank,
    parse_html,
)

_SPACE = re.escape(JS_WHITESPACE)


def html_to_markdown(html: str) -> str:
    """Use the original ATX/fenced/`-`/inlined-link configuration, before cleanMarkdown."""
    output = _process(parse_html(html))
    return output.lstrip("\t\r\n").rstrip(JS_WHITESPACE)


def _join(output: str, replacement: str) -> str:
    left = output.rstrip("\n")
    right = replacement.lstrip("\n")
    newlines = max(len(output) - len(left), len(replacement) - len(right))
    return left + "\n" * min(newlines, 2) + right


def _process(parent: Node, *, code: bool = False) -> str:
    output = ""
    for node in parent.children:
        if node.tag == "#text":
            replacement = node.data if code else escape_markdown(node.data)
        else:
            replacement = _replacement(node, code=code or node.tag == "code")
        output = _join(output, replacement)
    return output


def _replacement(node: Node, *, code: bool) -> str:
    blank = is_blank(node)
    leading, trailing = flanking_whitespace(node)
    content = _process(node, code=code)
    if leading or trailing:
        content = javascript_trim(content)
    if blank:
        result = "\n\n" if node.tag in BLOCK else ""
    else:
        rule = _gfm_rule(node) or _block_rule(node) or _inline_rule(node)
        result = rule(content, node) if rule is not None else _default(content, node)
    return leading + result + trailing


def _default(content: str, node: Node) -> str:
    return "\n\n" + content + "\n\n" if node.tag in BLOCK else content


type Rule = Callable[[str, Node], str]


def _gfm_rule(node: Node) -> Rule | None:
    if (
        node.attrs.get("type", "").lower() == "checkbox"
        and node.parent is not None
        and node.parent.tag == "li"
    ):
        return lambda content, item: ("[x]" if "checked" in item.attrs else "[ ]") + " "
    if node.tag in {"thead", "tbody", "tfoot"}:
        return lambda content, item: content
    if node.tag == "table":
        rows = _table_rows(node)
        if not rows:
            raise ValueError("Cannot read properties of undefined (reading 'parentNode')")
        if _heading_row(rows[0]):
            return lambda content, item: "\n\n" + content.replace("\n\n", "\n", 1) + "\n\n"
        return lambda content, item: "\n\n" + item.outer_html() + "\n\n"
    if node.tag == "tr":
        return _table_row
    if node.tag in {"th", "td"}:
        return _cell
    if node.tag in {"del", "s", "strike"}:
        return lambda content, item: "~" + content + "~"
    if (
        node.tag == "div"
        and node.first is not None
        and node.first.tag == "pre"
        and re.search(r"highlight-(?:text|source)-([a-z0-9]+)", node.attrs.get("class", ""))
    ):
        return _highlighted
    return None


def _block_rule(node: Node) -> Rule | None:
    if node.tag in {"p", "ul", "ol", "li", "blockquote", "pre", "hr"}:
        rules: dict[str, Rule] = {
            "p": lambda content, item: "\n\n" + content + "\n\n",
            "ul": _list,
            "ol": _list,
            "li": _list_item,
            "blockquote": _blockquote,
            "pre": _pre,
            "hr": lambda content, item: "\n\n* * *\n\n",
        }
        return rules[node.tag]
    if re.fullmatch("h[1-6]", node.tag):
        return lambda content, item: "\n\n" + "#" * int(item.tag[1]) + " " + content + "\n\n"
    return None


def _inline_rule(node: Node) -> Rule | None:
    if node.tag == "a" and node.attrs.get("href"):
        return _link
    if node.tag in {"em", "i", "strong", "b"}:
        return _emphasis
    if node.tag == "code":
        parent_pre = node.parent is not None and node.parent.tag == "pre"
        if not (parent_pre and node.previous is None and node.following is None):
            return _inline_code
    if node.tag == "br":
        return lambda content, item: "  \n"
    if node.tag == "img":
        return _image
    return None


def _blockquote(content: str, node: Node) -> str:
    return "\n\n" + re.sub("^", "> ", content.strip("\n"), flags=re.MULTILINE) + "\n\n"


def _list(content: str, node: Node) -> str:
    parent = node.parent
    if parent is not None and parent.tag == "li":
        elements = [child for child in parent.children if child.tag != "#text"]
        if elements and elements[-1] is node:
            return "\n" + content
    return "\n\n" + content + "\n\n"


def _list_item(content: str, node: Node) -> str:
    prefix = "-   "
    parent = node.parent
    if parent is not None and parent.tag == "ol":
        children = [child for child in parent.children if child.tag != "#text"]
        index = children.index(node)
        # Domino's HTML ol.start attribute remains raw; Turndown uses JS Number.
        start = _number(parent.attrs.get("start") or "1")
        number = start + index
        label = _number_label(number)
        prefix = label + ".  "
    paragraph = content.endswith("\n")
    content = content.strip("\n") + ("\n" if paragraph else "")
    content = content.replace("\n", "\n" + " " * len(prefix))
    return prefix + content + ("\n" if node.following is not None else "")


def _number(value: str) -> float:
    value = javascript_trim(value)
    try:
        if value.lower().startswith(("0x", "0b", "0o")):
            return float(int(value, 0))
        return float(value or "0")
    except ValueError:
        return float("nan")


def _number_label(value: float) -> str:
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    if 1e-6 <= abs(value) < 1e21:
        text = format(Decimal(repr(value)), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text
    coefficient, exponent = repr(value).split("e")
    return coefficient.removesuffix(".0") + "e" + f"{int(exponent):+d}"


def _pre(content: str, node: Node) -> str:
    child = node.first
    if child is None or child.tag != "code":
        return _default(content, node)
    match = re.search(r"language-([^" + _SPACE + "]+)", child.attrs.get("class", ""))
    language = match[1] if match else ""
    size = max((len(run) + 1 for run in re.findall(r"^`{3,}", child.text, re.MULTILINE)), default=3)
    fence = "`" * max(size, 3)
    code = re.sub("\n$", "", child.text, count=1)
    return f"\n\n{fence}{language}\n{code}\n{fence}\n\n"


def _inline_code(content: str, node: Node) -> str:
    if not content:
        return ""
    content = re.sub(r"\r?\n|\r", " ", content)
    padding = " " if re.search(r"^`|^ .*?[^ ].* $|`$", content) else ""
    delimiter = "`"
    runs = re.findall(r"`+", content)
    while delimiter in runs:
        delimiter += "`"
    return delimiter + padding + content + padding + delimiter


def _emphasis(content: str, node: Node) -> str:
    if not javascript_trim(content):
        return ""
    marker = "_" if node.tag in {"em", "i"} else "**"
    return marker + content + marker


def _clean_attribute(value: str) -> str:
    return re.sub(r"(\n+[" + _SPACE + r"]*)+", "\n", value)


def _destination(value: str) -> str:
    value = re.sub(r"([<>()])", r"\\\1", value)
    return "<" + value + ">" if " " in value else value


def _title(value: str) -> str:
    title = _clean_attribute(value).replace('"', '\\"')
    return ' "' + title + '"' if title else ""


def _link(content: str, node: Node) -> str:
    return (
        "["
        + content
        + "]("
        + _destination(node.attrs["href"])
        + _title(node.attrs.get("title", ""))
        + ")"
    )


def _image(content: str, node: Node) -> str:
    source = _destination(node.attrs.get("src", ""))
    alt = escape_markdown(_clean_attribute(node.attrs.get("alt", "")))
    return "![" + alt + "](" + source + _title(node.attrs.get("title", "")) + ")" if source else ""


def _heading_row(row: Node) -> bool:
    parent = row.parent
    if parent is None:
        return False
    if parent.tag == "thead":
        return True
    first_body = parent.tag == "tbody" and (
        parent.previous is None
        or (parent.previous.tag == "thead" and not javascript_trim(parent.previous.text))
    )
    return (
        parent.first is row
        and (parent.tag == "table" or first_body)
        and all(child.tag == "th" for child in row.children)
    )


def _table_rows(table: Node) -> list[Node]:
    sections = [child for child in table.children if child.tag == "thead"]
    sections += [child for child in table.children if child.tag not in {"thead", "tfoot"}]
    sections += [child for child in table.children if child.tag == "tfoot"]
    rows: list[Node] = []
    for child in sections:
        if child.tag == "tr":
            rows.append(child)
        elif child.tag in {"thead", "tbody", "tfoot"}:
            rows.extend(row for row in child.children if row.tag == "tr")
    return rows


def _cell(content: str, node: Node) -> str:
    prefix = "| " if node.parent is not None and node.parent.first is node else " "
    return prefix + content + " |"


def _table_row(content: str, node: Node) -> str:
    border = ""
    if _heading_row(node):
        alignments = {"left": ":--", "right": "--:", "center": ":-:"}
        for child in node.children:
            border += _cell(alignments.get(child.attrs.get("align", "").lower(), "---"), child)
    return "\n" + content + ("\n" + border if border else "")


def _highlighted(content: str, node: Node) -> str:
    match = re.search(r"highlight-(?:text|source)-([a-z0-9]+)", node.attrs.get("class", ""))
    language = match[1] if match else ""
    code = node.first.text if node.first is not None else ""
    return f"\n\n```{language}\n{code}\n```\n\n"


def escape_markdown(text: str) -> str:
    for character in ("\\", "*"):
        text = text.replace(character, "\\" + character)
    for pattern in (r"^-", r"^\+ ", r"^(=+)", r"^(#{1,6}) "):
        text = re.sub(pattern, lambda match: "\\" + match[0], text)
    text = text.replace("`", "\\`")
    text = re.sub(r"^~~~", r"\\~~~", text)
    text = text.replace("[", "\\[").replace("]", "\\]")
    text = re.sub(r"^>", r"\\>", text)
    text = text.replace("_", "\\_")
    return re.sub(r"^([0-9]+)\. ", r"\1\\. ", text)
