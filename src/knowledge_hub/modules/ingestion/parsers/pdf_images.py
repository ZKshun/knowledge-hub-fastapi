# Portions adapted to Python on 2026-12-01 from:
# pdf-parse 2.4.5 (Apache-2.0)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""PDF image pixels and the original canvas PNG wire representation."""

import struct
import threading
from typing import cast

import pypdfium2
import skia

# PDFium is not thread-safe even when concurrent callers use different documents.
_PDFIUM_LOCK = threading.Lock()


def encode_canvas_png(width: int, height: int, rgba: bytes) -> bytes:
    """Encode with Skia's Deflate backend and the source canvas's PNG order."""
    image = skia.Image.frombytes(
        rgba,
        (width, height),
        skia.kRGBA_8888_ColorType,
        skia.kUnpremul_AlphaType,
        skia.ColorSpace.MakeSRGB(),
    )
    if image is None:
        raise ValueError("Image allocation failed")
    encoded = image.encodeToData(skia.kPNG, 100)
    if encoded is None:
        raise ValueError("PNG encoding failed")
    return _source_chunk_order(bytes(encoded))


def _source_chunk_order(encoded: bytes) -> bytes:
    # Skia 144/libpng writes sBIT before sRGB; the locked canvas writes sRGB first.
    # Serialization is explicit in production; tests compare complete bytes unchanged.
    chunks: list[tuple[bytes, bytes]] = []
    offset = 8
    while offset < len(encoded):
        length = int.from_bytes(encoded[offset : offset + 4], "big")
        chunks.append((encoded[offset + 4 : offset + 8], encoded[offset : offset + length + 12]))
        offset += length + 12
    order = (b"IHDR", b"sRGB", b"sBIT", b"IDAT", b"IEND")
    return encoded[:8] + b"".join(raw for kind in order for name, raw in chunks if name == kind)


def _float32(value: float) -> float:
    return cast(float, struct.unpack("<f", struct.pack("<f", value))[0])


def _unpremultiply(color: int, alpha: int) -> int:
    if alpha == 0:
        return 0
    premultiplied = (color * alpha + 127) // 255
    # Skia's load/unpremul/store stages operate in float32, with round-to-even.
    # Dividing the integer color by alpha directly changes half-way results.
    unit = _float32(1 / 255)
    channel = _float32(premultiplied * unit)
    scale = _float32(1 / _float32(alpha * unit))
    return min(255, round(_float32(_float32(channel * scale) * 255)))


def _canvas_pixels(pixels: bytes) -> bytes:
    # Canvas stores premultiplied 8-bit colors; PNG export unpremultiplies them.
    output = bytearray(pixels)
    for offset in range(0, len(output), 4):
        alpha = output[offset + 3]
        if alpha == 255:
            continue
        for channel in range(3):
            color = output[offset + channel]
            output[offset + channel] = _unpremultiply(color, alpha)
    return bytes(output)


def _image_pixels(image: pypdfium2.PdfImage, width: int, height: int) -> bytes:
    # Decode at native resolution without page rotation/stretch, but include masks.
    matrix = image.get_matrix()
    try:
        image.set_matrix(pypdfium2.PdfMatrix(width, 0, 0, height, 0, 0))
        bitmap = image.get_bitmap(render=True, scale_to_original=False)
        try:
            return _canvas_pixels(bitmap.to_pil().convert("RGBA").tobytes())
        finally:
            # Rendered bitmaps are newly allocated; unlike GetBitmap they are owned here.
            # No Pillow/buffer view escapes: tobytes above has already copied the data.
            bitmap.warn_on_close = False
            bitmap.close()
    finally:
        image.set_matrix(matrix)


def extract_images(data: bytes) -> list[list[bytes]]:
    """Copy image bytes while native handles are alive; keep draw occurrences."""
    with _PDFIUM_LOCK:
        document = pypdfium2.PdfDocument(data)
        result = []
        try:
            for page_number in range(len(document)):
                page = document[page_number]
                try:
                    images = []
                    for image in page.get_objects(filter=[3]):
                        if not isinstance(image, pypdfium2.PdfImage):
                            continue
                        width, height = image.get_px_size()
                        if width <= 50 or height <= 50:
                            continue
                        pixels = _image_pixels(image, width, height)
                        images.append(encode_canvas_png(width, height, pixels))
                    result.append(images)
                finally:
                    page.close()
        finally:
            document.close()
    return result
