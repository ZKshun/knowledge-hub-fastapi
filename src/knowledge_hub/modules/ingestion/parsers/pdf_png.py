"""Serialize Canvas PNGs with the original libpng/Chromium zlib wire rules.

Window/header/chunk rules are ported from libpng ed217e3e601d8e462f7fd1e04bed43ac42212429.
See docs/versions/v2/pdf-linux-ci.md and THIRD_PARTY_NOTICES.md.
"""

import struct
import sys
import zlib


def _chunks(encoded: bytes) -> list[tuple[bytes, bytes]]:
    chunks: list[tuple[bytes, bytes]] = []
    offset = 8
    while offset < len(encoded):
        length = int.from_bytes(encoded[offset : offset + 4], "big")
        chunks.append((encoded[offset + 4 : offset + 8], encoded[offset + 8 : offset + length + 8]))
        offset += length + 12
    return chunks


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _window_bits(size: int) -> int:
    # png_deflate_claim: deflate needs 262 extra window bytes; inflate does not.
    bits = 15
    if size <= 16384:
        while size + 262 <= 1 << (bits - 1):
            bits -= 1
    return bits


def _optimize_cmf(compressed: bytes, size: int) -> bytes:
    if size > 16384:
        return compressed
    info = compressed[0] >> 4
    half_window = 1 << (info + 7)
    if size > half_window:
        return compressed
    while True:
        half_window >>= 1
        info -= 1
        if info <= 0 or size > half_window:
            break
    cmf = (compressed[0] & 0x0F) | (info << 4)
    flags = compressed[1] & 0xE0
    flags += 31 - ((cmf << 8) + flags) % 31
    return bytes((cmf, flags)) + compressed[2:]


def _recompress(parts: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    from knowledge_hub.integrations.png_codec import compress_filtered

    compressed = b"".join(data for kind, data in parts if kind == b"IDAT")
    filtered = zlib.decompress(compressed)
    size = len(filtered)
    compressed = _optimize_cmf(compress_filtered(filtered, _window_bits(size)), size)
    return [(kind, data) for kind, data in parts if kind != b"IDAT"] + [
        (b"IDAT", compressed[offset : offset + 8192]) for offset in range(0, len(compressed), 8192)
    ]


def serialize_canvas_png(encoded: bytes) -> bytes:
    parts = _chunks(encoded)
    if sys.platform != "win32":
        parts = _recompress(parts)
    # Skia 144 writes sBIT before sRGB; the locked original Canvas writes sRGB first.
    order = (b"IHDR", b"sRGB", b"sBIT", b"IDAT", b"IEND")
    return encoded[:8] + b"".join(
        _chunk(kind, data) for kind in order for name, data in parts if name == kind
    )
