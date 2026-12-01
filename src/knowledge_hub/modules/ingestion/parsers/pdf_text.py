# Portions adapted to Python on 2026-12-01 from:
# pdf-parse 2.4.5 / PDF.js 5.4.296 (Apache-2.0)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Positioned text rules ported from PDF.js 5.4.296 and pdf-parse 2.4.5.

The PDF decoder supplies glyphs; its layout/text extraction is deliberately unused.
See docs/versions/v2/pdf-implementation.md and THIRD_PARTY_NOTICES.md.
"""

import math
import re
import unicodedata
from dataclasses import dataclass, field

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.parsers.pdf_bidi import bidi

Matrix = tuple[float, float, float, float, float, float]

_NORMALIZE = re.compile(
    "([\u00a0\u00b5\u037e\u0eb3\u2000-\u200a\u202f\u2126\ufb00-\ufb04\ufb06"
    "\ufb20-\ufb36\ufb38-\ufb3c\ufb3e\ufb40-\ufb41\ufb43-\ufb44\ufb46-\ufba1"
    "\ufba4-\ufba9\ufbae-\ufbb1\ufbd3-\ufbdc\ufbde-\ufbe7\ufbea-\ufbf8\ufbfc-\ufbfd"
    "\ufc00-\ufc5d\ufc64-\ufcf1\ufcf5-\ufd3d\ufd88\ufdf4\ufdfa-\ufdfb\ufe71\ufe77"
    "\ufe79\ufe7b\ufe7d]+)|(\ufb05+)"
)


def _normalize_unicode(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        if match.group(1):
            return unicodedata.normalize("NFKC", match.group(1))
        return "\u017ft" if match.group(2) == "\ufb05" else "undefined"

    return _NORMALIZE.sub(replace, value)


@dataclass(slots=True)
class TextItem:
    text: str
    x: float
    y: float
    width: float
    height: float
    has_eol: bool = False


@dataclass(frozen=True, slots=True)
class Glyph:
    text: str
    matrix: Matrix
    advance: float
    font_size: float
    scale: float
    vertical: bool
    end: tuple[float, float]

    @property
    def height(self) -> float:
        return math.hypot(self.matrix[2], self.matrix[3])


@dataclass(slots=True)
class TextBuilder:
    page_width: float
    page_height: float
    clip: tuple[float, float, float, float] | None = None
    items: list[TextItem] = field(default_factory=list)
    current: TextItem | None = None
    previous: Matrix | None = None
    width: float = 0
    height: float = 0
    scale: float = 1
    vertical: bool = False
    last_chars: list[str] = field(default_factory=lambda: [" ", " "])
    last_pos: int = 0

    def reset_chars(self) -> None:
        self.last_chars[:] = [" ", " "]
        self.last_pos = 0

    def save_char(self, value: str) -> bool:
        following = (self.last_pos + 1) % 2
        add_space = self.last_chars[self.last_pos] != " " and self.last_chars[following] == " "
        self.last_chars[self.last_pos] = value
        self.last_pos = following
        return add_space

    def flush(self) -> None:
        if self.current is None:
            return
        self.current.width = abs(self.width * self.scale)
        self.current.height = abs(self.height * self.scale) if self.vertical else abs(self.height)
        self.current.text = bidi(_normalize_unicode(self.current.text), vertical=self.vertical)
        self.items.append(self.current)
        self.current = None

    def _eol(self, glyph: Glyph) -> None:
        self.reset_chars()
        if self.current is not None:
            self.current.has_eol = True
            self.flush()
        else:
            self.items.append(
                TextItem("", glyph.matrix[4], self.page_height - glyph.matrix[5], 0, 0, True)
            )

    def _whitespace(self, distance: float, glyph: Glyph) -> None:
        transform = self.previous or glyph.matrix
        self.items.append(
            TextItem(
                " ",
                transform[4],
                self.page_height - transform[5],
                0 if self.vertical else abs(distance),
                abs(distance) if self.vertical else 0,
            )
        )

    def _ensure(self, glyph: Glyph) -> None:
        if self.current is not None:
            return
        self.scale = glyph.scale
        self.vertical = glyph.vertical
        self.width = math.hypot(glyph.matrix[0], glyph.matrix[1]) if glyph.vertical else 0
        self.height = 0 if glyph.vertical else glyph.height
        self.current = TextItem("", glyph.matrix[4], self.page_height - glyph.matrix[5], 0, 0)

    @staticmethod
    def _unrotate(matrix: Matrix) -> tuple[float, float]:
        a, b, c, d, x, y = matrix
        if a and b == c == 0:
            return (x, y) if a > 0 else (-x, -y)
        if b and a == d == 0:
            return (y, x) if b > 0 else (-y, -x)
        scale = math.hypot(a, b) or 1
        return ((a * x + b * y) / scale, (c * x + d * y) / scale)

    def _spacing(self, advance: float, orientation: float, glyph: Glyph) -> None:
        if advance <= orientation * glyph.font_size * 0.03:
            self.reset_chars()
        if advance <= orientation * glyph.font_size * 0.102:
            whitespace = (
                self.last_chars[self.last_pos] != " "
                and self.last_chars[(self.last_pos + 1) % 2] == " "
            )
            if whitespace:
                self.reset_chars()
                self.flush()
                self._whitespace(advance, glyph)
            else:
                self._advance(advance)
            return
        in_flow = (
            orientation * glyph.font_size * 0.102 <= advance <= orientation * glyph.font_size * 0.6
        )
        if not in_flow:
            self.flush()
            self.reset_chars()
            self._whitespace(advance, glyph)
            return
        if self.current is not None:
            self.reset_chars()
            self.current.text += " "
            self._advance(advance)
        else:
            self.reset_chars()
            self._whitespace(advance, glyph)

    def _advance(self, distance: float) -> None:
        if self.vertical:
            self.height += distance
        else:
            self.width += distance

    def _compare(self, glyph: Glyph) -> None:
        if self.previous is None or self.previous[4:] == glyph.matrix[4:]:
            return
        x, y = self._unrotate(glyph.matrix)
        last_x, last_y = self._unrotate(self.previous)
        along = (last_y - y if glyph.vertical else x - last_x) / (self.scale or 1)
        across = x - last_x if glyph.vertical else y - last_y
        extent = self.width if glyph.vertical else self.height
        length = self.height if glyph.vertical else self.width
        orientation = math.copysign(1, length) if length else 0
        if along < orientation * glyph.font_size * -0.2:
            if abs(across) > 0.5 * extent:
                self._eol(glyph)
            else:
                self.reset_chars()
                self.flush()
            return
        if abs(across) > extent:
            self._eol(glyph)
            return
        self._spacing(along, orientation, glyph)
        if abs(across) > extent * 0.25:
            self.flush()

    def add(self, glyph: Glyph) -> None:
        if glyph.text and javascript_trim(glyph.text[0]) == "":
            self.save_char(" ")
            return
        if not glyph.text or unicodedata.category(glyph.text[-1]) == "Cf":
            return
        x, y = glyph.matrix[4:]
        left, bottom, right, top = self.clip or (0, 0, self.page_width, self.page_height)
        if x + abs(glyph.advance) < left or x > right or y < bottom or y > top:
            return
        if not any(unicodedata.category(char) == "Mn" for char in glyph.text):
            self._compare(glyph)
        self._ensure(glyph)
        assert self.current is not None
        if self.save_char(glyph.text):
            self.current.text += " "
        self.current.text += glyph.text
        self._advance(abs(glyph.advance) if glyph.vertical else glyph.advance)
        if glyph.advance:
            a, b, c, d, _, _ = glyph.matrix
            self.previous = (a, b, c, d, *glyph.end)


def page_text(items: list[TextItem]) -> str:
    """Direct application of pdf-parse getPageText's default parameters."""
    parts: list[str] = []
    last_x: float | None = None
    last_y: float | None = None
    line_height = 0.0
    for item in items:
        value = item.text
        if last_y is not None and abs(last_y - item.y) > 4.6:
            has_newline = value.startswith("\n") or (not javascript_trim(value) and item.has_eol)
            if parts and not parts[-1].endswith("\n") and not has_newline:
                if abs(last_y - item.y) - 1 > line_height:
                    parts.append("\n")
                    line_height = 0
        if last_y is not None and abs(last_y - item.y) < 4.6:
            if last_x is not None and abs(last_x - item.x) > 7:
                value = "\t" + value
        parts.append(value)
        last_x, last_y = item.x + item.width, item.y
        line_height = max(line_height, item.height)
        if item.has_eol:
            parts.append("\n")
        if item.has_eol or value.endswith("\n"):
            line_height = 0
    return "".join(parts)
