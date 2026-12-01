# Portions adapted to Python on 2026-12-01 from:
# pdf-parse 2.4.5 (Apache-2.0)
# Upstream copyrights and full terms: THIRD_PARTY_NOTICES.md / licenses/third-party.

"""Port of the original PDF application algorithm; D039 is the sole repair."""

import asyncio
import logging

from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfexceptions import PDFException
from pdfminer.psparser import PSException

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.markdown import clean_markdown, to_markdown_table
from knowledge_hub.modules.ingestion.models import ObjectStorage
from knowledge_hub.modules.ingestion.parsers.pdf_decode import DecodedPage, decode_pdf
from knowledge_hub.modules.ingestion.parsers.pdf_images import extract_images
from knowledge_hub.modules.ingestion.parsers.pdf_tables import extract_tables
from knowledge_hub.modules.ingestion.parsers.pdf_text import page_text

logger = logging.getLogger(__name__)


class ParsePdfError(ValueError):
    pass


def _decode(data: bytes) -> list[DecodedPage]:
    if not data:
        raise ParsePdfError("The PDF file is empty, i.e. its size is zero bytes.")
    try:
        pages = decode_pdf(data)
    except PDFPasswordIncorrect as error:
        raise ParsePdfError("No password given") from error
    except (PDFException, PSException, ValueError, TypeError, KeyError) as error:
        raise ParsePdfError("Invalid PDF structure.") from error
    if not pages:
        raise ParsePdfError("Invalid page count")
    return pages


async def _upload_images(data: bytes, storage: ObjectStorage) -> dict[int, list[str]]:
    result: dict[int, list[str]] = {}
    try:
        pages = await asyncio.to_thread(extract_images, data)
    except Exception as error:
        # Original getImage batch failures preserve text, with no uploads from the batch.
        logger.warning("PDF image extraction failed; preserving text: %s", type(error).__name__)
        return result
    for page_number, images in enumerate(pages, 1):
        urls = []
        for index, image in enumerate(images):
            try:
                url = await storage.upload_bytes(
                    image,
                    file_name=f"pdf_img_p{page_number}_{index}.png",
                    content_type="image/png",
                    prefix="pdf-images",
                )
                urls.append(url)
            except Exception as error:
                logger.warning("PDF image upload failed; skipping image: %s", type(error).__name__)
        if urls:
            result[page_number] = urls
    return result


def _append_tables(markdown: str, pages: list[DecodedPage]) -> str:
    try:
        tables = [table for page in pages for table in extract_tables(page.lines, page.items)]
        if "| ---" not in markdown:
            parts = [
                f"### 表格 {index}\n\n{to_markdown_table(table)}"
                for index, table in enumerate(tables, 1)
                if table
            ]
            if parts:
                return clean_markdown(f"{markdown}\n\n## 检测到的表格\n\n" + "\n".join(parts))
    except Exception as error:
        logger.warning("PDF table extraction failed; preserving content: %s", type(error).__name__)
    return markdown


async def parse_pdf(data: bytes, storage: ObjectStorage) -> str:
    pages = await asyncio.to_thread(_decode, data)
    images = await _upload_images(data, storage) if storage.is_enabled() else {}
    parts: list[str] = []
    for number, page in enumerate(pages, 1):
        text = javascript_trim(page_text(page.items))
        if text:
            parts.append(text)
        urls = images.get(number, [])
        parts.extend(f"![]({url})" for url in urls)
        if text or urls:
            parts.append("")
    markdown = clean_markdown("\n\n".join(parts))
    return await asyncio.to_thread(_append_tables, markdown, pages)
