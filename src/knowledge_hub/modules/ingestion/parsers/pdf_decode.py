# Portions adapted to Python on 2026-12-01 from:
# PDF.js 5.4.296 (Apache-2.0) / pdfminer.six 20260107 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Decode PDF operators into the source parser's geometric input model."""

import io
import math
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from pdfminer.pdfcolor import PDFColorSpace
from pdfminer.pdfdevice import PDFTextDevice, PDFTextSeq
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdffont import PDFFont, PDFSimpleFont, PDFUnicodeNotDefined
from pdfminer.pdfinterp import PDFGraphicState, PDFPageInterpreter, PDFResourceManager, PDFTextState
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser
from pdfminer.utils import Matrix, PathSegment, Rect, apply_matrix_pt, mult_matrix, translate_matrix

from knowledge_hub.modules.ingestion.parsers.pdf_tables import Line
from knowledge_hub.modules.ingestion.parsers.pdf_text import Glyph, TextBuilder, TextItem


@dataclass(slots=True)
class DecodedPage:
    items: list[TextItem]
    lines: list[Line]


def _glyph_unicode(font: PDFFont, cid: int) -> str:
    try:
        return font.to_unichr(cid)
    except PDFUnicodeNotDefined:
        return chr(cid) if 0 <= cid <= 0x10FFFF else "\ufffd"


