# Portions adapted to Python on 2026-12-01 from:
# officeparser 7.3.0 (MIT)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""The fixed original OfficeParser fallback; no optional OCR or external runtime."""

from typing import Literal

from knowledge_hub.modules.ingestion.parsers.office_excel import parse_excel
from knowledge_hub.modules.ingestion.parsers.office_markdown import render_markdown
from knowledge_hub.modules.ingestion.parsers.office_metadata import read_metadata
from knowledge_hub.modules.ingestion.parsers.office_nodes import (
    OfficeFallbackError as OfficeFallbackError,
)
from knowledge_hub.modules.ingestion.parsers.office_powerpoint import parse_powerpoint
from knowledge_hub.modules.ingestion.parsers.office_zip import extract_files


def parse_office_fallback(data: bytes, file_type: Literal["xlsx", "pptx"]) -> str:
    """Return uncleaned OfficeParser Markdown; each original caller owns its cleanup."""
    files = extract_files(data, file_type)
    # Excel parses shared strings/styles before metadata; PowerPoint does metadata first.
    if file_type == "xlsx":
        content = parse_excel(files)
        metadata = read_metadata(files)
    else:
        metadata = read_metadata(files)
        content = parse_powerpoint(files)
    return render_markdown(content, metadata)
