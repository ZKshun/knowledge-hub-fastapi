# Portions adapted to Python on 2026-12-01 from:
# Turndown 7.2.4 / collapse-whitespace (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Mammoth HTML DOM and Turndown 7.2.4 whitespace traversal.

Whitespace traversal is derived from Turndown's collapse-whitespace adaptation
(Luc Thevenard, MIT); conversion rules are Dom Christie, MIT. See project notices.
"""

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from knowledge_hub.core.text import JS_WHITESPACE

BLOCK = frozenset(
    """address article aside audio blockquote body canvas center dd dir div dl dt
fieldset figcaption figure footer form frameset h1 h2 h3 h4 h5 h6 header hgroup hr html
isindex li main menu nav noframes noscript ol output p pre section table tbody td tfoot
th thead tr ul""".split()
)
VOID = frozenset(
    """area base br col command embed hr img input keygen link meta param source
track wbr""".split()
)
MEANINGFUL = frozenset("a table thead tbody tfoot th td iframe script audio video".split())
_SPACE = re.escape(JS_WHITESPACE)
_EDGES = re.compile(
    rf"^(([ \t\r\n]*)([{_SPACE}]*))(?:(?=[^{_SPACE}])[\s\S]*[^{_SPACE}])?"
    rf"(([{_SPACE}]*?)([ \t\r\n]*))$"
)


@dataclass(eq=False)
class Node:
    tag: str
    data: str = ""
    attrs: dict[str, str] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)
    parent: "Node | None" = field(default=None, repr=False)

    @property
    def text(self) -> str:
        return self.data if self.tag == "#text" else "".join(child.text for child in self.children)

    @property
    def previous(self) -> "Node | None":
        if self.parent is None:
            return None
        index = self.parent.children.index(self)
        return self.parent.children[index - 1] if index else None

    @property
    def following(self) -> "Node | None":
        if self.parent is None:
            return None
        index = self.parent.children.index(self) + 1
        return self.parent.children[index] if index < len(self.parent.children) else None

    @property
    def first(self) -> "Node | None":
        return self.children[0] if self.children else None

    def append(self, child: "Node") -> None:
        child.parent = self
        self.children.append(child)

    def descendants(self) -> list["Node"]:
        return [node for child in self.children for node in [child, *child.descendants()]]

    def outer_html(self) -> str:
        if self.tag == "#text":
            return _escape_html(self.data)
        attrs = "".join(
            f' {key}="{_escape_html(value, attribute=True)}"' for key, value in self.attrs.items()
        )
        opening = f"<{self.tag}{attrs}>"
        if self.tag in VOID:
            return opening
        return opening + "".join(child.outer_html() for child in self.children) + f"</{self.tag}>"


def _escape_html(value: str, *, attribute: bool = False) -> str:
    value = value.replace("&", "&amp;").replace("\u00a0", "&nbsp;")
    if attribute:
        return value.replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")
    return value.replace("<", "&lt;").replace(">", "&gt;")


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("x-turndown")
        self.stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Domino inserts a TBODY for valid Mammoth tables containing direct TRs.
        if tag == "tr" and self.stack[-1].tag == "table":
            body = Node("tbody")
            self.stack[-1].append(body)
            self.stack.append(body)
        node = Node(tag, attrs={key: value or "" for key, value in attrs})
        self.stack[-1].append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        # Browsers coalesce adjacent character tokens into a single text node.
        previous = self.stack[-1].children[-1] if self.stack[-1].children else None
        if previous is not None and previous.tag == "#text":
            previous.data += data
        else:
            self.stack[-1].append(Node("#text", data=data))

    def handle_comment(self, data: str) -> None:
        self.stack[-1].append(Node("#comment", data=data))


def parse_html(html: str) -> Node:
    parser = _Parser()
    parser.feed(html.replace("\r\n", "\n").replace("\r", "\n"))
    parser.close()
    collapse_whitespace(parser.root)
    return parser.root


def _next(previous: Node | None, current: Node) -> Node | None:
    if (previous is not None and previous.parent is current) or current.tag == "pre":
        return current.following or current.parent
    return current.first or current.following or current.parent


def _remove(node: Node) -> Node | None:
    following = node.following or node.parent
    if node.parent is not None:
        node.parent.children.remove(node)
    return following


@dataclass
class _WhitespaceState:
    previous_text: Node | None = None
    keep_leading: bool = False

    def element(self, node: Node) -> None:
        if node.tag in BLOCK or node.tag == "br":
            if self.previous_text is not None:
                self.previous_text.data = re.sub(" $", "", self.previous_text.data)
            self.previous_text = None
            self.keep_leading = False
        elif node.tag in VOID or node.tag == "pre":
            self.previous_text = None
            self.keep_leading = True
        elif self.previous_text is not None:
            self.keep_leading = False

    def text(self, node: Node) -> bool:
        text = re.sub(r"[ \r\n\t]+", " ", node.data)
        unprotected = self.previous_text is None or self.previous_text.data.endswith(" ")
        if unprotected and not self.keep_leading and text.startswith(" "):
            text = text[1:]
        if not text:
            return False
        node.data = text
        self.previous_text = node
        return True


def collapse_whitespace(root: Node) -> None:
    """Retain Turndown's enter/leave block traversal and void-space protection."""
    state = _WhitespaceState()
    previous = None
    node = _next(previous, root)
    while node is not None and node is not root:
        if node.tag == "#text":
            if not state.text(node):
                node = _remove(node)
                continue
        elif node.tag.startswith("#"):
            node = _remove(node)
            continue
        else:
            state.element(node)
        following = _next(previous, node)
        previous, node = node, following
    if state.previous_text is not None:
        state.previous_text.data = re.sub(" $", "", state.previous_text.data)
        if not state.previous_text.data:
            _remove(state.previous_text)


def is_blank(node: Node) -> bool:
    if node.tag in VOID or node.tag in MEANINGFUL or node.text.strip(JS_WHITESPACE):
        return False
    return not any(child.tag in VOID | MEANINGFUL for child in node.descendants())


def flanking_whitespace(node: Node) -> tuple[str, str]:
    if node.tag in BLOCK:
        return "", ""
    match = _EDGES.fullmatch(node.text)
    if match is None:
        return "", ""
    leading, leading_ascii, leading_other, trailing, trailing_other, trailing_ascii = match.groups()
    if leading_ascii and _flanked(node.previous, left=True):
        leading = leading_other
    if trailing_ascii and _flanked(node.following, left=False):
        trailing = trailing_other
    return leading, trailing


def _flanked(sibling: Node | None, *, left: bool) -> bool:
    if sibling is None or sibling.tag in BLOCK:
        return False
    return sibling.text.endswith(" ") if left else sibling.text.startswith(" ")
