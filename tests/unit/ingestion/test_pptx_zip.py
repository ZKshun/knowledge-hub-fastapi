import json
import struct
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_BZIP2, BadZipFile, ZipFile

import pytest

from knowledge_hub.modules.ingestion.parsers.pptx import parse_pptx_zip

BASELINE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v2/parser"


@pytest.mark.parametrize("fixture_id", ["pptx-basic", "pptx-format", "pptx-empty-slide"])
def test_pptx_primary_path_matches_original(fixture_id: str) -> None:
    observed = json.loads((BASELINE / f"observations/{fixture_id}-parser.json").read_bytes())
    assert observed["ok"] is True
    assert (
        parse_pptx_zip((BASELINE / f"fixtures/{fixture_id}.pptx").read_bytes())
        == observed["content"]
    )


def test_pptx_zip_failures_remain_available_to_fallback_dispatcher() -> None:
    with pytest.raises(BadZipFile):
        parse_pptx_zip(b"not a zip")
    with pytest.raises(ValueError, match="未找到 PPTX slide"):
        parse_pptx_zip((BASELINE / "fixtures/pptx-no-slides.pptx").read_bytes())


def test_zip_paths_match_jszip_normalization_and_last_entry() -> None:
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", "<a:p><a:t>first</a:t></a:p>")
        archive.writestr("ppt/./slides/slide1.xml", "<a:p><a:t>last</a:t></a:p>")
        archive.writestr("ppt/x/../slides/slide2.xml", "<a:p><a:t>two</a:t></a:p>")
    assert parse_pptx_zip(stream.getvalue()) == "## 幻灯片 1\n\nlast\n\n\n## 幻灯片 2\n\ntwo"


def test_zip_crc_is_not_checked_by_original_jszip() -> None:
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", "<a:p><a:t>checksum probe</a:t></a:p>")
    data = bytearray(stream.getvalue())
    central = data.index(b"PK\x01\x02")
    data[central + 16 : central + 20] = b"\x00" * 4
    data[14:18] = b"\x00" * 4
    assert parse_pptx_zip(bytes(data)) == "## 幻灯片 1\n\nchecksum probe"


def _single_slide_zip() -> bytearray:
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", "<a:p><a:t>probe</a:t></a:p>")
    return bytearray(stream.getvalue())


def test_slide_paths_use_local_names_when_central_names_differ() -> None:
    data = _single_slide_zip()
    central = data.index(b"PK\x01\x02")
    data[central + 46 : central + 49] = b"foo"
    assert parse_pptx_zip(bytes(data)) == "## 幻灯片 1\n\nprobe"


def test_uncompressed_size_mismatch_reaches_fallback() -> None:
    data = _single_slide_zip()
    central = data.index(b"PK\x01\x02")
    struct.pack_into("<I", data, central + 24, 1)
    with pytest.raises(ValueError, match="uncompressed data size mismatch"):
        parse_pptx_zip(bytes(data))


def test_loading_checks_non_slide_compression_before_parsing_slides() -> None:
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", "<a:p><a:t>probe</a:t></a:p>")
        archive.writestr("docProps/core.xml", "other", compress_type=ZIP_BZIP2)
    with pytest.raises(ValueError) as captured:
        parse_pptx_zip(stream.getvalue())
    assert str(captured.value) == (
        "Corrupted zip : compression \\x0C\\x00 unknown (inner file : docProps/core.xml)"
    )


def test_loading_rejects_empty_unused_entry_whose_local_header_overruns_zip() -> None:
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", "<a:p><a:t>probe</a:t></a:p>")
        archive.writestr("docProps/core.xml", b"")
    data = bytearray(stream.getvalue())
    second_local = data.index(b"PK\x03\x04", 4)
    struct.pack_into("<H", data, second_local + 28, 65535)
    with pytest.raises(ValueError, match="Truncated ZIP entry"):
        parse_pptx_zip(bytes(data))
