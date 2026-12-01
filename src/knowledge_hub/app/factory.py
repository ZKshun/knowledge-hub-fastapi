from fastapi import FastAPI

from knowledge_hub.app.error_handlers import register_error_handlers
from knowledge_hub.app.lifespan import application_lifespan
from knowledge_hub.app.responses import LegacyJSONResponse
from knowledge_hub.app.safe_errors import SafeExceptionMiddleware
from knowledge_hub.app.transport import LegacyTransportMiddleware
from knowledge_hub.core.config import Settings
from knowledge_hub.core.logging import RequestLoggingMiddleware
from knowledge_hub.modules.documents.models import DocumentStore
from knowledge_hub.modules.documents.router import router as documents_router
from knowledge_hub.modules.ingestion.models import ObjectStorage
from knowledge_hub.modules.ingestion.router import router as ingestion_router


def create_app(
    settings: Settings | None = None,
    *,
    document_store: DocumentStore | None = None,
    object_storage: ObjectStorage | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Knowledge Hub",
        version="0.2.0",
        default_response_class=LegacyJSONResponse,
        redirect_slashes=False,
        lifespan=lambda app: application_lifespan(app, settings, document_store, object_storage),
    )
    register_error_handlers(app)
    app.include_router(documents_router)
    app.include_router(ingestion_router)
    configure_openapi(app)
    app.add_middleware(LegacyTransportMiddleware)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(SafeExceptionMiddleware)
    return app


def configure_openapi(app: FastAPI) -> None:
    schema = app.openapi()
    for path in schema["paths"].values():
        for operation in path.values():
            operation.get("responses", {}).pop("422", None)
    app.openapi_schema = schema
