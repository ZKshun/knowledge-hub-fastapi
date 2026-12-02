from dataclasses import asdict, dataclass
from typing import Annotated, cast

from fastapi import APIRouter, Body, Depends, Request

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.modules.documents.models import (
    DocumentPipelinePublisher,
    DocumentStore,
    ReviewSubmitter,
)
from knowledge_hub.modules.documents.schemas import (
    CreateDocumentRequest,
    DeleteDocumentResponse,
    DocumentMetadataResponse,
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
    archive_document,
    create_document,
    delete_document,
    get_document,
    list_documents,
    publish_document,
    save_document_as_draft,
    update_document,
)
from knowledge_hub.modules.documents.transport import document_path_parameter
from knowledge_hub.modules.identity.guards import IdentityRoute, current_user


@dataclass(frozen=True, slots=True)
class DocumentServices:
    store: DocumentStore
    ids: IdGenerator
    clock: Clock
    publisher: DocumentPipelinePublisher
    review: ReviewSubmitter
    require_approval: bool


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
    route_class=IdentityRoute,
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
    request: Request,
    payload: Annotated[CreateDocumentRequest | None, Body()] = None,
) -> DocumentResponse:
    body = payload if payload is not None else CreateDocumentRequest.model_validate({})
    detail = await create_document(
        create_command(body),
        store=services.store,
        ids=services.ids,
        clock=services.clock,
        publisher=services.publisher,
        require_approval=services.require_approval,
        actor=current_user(request),
    )
    return document_response(detail)


@router.get("", openapi_extra={"parameters": query_parameters()})
@router.head("", include_in_schema=False)
async def page(query: QueryInput, services: Services) -> DocumentPageResponse:
    return page_response(await list_documents(document_query(query), store=services.store))


@router.get("/{document_id}")
@router.head("/{document_id}", include_in_schema=False)
async def get(document_id: str, services: Services, request: Request) -> DocumentResponse:
    identifier = document_path_parameter(request.scope, "document_id", document_id)
    return document_response(await get_document(DocumentId(identifier), store=services.store))


@router.patch("/{document_id}")
async def patch(
    document_id: str,
    services: Services,
    request: Request,
    payload: Annotated[UpdateDocumentRequest | None, Body()] = None,
) -> PublishedDocumentResponse:
    body = payload if payload is not None else UpdateDocumentRequest.model_validate({})
    identifier = document_path_parameter(request.scope, "document_id", document_id)
    detail = await update_document(
        DocumentId(identifier),
        update_command(body),
        store=services.store,
        clock=services.clock,
        publisher=services.publisher,
        require_approval=services.require_approval,
        actor=current_user(request),
    )
    return published_document_response(detail)


@router.delete("/{document_id}")
async def delete(document_id: str, services: Services, request: Request) -> DeleteDocumentResponse:
    identifier = document_path_parameter(request.scope, "document_id", document_id)
    result = await delete_document(
        DocumentId(identifier), store=services.store, publisher=services.publisher
    )
    return DeleteDocumentResponse(id=result.document_id, deleted=result.deleted)


@router.put("/{document_id}/publish", status_code=200)
async def publish(
    document_id: str, services: Services, request: Request
) -> PublishedDocumentResponse:
    identifier = document_path_parameter(request.scope, "document_id", document_id)
    detail = await publish_document(
        DocumentId(identifier),
        store=services.store,
        publisher=services.publisher,
        clock=services.clock,
        review=services.review,
        require_approval=services.require_approval,
    )
    return published_document_response(detail)


@router.put("/{document_id}/archive", status_code=200)
async def archive(
    document_id: str, request: Request, services: Services
) -> DocumentMetadataResponse:
    identity = document_path_parameter(request.scope, "document_id", document_id)
    document = await archive_document(
        DocumentId(identity), store=services.store, publisher=services.publisher
    )
    return DocumentMetadataResponse.model_validate(asdict(document))


@router.put("/{document_id}/save-draft", status_code=200)
async def save_as_draft(
    document_id: str, request: Request, services: Services
) -> DocumentMetadataResponse:
    identity = document_path_parameter(request.scope, "document_id", document_id)
    document = await save_document_as_draft(
        DocumentId(identity), store=services.store, publisher=services.publisher
    )
    return DocumentMetadataResponse.model_validate(asdict(document))
