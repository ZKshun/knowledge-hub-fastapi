from fastapi import FastAPI

from knowledge_hub.app.error_handlers import register_error_handlers
from knowledge_hub.app.lifespan import application_lifespan
from knowledge_hub.app.responses import LegacyJSONResponse
from knowledge_hub.app.safe_errors import SafeExceptionMiddleware
from knowledge_hub.app.transport import LegacyTransportMiddleware
from knowledge_hub.core.config import Settings
from knowledge_hub.core.logging import RequestLoggingMiddleware
from knowledge_hub.integrations.mail.models import Mailer
from knowledge_hub.integrations.redis.models import RedisStore
from knowledge_hub.modules.documents.models import DocumentPipelinePublisher, DocumentStore
from knowledge_hub.modules.documents.router import router as documents_router
from knowledge_hub.modules.identity.models import IdentityStore
from knowledge_hub.modules.identity.permission_models import PermissionStore
from knowledge_hub.modules.identity.permission_router import router as permission_router
from knowledge_hub.modules.identity.role_router import router as role_router
from knowledge_hub.modules.identity.router import router as identity_router
from knowledge_hub.modules.identity.user_router import router as user_router
from knowledge_hub.modules.ingestion.models import ObjectStorage
from knowledge_hub.modules.ingestion.router import router as ingestion_router
from knowledge_hub.modules.pipeline.models import DocumentReader
from knowledge_hub.modules.reviews.models import ReviewStore
from knowledge_hub.modules.reviews.router import router as reviews_router
from knowledge_hub.modules.teams.models import TeamStore
from knowledge_hub.modules.teams.router import router as teams_router


def create_app(
    settings: Settings | None = None,
    *,
    document_store: DocumentStore | None = None,
    object_storage: ObjectStorage | None = None,
    document_publisher: DocumentPipelinePublisher | None = None,
    document_reader: DocumentReader | None = None,
    review_store: ReviewStore | None = None,
    identity_store: IdentityStore | None = None,
    redis_store: RedisStore | None = None,
    mailer: Mailer | None = None,
    permission_store: PermissionStore | None = None,
    team_store: TeamStore | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Knowledge Hub",
        version="0.9.0",
        default_response_class=LegacyJSONResponse,
        redirect_slashes=False,
        lifespan=lambda app: application_lifespan(
            app,
            settings,
            document_store,
            object_storage,
            document_publisher,
            document_reader,
            review_store,
            identity_store,
            redis_store,
            mailer,
            permission_store,
            team_store,
        ),
    )
    register_error_handlers(app)
    app.include_router(identity_router)
    app.include_router(user_router)
    app.include_router(role_router)
    app.include_router(permission_router)
    app.include_router(teams_router)
    app.include_router(reviews_router)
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
