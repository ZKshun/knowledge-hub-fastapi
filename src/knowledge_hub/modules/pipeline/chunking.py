"""Port of fixed v3 chunking; see docs/versions/v3/pipeline-mapping.md.

Splitter algorithms derive from @langchain/textsplitters 1.0.1,
dist/text_splitter.js (MIT, Copyright (c) LangChain, Inc.).
See licenses/third-party/langchain-textsplitters-MIT.txt.
"""

import hashlib
import math
import re
from dataclasses import replace

from knowledge_hub.core.text import JS_WHITESPACE, javascript_trim
from knowledge_hub.modules.pipeline.models import ChunkInput, DocumentChunk

_SEPARATORS = (
    "\n# ",
    "\n## ",
    "\n### ",
    "\n#### ",
    "\n##### ",
    "\n###### ",
    "```\n\n",
    "\n\n***\n\n",
    "\n\n---\n\n",
    "\n\n___\n\n",
    "\n\n",
    "\n",
    " ",
    "",
)
# JS /m anchors recognize CR, LF, LS and PS; its dot excludes all four.
# Python's default \s and multiline anchors have different character sets.
_HEADING = re.compile(
    r"(?:\A|(?<=[\r\n\u2028\u2029]))(#{1,6})"
    f"[{re.escape(JS_WHITESPACE)}]+"
    r"([^\r\n\u2028\u2029]+)(?=\Z|[\r\n\u2028\u2029])"
)


def _utf16_units(value: str) -> str:
    encoded = value.encode("utf-16-le", errors="surrogatepass")
    return "".join(chr(encoded[i] | encoded[i + 1] << 8) for i in range(0, len(encoded), 2))


def _from_utf16_units(value: str) -> str:
    return value.encode("utf-16-le", errors="surrogatepass").decode(
        "utf-16-le", errors="surrogatepass"
    )


def _scaled_size(value: float) -> float:
    scaled = value * 2.0
    # Math.floor preserves NaN and infinities, unlike Python math.floor.
    return math.floor(scaled) if math.isfinite(scaled) else scaled


def _chunk_id(document_id: str, index: int) -> str:
    # Node crypto replaces unpaired UTF-16 surrogates with U+FFFD before UTF-8.
    text = f"{document_id}:{index}"
    node_text = text.encode("utf-16-le", errors="surrogatepass").decode(
        "utf-16-le", errors="replace"
    )
    return hashlib.sha256(node_text.encode("utf-8")).hexdigest()


class _RecursiveSplitter:
    """The original keepSeparator=true algorithm over explicit UTF-16 units."""

    def __init__(self, size: float, overlap: float) -> None:
        if overlap >= size:
            raise ValueError("Cannot have chunkOverlap >= chunkSize")
        self.size = size
        self.overlap = overlap

    def split(self, text: str, separators: tuple[str, ...] = _SEPARATORS) -> list[str]:
        separator, remaining = self._separator(text, separators)
        parts = re.split(f"(?={re.escape(separator)})", text) if separator else list(text)
        final: list[str] = []
        good: list[str] = []
        for part in filter(None, parts):
            if len(part) < self.size:
                good.append(part)
                continue
            if good:
                final.extend(self._merge(good))
                good = []
            if remaining is None:
                final.append(part)
            else:
                final.extend(self.split(part, remaining))
        if good:
            final.extend(self._merge(good))
        return final

    @staticmethod
    def _separator(text: str, separators: tuple[str, ...]) -> tuple[str, tuple[str, ...] | None]:
        for index, separator in enumerate(separators):
            if separator == "":
                return separator, None
            if separator in text:
                return separator, separators[index + 1 :]
        return separators[-1], None

    def _merge(self, splits: list[str]) -> list[str]:
        docs: list[str] = []
        current: list[str] = []
        total = 0
        for part in splits:
            length = len(part)
            if total + length > self.size and current:
                joined = javascript_trim("".join(current))
                if joined:
                    docs.append(joined)
                total = self._discard_overlap(current, total, length)
            current.append(part)
            total += length
        joined = javascript_trim("".join(current))
        if joined:
            docs.append(joined)
        return docs

    def _discard_overlap(self, current: list[str], total: int, next_length: int) -> int:
        while total > self.overlap or (total + next_length > self.size and total > 0):
            if not current:
                # Negative overlap can exhaust the JS array then read undefined.length.
                # Preserve that failure instead of silently clamping invalid configuration.
                raise TypeError("Cannot read properties of undefined (reading 'length')")
            total -= len(current.pop(0))
        return total


class ChunkingService:
    def __init__(self, *, chunk_size_tokens: float = 512, chunk_overlap_tokens: float = 64) -> None:
        self._splitter = _RecursiveSplitter(
            _scaled_size(chunk_size_tokens), _scaled_size(chunk_overlap_tokens)
        )

    async def chunk(self, params: ChunkInput) -> list[DocumentChunk]:
        if not javascript_trim(params.content):
            return []
        chunks: list[DocumentChunk] = []
        heading: str | None = None
        for text in self._splitter.split(_utf16_units(params.content)):
            trimmed = javascript_trim(text)
            if not trimmed:
                continue
            match = _HEADING.search(trimmed)
            extracted = javascript_trim(match[2]) if match else ""
            if extracted:
                heading = extracted
            content = f"{heading}\n\n{trimmed}" if heading and match is None else trimmed
            chunks.append(
                DocumentChunk(
                    chunk_id=_chunk_id(params.document_id, len(chunks)),
                    document_id=params.document_id,
                    document_title=params.document_title,
                    content=_from_utf16_units(content),
                    heading=_from_utf16_units(heading) if heading is not None else None,
                    chunk_index=len(chunks),
                    total_chunks=0,
                    category_id=params.category_id,
                    author_id=params.author_id,
                    team_id=params.team_id,
                    doc_status=params.doc_status,
                    publish_time=params.publish_time,
                )
            )
        return [replace(chunk, total_chunks=len(chunks)) for chunk in chunks]
