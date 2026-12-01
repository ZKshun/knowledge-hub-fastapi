import asyncio

from knowledge_hub.core.text import javascript_trim
from knowledge_hub.modules.ingestion.errors import UploadError
from knowledge_hub.modules.ingestion.markdown import get_extension
from knowledge_hub.modules.ingestion.models import ObjectStorage, UploadedDocument
from knowledge_hub.modules.ingestion.parsers import pptx
from knowledge_hub.modules.ingestion.parsers.docx import parse_docx
from knowledge_hub.modules.ingestion.parsers.pdf import parse_pdf
from knowledge_hub.modules.ingestion.parsers.text import parse_plain_text
from knowledge_hub.modules.ingestion.parsers.xlsx import parse_xlsx

SUPPORTED_EXTENSIONS = ("pdf", "docx", "xlsx", "pptx", "txt", "md")
SUPPORTED_LIST = ", ".join(SUPPORTED_EXTENSIONS)


def _xlsx_with_fallback(data: bytes) -> str:
    try:
        return parse_xlsx(data)
    except Exception:
        from knowledge_hub.modules.ingestion.parsers.office_fallback import parse_office_fallback

        return parse_office_fallback(data, "xlsx")


class FileParser:
    def __init__(self, storage: ObjectStorage) -> None:
        self.storage = storage

    async def parse(self, file: UploadedDocument) -> str:
        extension = get_extension(file.file_name)
        if extension not in SUPPORTED_EXTENSIONS:
            raise UploadError(
                f"不支持的文件格式: {extension or '(无扩展名)'}，支持的格式: {SUPPORTED_LIST}"
            )
        if not file.data:
            raise UploadError("文件内容为空，无法解析")
        if extension == "pdf":
            result = await parse_pdf(file.data, self.storage)
        elif extension == "docx":
            result = await asyncio.to_thread(parse_docx, file.data)
        elif extension == "xlsx":
            result = await asyncio.to_thread(_xlsx_with_fallback, file.data)
        elif extension == "pptx":
            result = await asyncio.to_thread(pptx.parse_pptx, file.data)
        else:
            result = await asyncio.to_thread(parse_plain_text, file.data)
        if not javascript_trim(result):
            raise UploadError("文件解析结果为空，请确认文件包含可提取的文本内容")
        return result
