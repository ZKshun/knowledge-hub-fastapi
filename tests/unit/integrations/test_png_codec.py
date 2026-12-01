"""Exercise the private source-compatible compressor, including concurrent calls."""

import sys
import zlib
from concurrent.futures import ThreadPoolExecutor

import pytest

from knowledge_hub.integrations.png_codec import compress_filtered


def test_private_compressor_roundtrip_and_concurrent_streams() -> None:
    if sys.platform == "win32":
        with pytest.raises(RuntimeError, match="Windows uses the bundled Skia encoder"):
            compress_filtered(b"scanline", 15)
        return
    inputs = [bytes(range(256)) * count for count in (0, 1, 32, 256, 1025)]
    with ThreadPoolExecutor(max_workers=5) as executor:
        outputs = list(executor.map(lambda data: compress_filtered(data, 15), inputs))
    assert [zlib.decompress(output) for output in outputs] == inputs
    assert outputs == [compress_filtered(data, 15) for data in inputs]


@pytest.mark.parametrize("window_bits", [7, 16])
def test_private_compressor_rejects_invalid_window(window_bits: int) -> None:
    with pytest.raises(ValueError, match="window_bits"):
        compress_filtered(b"scanline", window_bits)
