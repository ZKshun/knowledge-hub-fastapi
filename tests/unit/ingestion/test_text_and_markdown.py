import json
from pathlib import Path

import pytest

from knowledge_hub.core.text import javascript_trim, utf16_prefix
from knowledge_hub.modules.ingestion.markdown import (
    clean_markdown,
    decode_upload_filename,
    get_extension,
    title_from_filename,
    to_markdown_table,
)
from knowledge_hub.modules.ingestion.parsers.text import parse_plain_text

BASELINE = Path(__file__).resolve().parents[2] / "fixtures/contracts/v2/parser"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("\ufeff \tHello\u3000", "Hello"),
        ("\x85hello\x85", "\x85hello\x85"),
        ("\x1chello\x1f", "\x1chello\x1f"),
        (" \n\u2028\u2029\u200a", ""),
    ],
)
def test_trim_uses_javascript_whitespace(value: str, expected: str) -> None:
    assert javascript_trim(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("\ufeff\r\n A\r\n\r\n\r\n\r\nB \r\n", "A\n\n\nB"),
        ("A\n\n\nB", "A\n\n\nB"),
        ("A\rB", "A\rB"),
        ("\x85 A \x85", "\x85 A \x85"),
        ("", ""),
    ],
)
def test_markdown_cleans_only_source_whitespace(value: str, expected: str) -> None:
    assert clean_markdown(value) == expected


def test_table_uses_first_row_as_header_and_pads_all_rows() -> None:
    assert to_markdown_table([[" A|B\n C ", "x\ry"], ["z"], ["1", "2", "3"]]) == (
        "| A\\|B  C | x\ry |  |\n| --- | --- | --- |\n| z |  |  |\n| 1 | 2 | 3 |\n\n"
    )
    assert to_markdown_table([]) == ""
    assert to_markdown_table([[], []]) == ""


@pytest.mark.parametrize(
    ("name", "extension", "title"),
    [
        ("合成.report.TXT", "txt", "合成.report"),
        (".txt", "txt", ".txt"),
        ("report.", "", "report"),
        ("no-extension", "", "no-extension"),
        ("", "", "未命名文档"),
    ],
)
def test_filename_rules_are_not_pathlib_rules(name: str, extension: str, title: str) -> None:
    assert get_extension(name) == extension
    assert title_from_filename(name) == title


def test_filename_recovers_utf8_multipart_and_keeps_invalid_latin1() -> None:
    assert decode_upload_filename("合成😀.txt".encode().decode("latin1")) == "合成😀.txt"
    assert decode_upload_filename("caf\xe9.txt") == "caf\xe9.txt"
    assert decode_upload_filename("\xef\xbf\xbd.txt") == "\xef\xbf\xbd.txt"
    assert decode_upload_filename("") == ""


def test_filename_uses_node_latin1_utf16_truncation() -> None:
    # Node Buffer.from(string, 'latin1') keeps each UTF-16 code unit's low byte.
    assert decode_upload_filename("\u0141.txt") == "A.txt"


def test_preview_cuts_utf16_units_without_ellipsis_or_whitespace_cleanup() -> None:
    assert utf16_prefix("x" * 199 + "😀后", 200) == "x" * 199 + "\ud83d"
    assert utf16_prefix(" \r\n😀后 ", 6) == " \r\n😀后"
    assert utf16_prefix("abc", 0) == ""
    assert utf16_prefix("abc", 20) == "abc"
    with pytest.raises(ValueError):
        utf16_prefix("abc", -1)


@pytest.mark.parametrize(
    ("fixture_id", "extension"),
    [
        ("text-basic", "txt"),
        ("text-format", "md"),
        ("text-invalid-utf8", "txt"),
        ("text-utf16", "txt"),
        ("text-whitespace", "txt"),
        ("text-empty", "txt"),
    ],
)
def test_text_matches_original_parser_bytes(fixture_id: str, extension: str) -> None:
    observed = json.loads((BASELINE / f"observations/{fixture_id}-parser.json").read_bytes())
    assert observed["ok"] is True
    data = (BASELINE / f"fixtures/{fixture_id}.{extension}").read_bytes()
    assert parse_plain_text(data) == observed["content"]
