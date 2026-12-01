import hashlib
import json
import struct
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from typing import NotRequired, TypedDict, cast
from zipfile import ZipFile

import pytest

from knowledge_hub.modules.ingestion.parsers.xlsx import parse_xlsx

BASELINE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v2/parser"
SUPPLEMENT = BASELINE.parent / "xlsx-supplement"


class _OriginalCase(TypedDict):
    name: str
    input: str
    inputSha256: str
    ok: bool
    content: NotRequired[str]
    error: NotRequired[dict[str, str]]


EDGE_CASES = cast(
    list[_OriginalCase],
    [
        case
        for case in json.loads((SUPPLEMENT / "observations.json").read_bytes())["observations"]
        if case["name"] != "values"
    ],
)


@pytest.mark.parametrize(
    "fixture_id",
    ["xlsx-basic", "xlsx-format", "xlsx-explicit-cache", "xlsx-empty-sheet", "xlsx-no-sheets"],
)
def test_xlsx_matches_original_markdown(fixture_id: str) -> None:
    observed = json.loads((BASELINE / f"observations/{fixture_id}-parser.json").read_bytes())
    assert observed["ok"] is True
    assert (
        parse_xlsx((BASELINE / f"fixtures/{fixture_id}.xlsx").read_bytes()) == observed["content"]
    )


def test_corrupt_xlsx_primary_signals_fallback() -> None:
    from zipfile import BadZipFile

    with pytest.raises(BadZipFile):
        parse_xlsx((BASELINE / "fixtures/xlsx-corrupt.xlsx").read_bytes())


def test_excel_serial_60_and_js_numbers_match_original_supplement() -> None:
    supplement = BASELINE.parent / "xlsx-supplement"
    observed = json.loads((supplement / "original.json").read_bytes())
    assert parse_xlsx((supplement / "values.xlsx").read_bytes()) == observed["content"]


@pytest.mark.parametrize("case", EDGE_CASES, ids=lambda case: case["name"])
def test_xlsx_primary_review_cases_match_fixed_original(case: _OriginalCase) -> None:
    data = (SUPPLEMENT / case["input"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == case["inputSha256"]
    if case["ok"]:
        assert parse_xlsx(data) == case["content"]
    else:
        with pytest.raises(ValueError) as captured:
            parse_xlsx(data)
        assert str(captured.value) == case["error"]["message"]


def test_xlsx_supplement_hash_integrity() -> None:
    manifest = json.loads((SUPPLEMENT / "manifest.json").read_bytes())
    assert manifest["sourceSha"] == "4e4610079bf9fe43d7ee3bf9e2765996556a91e1"
    for item in manifest["files"]:
        assert (
            hashlib.sha256((SUPPLEMENT / item["file"]).read_bytes()).hexdigest() == item["sha256"]
        )


def test_xlsx_recipe_rebuilds_recorded_input_bytes(tmp_path: Path) -> None:
    subprocess.run(
        [sys.executable, str(SUPPLEMENT / "generate.py"), str(tmp_path)],
        check=True,
        capture_output=True,
        timeout=30,
    )
    observations = json.loads((SUPPLEMENT / "observations.json").read_bytes())
    for case in observations["observations"]:
        assert (
            hashlib.sha256((tmp_path / case["input"]).read_bytes()).hexdigest()
            == case["inputSha256"]
        )


def test_xlsx_ignores_entry_crc_like_original_exceljs() -> None:
    data = bytearray((BASELINE / "fixtures/xlsx-format.xlsx").read_bytes())
    with ZipFile(BytesIO(data)) as archive:
        for entry in archive.infolist():
            data[entry.header_offset + 14 : entry.header_offset + 18] = b"\x00" * 4
    central = struct.unpack_from("<I", data, data.rfind(b"PK\x05\x06") + 16)[0]
    while data[central : central + 4] == b"PK\x01\x02":
        data[central + 16 : central + 20] = b"\x00" * 4
        lengths = struct.unpack_from("<HHH", data, central + 28)
        central += 46 + sum(lengths)
    expected = json.loads((BASELINE / "observations/xlsx-format-parser.json").read_bytes())
    assert parse_xlsx(bytes(data)) == expected["content"]
