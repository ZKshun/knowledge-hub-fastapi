from dataclasses import dataclass
from typing import Annotated, cast

from fastapi import APIRouter, Body, Depends, Request

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.modules.documents.models import DocumentPipelinePublisher, DocumentStore
from knowledge_hub.modules.documents.schemas import (
    CreateDocumentRequest,
    DeleteDocumentResponse,
    DocumentPageResponse,
    DocumentQueryRequest,
    DocumentResponse,
    ErrorResponse,
    PublishedDocumentResponse,
    UpdateDocumentRequest,
    create_command,
    document_query,
    document_response,
    page_response,
    published_document_response,
    query_parameters,
    update_command,
)
from knowledge_hub.modules.documents.service import (
    create_document,
    delete_document,
    get_document,
    list_documents,
    publish_document,
    update_document,
)


@dataclass(frozen=True, slots=True)
class DocumentServices:
    store: DocumentStore
    ids: IdGenerator
    clock: Clock
    publisher: DocumentPipelinePublisher


def get_services(request: Request) -> DocumentServices:
    return cast(DocumentServices, request.app.state.document_services)


def parse_query(request: Request) -> DocumentQueryRequest:
    data: dict[str, object] = {}
    for key in request.query_params:
        values = request.query_params.getlist(key)
        data[key] = values[0] if len(values) == 1 else values
    return DocumentQueryRequest.model_validate(data)


Services = Annotated[DocumentServices, Depends(get_services)]
QueryInput = Annotated[DocumentQueryRequest, Depends(parse_query)]


router = APIRouter(
    prefix="/documents",
    tags=["documents"],
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)


@router.post("", status_code=201)
async def create(
    services: Services,
    payload: Annotated[CreateDocumentRequest | None, Body()] = None,
) -> DocumentResponse:
    request = payload if payload is not None else CreateDocumentRequest.model_validate({})
    detail = await create_document(
        create_command(request),
        store=services.store,
        ids=services.ids,
        clock=services.clock,
    )
    return document_response(detail)


@router.get("", openapi_extra={"parameters": query_parameters()})
@router.head("", include_in_schema=False)
async def page(query: QueryInput, services: Services) -> DocumentPageResponse:
    return page_response(await list_documents(document_query(query), store=services.store))


@router.get("/{document_id}")
@router.head("/{document_id}", include_in_schema=False)
async def get(document_id: str, services: Services) -> DocumentResponse:
    return document_response(await get_document(DocumentId(document_id), store=services.store))


@router.patch("/{document_id}")
async def patch(
    document_id: str,
    services: Services,
    payload: Annotated[UpdateDocumentRequest | None, Body()] = None,
) -> DocumentResponse:
    request = payload if payload is not None else UpdateDocumentRequest.model_validate({})
    detail = await update_document(
        DocumentId(document_id),
        update_command(request),
        store=services.store,
        clock=services.clock,
    )
    return document_response(detail)


@router.delete("/{document_id}")
async def delete(document_id: str, services: Services) -> DeleteDocumentResponse:
    result = await delete_document(
        DocumentId(document_id), store=services.store, publisher=services.publisher
    )
    return DeleteDocumentResponse(id=result.document_id, deleted=result.deleted)


@router.put("/{document_id}/publish", status_code=200)
async def publish(document_id: str, services: Services) -> PublishedDocumentResponse:
    detail = await publish_document(
        DocumentId(document_id),
        store=services.store,
        publisher=services.publisher,
        clock=services.clock,
    )
    return published_document_response(detail)
