"""Private Chromium-zlib codec matching the original Canvas PNG compression.

Only the PNG adapter uses this library; Python's process-wide zlib is untouched.
See vendor/chromium-zlib/README.md for the pinned source and build provenance.
"""

import ctypes
import sys
from functools import lru_cache
from pathlib import Path

_VERSION = b"1.3.0.1-motley"
_UINT_MAX = (1 << 32) - 1


@lru_cache(maxsize=1)
def _library() -> ctypes.CDLL:
    if sys.platform == "win32":
        raise RuntimeError("Windows uses the bundled Skia encoder; no private codec is built")
    suffix = ".dylib" if sys.platform == "darwin" else ".so"
    path = Path(__file__).with_name(f"_chromium_zlib{suffix}")
    try:
        library = ctypes.CDLL(str(path))
    except OSError as error:
        raise RuntimeError(
            "Private PNG codec is unavailable; install the package with a C compiler "
            "(uv sync --reinstall-package knowledge-hub-fastapi) or a matching platform wheel"
        ) from error
    library.kh_png_deflate_bound.argtypes = [ctypes.c_size_t, ctypes.c_int]
    library.kh_png_deflate_bound.restype = ctypes.c_size_t
    library.kh_png_deflate.argtypes = [
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    library.kh_png_deflate.restype = ctypes.c_int
    library.kh_zlib_version.argtypes = []
    library.kh_zlib_version.restype = ctypes.c_char_p
    if library.kh_zlib_version() != _VERSION:
        raise RuntimeError("Private PNG codec has an unexpected Chromium-zlib version")
    return library


def compress_filtered(data: bytes, window_bits: int) -> bytes:
    """Compress real PNG filtered scanlines using the original fixed parameters."""
    if not 8 <= window_bits <= 15:
        raise ValueError("window_bits must be between 8 and 15")
    if len(data) > _UINT_MAX:
        raise OverflowError("PNG scanlines exceed the native codec's input limit")
    library = _library()
    capacity = library.kh_png_deflate_bound(len(data), window_bits)
    if not capacity or capacity > _UINT_MAX:
        raise OverflowError("PNG compressed stream exceeds the native codec's output limit")
    output = ctypes.create_string_buffer(capacity)
    output_size = ctypes.c_size_t()
    status = library.kh_png_deflate(
        data, len(data), output, capacity, window_bits, ctypes.byref(output_size)
    )
    if status != 0:
        raise RuntimeError(f"Private PNG compression failed with zlib status {status}")
    return output.raw[: output_size.value]
