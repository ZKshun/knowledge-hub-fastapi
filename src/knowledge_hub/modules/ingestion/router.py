from dataclasses import dataclass
from typing import cast

from fastapi import APIRouter, Request

from knowledge_hub.modules.documents.router import Services
from knowledge_hub.modules.documents.schemas import ErrorResponse
from knowledge_hub.modules.identity.guards import IdentityRoute, current_user
from knowledge_hub.modules.ingestion.dispatcher import FileParser
from knowledge_hub.modules.ingestion.errors import UploadError
from knowledge_hub.modules.ingestion.models import ObjectStorage
from knowledge_hub.modules.ingestion.multipart import read_upload
from knowledge_hub.modules.ingestion.schemas import UploadParseRequest, UploadResult
from knowledge_hub.modules.ingestion.service import upload_and_create_document


@dataclass(frozen=True, slots=True)
class IngestionServices:
    parser: FileParser
    storage: ObjectStorage


router = APIRouter(
    prefix="/documents",
    route_class=IdentityRoute,
    tags=["documents"],
    responses={
        400: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)


@router.post(
    "/upload/parse",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {
                            "file": {"type": "string", "format": "binary"},
                            **{
                                name: {"type": "boolean" if name == "isPublic" else "string"}
                                for name in (
                                    "categoryId",
                                    "teamId",
                                    "authorId",
                                    "tags",
                                    "remark",
                                    "createBy",
                                    "isPublic",
                                )
                            },
                        },
                    }
                }
            },
        }
    },
)
async def upload(request: Request, documents: Services) -> UploadResult:
    file, raw_meta = await read_upload(request)
    meta = UploadParseRequest.model_validate(raw_meta)
    if file is None:
        raise UploadError("请上传文件（form-data 字段名: file）")
    ingestion = cast(IngestionServices, request.app.state.ingestion_services)
    return await upload_and_create_document(
        file,
        meta,
        parser=ingestion.parser,
        storage=ingestion.storage,
        documents=documents,
        actor=current_user(request),
    )
