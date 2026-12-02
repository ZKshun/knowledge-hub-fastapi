from dataclasses import asdict, dataclass
from typing import Annotated, cast

from fastapi import APIRouter, Body, Depends, Request, Response

from knowledge_hub.core.identifiers import DocumentId
from knowledge_hub.modules.documents.schemas import DocumentMetadataResponse, ErrorResponse
from knowledge_hub.modules.documents.transport import document_path_parameter
from knowledge_hub.modules.identity.guards import IdentityRoute, current_user, roles
from knowledge_hub.modules.reviews.schemas import (
    ReviewDecisionRequest,
    ReviewPageResponse,
    ReviewResponse,
    ReviewTasksQueryRequest,
    review_page_response,
    review_query,
    review_query_parameters,
    review_response,
)
from knowledge_hub.modules.reviews.service import ReviewService


@dataclass(frozen=True, slots=True)
class ReviewServices:
    service: ReviewService


def get_review_services(request: Request) -> ReviewServices:
    return cast(ReviewServices, request.app.state.review_services)


def parse_review_query(request: Request) -> ReviewTasksQueryRequest:
    data: dict[str, object] = {}
    for key in request.query_params:
        values = request.query_params.getlist(key)
        data[key] = values[0] if len(values) == 1 else values
    return ReviewTasksQueryRequest.model_validate(data)


def parse_document_id(document_id: str, request: Request) -> str:
    return document_path_parameter(request.scope, "document_id", document_id)


def parse_review_id(review_id: str, request: Request) -> str:
    return document_path_parameter(request.scope, "review_id", review_id)


Services = Annotated[ReviewServices, Depends(get_review_services)]
QueryInput = Annotated[ReviewTasksQueryRequest, Depends(parse_review_query)]
DocumentParameter = Annotated[str, Depends(parse_document_id)]
ReviewParameter = Annotated[str, Depends(parse_review_id)]
router = APIRouter(
    prefix="/documents",
    route_class=IdentityRoute,
    tags=["reviews"],
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)


@router.get("/reviews/tasks", openapi_extra={"parameters": review_query_parameters()})
@router.head("/reviews/tasks", include_in_schema=False)
@roles("ROLE_REVIEWER", "ROLE_ADMIN")
async def list_tasks(query: QueryInput, services: Services) -> ReviewPageResponse:
    return review_page_response(await services.service.list_tasks(review_query(query)))


@router.get("/reviews/tasks/pending-count", response_class=Response)
@router.head("/reviews/tasks/pending-count", include_in_schema=False)
@roles("ROLE_REVIEWER", "ROLE_ADMIN")
async def pending_count(services: Services) -> Response:
    count = await services.service.count_pending()
    return Response(str(count), media_type="text/html")


@router.post("/{document_id}/reviews/submit", status_code=201)
async def submit(document_id: DocumentParameter, services: Services) -> DocumentMetadataResponse:
    document = await services.service.submit_for_review(DocumentId(document_id))
    return DocumentMetadataResponse.model_validate(asdict(document))


@router.get("/{document_id}/reviews/current", response_model=ReviewResponse)
@router.head(
    "/{document_id}/reviews/current", include_in_schema=False, response_model=ReviewResponse
)
async def current(
    document_id: DocumentParameter, services: Services, request: Request
) -> ReviewResponse | Response:
    record = await services.service.current_pending_for_document(DocumentId(document_id))
    if record is not None:
        return review_response(record)
    response = Response(status_code=200)
    if request.method == "HEAD":
        del response.headers["content-length"]
    return response


@router.get("/{document_id}/reviews/history")
@router.head("/{document_id}/reviews/history", include_in_schema=False)
async def history(document_id: DocumentParameter, services: Services) -> list[ReviewResponse]:
    return [
        review_response(record)
        for record in await services.service.history_for_document(DocumentId(document_id))
    ]


@router.post("/reviews/tasks/{review_id}/approve", status_code=201)
@roles("ROLE_REVIEWER", "ROLE_ADMIN")
async def approve(
    review_id: ReviewParameter,
    services: Services,
    request: Request,
    payload: Annotated[ReviewDecisionRequest | None, Body()] = None,
) -> DocumentMetadataResponse:
    decision = payload if payload is not None else ReviewDecisionRequest.model_validate({})
    actor = current_user(request)
    document = await services.service.approve(
        review_id,
        actor.user_id,
        actor.real_name if actor.real_name is not None else actor.username,
        decision.review_comment,
    )
    return DocumentMetadataResponse.model_validate(asdict(document))


@router.post("/reviews/tasks/{review_id}/reject", status_code=201)
@roles("ROLE_REVIEWER", "ROLE_ADMIN")
async def reject(
    review_id: ReviewParameter,
    services: Services,
    request: Request,
    payload: Annotated[ReviewDecisionRequest | None, Body()] = None,
) -> DocumentMetadataResponse:
    decision = payload if payload is not None else ReviewDecisionRequest.model_validate({})
    actor = current_user(request)
    document = await services.service.reject(
        review_id,
        decision.review_comment if decision.review_comment is not None else "",
        actor.user_id,
        actor.real_name if actor.real_name is not None else actor.username,
    )
    return DocumentMetadataResponse.model_validate(asdict(document))
