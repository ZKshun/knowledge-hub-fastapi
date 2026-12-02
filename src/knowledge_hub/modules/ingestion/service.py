from knowledge_hub.core.text import content_length, utf16_prefix
from knowledge_hub.modules.documents.models import CreateDocumentCommand, DocumentStatus
from knowledge_hub.modules.documents.router import DocumentServices
from knowledge_hub.modules.documents.service import create_document
from knowledge_hub.modules.identity.models import AuthUser
from knowledge_hub.modules.ingestion.dispatcher import (
    SUPPORTED_EXTENSIONS,
    SUPPORTED_LIST,
    FileParser,
)
from knowledge_hub.modules.ingestion.errors import UploadError
from knowledge_hub.modules.ingestion.markdown import (
    decode_upload_filename,
    get_extension,
    title_from_filename,
)
from knowledge_hub.modules.ingestion.models import ObjectStorage, UploadedDocument
from knowledge_hub.modules.ingestion.schemas import UploadParseRequest, UploadResult


async def upload_and_create_document(
    file: UploadedDocument,
    meta: UploadParseRequest,
    *,
    parser: FileParser,
    storage: ObjectStorage,
    documents: DocumentServices,
    actor: AuthUser | None = None,
) -> UploadResult:
    if not file.data:
        raise UploadError("文件不能为空")
    name = decode_upload_filename(file.file_name)
    extension = get_extension(name)
    if extension not in SUPPORTED_EXTENSIONS:
        raise UploadError(f"不支持的文件格式: {extension}，支持的格式: {SUPPORTED_LIST}")
    try:
        content = await parser.parse(UploadedDocument(name, file.data, file.content_type))
    except UploadError:
        raise
    except Exception as error:
        raise UploadError(f"文件解析失败: {error}") from error
    file_url = None
    if storage.is_enabled():
        try:
            file_url = await storage.upload_bytes(
                file.data,
                file_name=name,
                content_type=file.content_type or "application/octet-stream",
                prefix="documents",
            )
        except Exception as error:
            raise UploadError(f"原文件上传失败: {error}") from error
    title = title_from_filename(name)
    created = await create_document(
        CreateDocumentCommand(
            title=title,
            content=content,
            category_id=meta.category_id,
            team_id=meta.team_id,
            author_id=meta.author_id,
            tags=meta.tags,
            remark=meta.remark,
            create_by=meta.create_by,
            is_public=meta.is_public,
            status=DocumentStatus.DRAFT,
        ),
        store=documents.store,
        ids=documents.ids,
        clock=documents.clock,
        publisher=documents.publisher,
        require_approval=documents.require_approval,
        actor=actor,
    )
    return UploadResult(
        document_id=created.document.id,
        title=title,
        file_url=file_url,
        file_size=len(file.data),
        file_extension=extension,
        content_length=content_length(content),
        content_preview=utf16_prefix(content, 200),
        status=DocumentStatus.DRAFT,
    )