class _Device(PDFTextDevice):
    def __init__(self, manager: PDFResourceManager) -> None:
        super().__init__(manager)
        self.builder = TextBuilder(0, 0)
        self.lines: list[Line] = []
        self.pages: list[DecodedPage] = []
        self.font_key: tuple[int, float] | None = None

    def begin_page(self, page: PDFPage, ctm: Matrix) -> None:
        x0, y0, x1, y1 = page.mediabox
        width, height = abs(x1 - x0), abs(y1 - y0)
        if page.rotate in (90, 270):
            width, height = height, width
        cx0, cy0, cx1, cy1 = page.cropbox
        first = apply_matrix_pt(ctm, (max(cx0, x0), max(cy0, y0)))
        last = apply_matrix_pt(ctm, (min(cx1, x1), min(cy1, y1)))
        clip = (
            min(first[0], last[0]),
            min(first[1], last[1]),
            max(first[0], last[0]),
            max(first[1], last[1]),
        )
        self.builder = TextBuilder(width, height, clip)
        self.lines = []
        self.font_key = None

    def end_page(self, page: PDFPage) -> None:
        self.builder.flush()
        self.pages.append(DecodedPage(self.builder.items, self.lines))

    def begin_figure(self, name: str, bbox: Rect, matrix: Matrix) -> None:
        self.builder.flush()

    def end_figure(self, name: str) -> None:
        self.builder.flush()

    def render_string(
        self,
        textstate: PDFTextState,
        seq: PDFTextSeq,
        ncs: PDFColorSpace,
        graphicstate: PDFGraphicState,
    ) -> None:
        key = id(textstate.font), textstate.fontsize
        if key != self.font_key:
            self.builder.flush()
            self.font_key = key
        assert textstate.font is not None
        if textstate.font.is_vertical():
            super().render_string(textstate, seq, ncs, graphicstate)
            return
        self._horizontal_string(textstate, seq, ncs, graphicstate)

    def _horizontal_string(
        self,
        state: PDFTextState,
        seq: PDFTextSeq,
        ncs: PDFColorSpace,
        graphicstate: PDFGraphicState,
    ) -> None:
        """Source buildTextContentItem/showSpacedText, retaining pdfminer glyph decoding."""
        assert self.ctm is not None and state.font is not None
        font = state.font
        matrix = mult_matrix(state.matrix, self.ctm)
        scaling = state.scaling * 0.01
        x, y = state.linematrix

        def show(data: bytes, extra: float) -> None:
            nonlocal x
            if not data:
                x += (state.charspace + extra) * scaling
                return
            codes = list(font.decode(data))
            for index, cid in enumerate(codes):
                text = _glyph_unicode(font, cid)
                # PDF.js skips format glyphs before both glyph width and Tc/TJ.
                if text and unicodedata.category(text[-1]) == "Cf":
                    continue
                x += self.render_char(
                    translate_matrix(matrix, (x, y)),
                    font,
                    state.fontsize,
                    scaling,
                    state.rise,
                    cid,
                    ncs,
                    graphicstate,
                )
                spacing = state.charspace + (extra if index == len(codes) - 1 else 0)
                if cid == 32 and not font.is_multibyte():
                    spacing += state.wordspace
                x += spacing * scaling

        strings: list[bytes] = []
        for item in seq:
            if isinstance(item, bytes):
                strings.append(item)
            elif item != 0:
                show(b"".join(strings), -item * state.fontsize / 1000)
                strings.clear()
        if strings:
            show(b"".join(strings), 0)
        state.linematrix = x, y

    def render_char(
        self,
        matrix: Matrix,
        font: PDFFont,
        fontsize: float,
        scaling: float,
        rise: float,
        cid: int,
        ncs: PDFColorSpace,
        graphicstate: PDFGraphicState,
    ) -> float:
        text = _glyph_unicode(font, cid)
        if text and unicodedata.category(text[-1]) == "Cf":
            return 0
        width = font.char_width(cid)
        if isinstance(font, PDFSimpleFont) and cid not in font.widths:
            # Standard-font metrics belong to the encoded glyph, not its ToUnicode text.
            width = font.widths.get(font.cid2unicode.get(cid, ""), font.default_width) * font.hscale
        advance = width * fontsize * scaling
        if any(unicodedata.category(char) == "Mn" for char in text):
            advance = 0
        a, b, c, d, x, y = matrix
        x, y = x + c * rise, y + d * rise
        transform = (
            a * fontsize * scaling,
            b * fontsize * scaling,
            c * fontsize,
            d * fontsize,
            x,
            y,
        )
        vertical = font.is_vertical()
        end = (x + c * advance, y + d * advance) if vertical else (x + a * advance, y + b * advance)
        self.builder.add(Glyph(text, transform, advance, fontsize, math.hypot(a, b), vertical, end))
        return advance

    def paint_path(
        self,
        graphicstate: PDFGraphicState,
        stroke: bool,
        fill: bool,
        evenodd: bool,
        path: Sequence[PathSegment],
    ) -> None:
        if not stroke or fill or self.ctm is None:
            return
        points: list[tuple[float, float]] = []
        for segment in path:
            values = segment[1:]
            points.extend((values[index], values[index + 1]) for index in range(0, len(values), 2))
        if not points:
            return
        xmin, xmax = min(p[0] for p in points), max(p[0] for p in points)
        ymin, ymax = min(p[1] for p in points), max(p[1] for p in points)
        width, height = xmax - xmin, ymax - ymin
        if width > 5 and height > 5:
            # Original Rectangle.transform maps only the opposite corners, then
            # constructs an axis-aligned rectangle. Preserve even skewed paths.
            x1, y1 = apply_matrix_pt(self.ctm, (xmin, ymin))
            x2, y2 = apply_matrix_pt(self.ctm, (xmax, ymax))
            left, right = min(x1, x2), max(x1, x2)
            top = self.builder.page_height - max(y1, y2)
            bottom = self.builder.page_height - min(y1, y2)
            self.lines.extend(
                [
                    Line(left, top, right, top),
                    Line(left, top, left, bottom),
                    Line(right, top, right, bottom),
                    Line(left, bottom, right, bottom),
                ]
            )
        elif (width > 5 and height == 0) or (height > 5 and width == 0):
            self._line((xmin, ymin), (xmax, ymax))

    def _line(self, first: tuple[float, float], second: tuple[float, float]) -> None:
        assert self.ctm is not None
        x1, y1 = apply_matrix_pt(self.ctm, first)
        x2, y2 = apply_matrix_pt(self.ctm, second)
        y1, y2 = self.builder.page_height - y1, self.builder.page_height - y2
        line = Line(min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if line.horizontal:
            line.y2 = line.y1
        elif abs(line.x1 - line.x2) < 2:
            line.x2 = line.x1
        self.lines.append(line)


def decode_pdf(data: bytes) -> list[DecodedPage]:
    with io.BytesIO(data) as stream:
        document = PDFDocument(PDFParser(stream))
        manager = PDFResourceManager()
        device = _Device(manager)
        interpreter = PDFPageInterpreter(manager, device)
        try:
            for page in PDFPage.create_pages(document):
                interpreter.process_page(page)
            return device.pages
        finally:
            device.close()
