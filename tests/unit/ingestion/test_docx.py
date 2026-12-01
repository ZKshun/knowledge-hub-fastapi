import hashlib
import json
import struct
from pathlib import Path
from typing import NotRequired, TypedDict, cast

import pytest

from knowledge_hub.modules.ingestion.parsers.docx import DocxParseError, parse_docx
from knowledge_hub.modules.ingestion.parsers.html_markdown import html_to_markdown

ROOT = Path(__file__).parents[2] / "fixtures/contracts/v2/docx-supplement"


class _Case(TypedDict):
    name: str
    kind: str
    directory: str
    ok: bool
    input: NotRequired[str]
    inputSha256: NotRequired[str]
    markdown: NotRequired[str]
    html: NotRequired[str]
    error: NotRequired[dict[str, str]]


OBSERVATIONS = cast(
    list[_Case],
    [
        dict(item, directory=directory)
        for directory in ("observations", "edges3")
        for item in json.loads((ROOT / directory / "observations.json").read_bytes())[
            "observations"
        ]
    ],
)


@pytest.mark.parametrize(
    "case", [item for item in OBSERVATIONS if item["kind"] == "docx"], ids=lambda case: case["name"]
)
def test_docx_matches_original(case: _Case) -> None:
    data = (ROOT / str(case["directory"]) / str(case["input"])).read_bytes()
    assert hashlib.sha256(data).hexdigest() == case["inputSha256"]
    if case["ok"]:
        assert parse_docx(data) == case["markdown"]
    else:
        with pytest.raises(DocxParseError) as captured:
            parse_docx(data)
        assert str(captured.value) == case["error"]["message"]


@pytest.mark.parametrize(
    "case", [item for item in OBSERVATIONS if item["kind"] == "html"], ids=lambda case: case["name"]
)
def test_turndown_gfm_matches_original(case: _Case) -> None:
    if case["ok"]:
        assert html_to_markdown(str(case["html"])) == case["markdown"]
    else:
        with pytest.raises(ValueError) as captured:
            html_to_markdown(str(case["html"]))
        assert str(captured.value) == case["error"]["message"]


@pytest.mark.parametrize("directory", ["observations", "edges", "edges2", "edges3", "zip-errors"])
def test_docx_supplement_hash_integrity(directory: str) -> None:
    root = ROOT / directory
    manifest = json.loads((root / "manifest.json").read_bytes())
    for item in manifest["files"]:
        assert hashlib.sha256((root / item["file"]).read_bytes()).hexdigest() == item["sha256"]


@pytest.mark.parametrize(
    "field,value", [(8, 1), (10, 12)], ids=["encrypted", "unknown-compression"]
)
def test_docx_zip_validation_preserves_original_message(field: int, value: int) -> None:
    records = json.loads((ROOT / "zip-errors/observations.json").read_bytes())
    data = bytearray((ROOT.parent / "parser/fixtures/docx-basic.docx").read_bytes())
    central = data.index(b"PK\x01\x02")
    previous = struct.unpack_from("<H", data, central + field)[0]
    struct.pack_into("<H", data, central + field, previous | value if field == 8 else value)
    observed = records["cases"][0 if field == 8 else 1]
    assert hashlib.sha256(data).hexdigest() == observed["sha256"]
    with pytest.raises(ValueError) as captured:
        parse_docx(bytes(data))
    assert str(captured.value) == observed["original"]["error"]
