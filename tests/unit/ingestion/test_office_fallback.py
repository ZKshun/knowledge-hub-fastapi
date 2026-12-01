import hashlib
import json
from pathlib import Path
from typing import Literal, NotRequired, TypedDict, cast

import pytest

from knowledge_hub.modules.ingestion.parsers.office_fallback import (
    OfficeFallbackError,
    parse_office_fallback,
)
from knowledge_hub.modules.ingestion.parsers.pptx import parse_pptx

ROOT = Path(__file__).parents[2] / "fixtures/contracts/v2/office-fallback"


class _Outcome(TypedDict):
    ok: bool
    markdown: NotRequired[str]
    error: NotRequired[dict[str, str]]


class _Case(TypedDict):
    name: str
    fileType: Literal["xlsx", "pptx"]
    input: str
    inputSha256: str
    fallback: _Outcome
    public: _Outcome
    directory: str


CASES = cast(
    list[_Case],
    [
        dict(item, directory=directory)
        for directory in ("observations", "edges")
        for item in json.loads((ROOT / directory / "observations.json").read_bytes())["records"]
    ],
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_office_fallback_matches_original(case: _Case) -> None:
    data = (ROOT / case["directory"] / case["input"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == case["inputSha256"]
    expected = case["fallback"]
    if expected["ok"]:
        assert parse_office_fallback(data, case["fileType"]) == expected["markdown"]
    else:
        with pytest.raises(OfficeFallbackError) as captured:
            parse_office_fallback(data, case["fileType"])
        assert str(captured.value) == expected["error"]["message"]


@pytest.mark.parametrize(
    "case", [item for item in CASES if item["fileType"] == "pptx"], ids=lambda case: case["name"]
)
def test_public_pptx_primary_or_fallback_matches_original(case: _Case) -> None:
    data = (ROOT / case["directory"] / case["input"]).read_bytes()
    expected = case["public"]
    if expected["ok"]:
        assert parse_pptx(data) == expected["markdown"]
    else:
        with pytest.raises(OfficeFallbackError) as captured:
            parse_pptx(data)
        assert str(captured.value) == expected["error"]["message"]


@pytest.mark.parametrize("directory", ["observations", "edges", "review-duplicates"])
def test_office_fallback_evidence_integrity(directory: str) -> None:
    root = ROOT / directory
    manifest = json.loads((root / "manifest.json").read_bytes())
    for item in manifest["files"]:
        assert hashlib.sha256((root / item["file"]).read_bytes()).hexdigest() == item["sha256"]


@pytest.mark.parametrize(
    "case",
    json.loads((ROOT / "review-duplicates/node.json").read_bytes()),
    ids=lambda case: case["name"],
)
def test_duplicate_excel_auxiliary_entries_use_first(case: dict[str, str]) -> None:
    data = (ROOT / "review-duplicates" / (case["name"] + ".xlsx")).read_bytes()
    assert hashlib.sha256(data).hexdigest() == case["sha256"]
    assert parse_office_fallback(data, "xlsx") == case["node"]
