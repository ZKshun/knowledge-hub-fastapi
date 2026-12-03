import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import cast

from fastapi import FastAPI
from pymongo.asynchronous.collection import AsyncCollection
from sqlalchemy import text

from knowledge_hub.app.identity import build_identity_services, verification_resources
from knowledge_hub.app.pipeline import PipelineRuntime, UnconfiguredDocumentReader
from knowledge_hub.app.reviews import build_review_service
from knowledge_hub.app.teams import build_team_service
from knowledge_hub.core.clock import SystemClock
from knowledge_hub.core.config import Settings
from knowledge_hub.core.ids import SnowflakeIdGenerator
from knowledge_hub.core.logging import configure_logging
from knowledge_hub.core.security import validate_strategy_secret
from knowledge_hub.integrations.mail.models import Mailer
from knowledge_hub.integrations.mongodb.client import MongoDatabase
from knowledge_hub.integrations.object_storage.client import RustfsStorage
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.integrations.redis.models import RedisStore
from knowledge_hub.modules.documents.models import DocumentPipelinePublisher, DocumentStore
from knowledge_hub.modules.documents.pipeline_reader import PostgresMongoDocumentReader
from knowledge_hub.modules.documents.router import DocumentServices
from knowledge_hub.modules.documents.storage_models import DocumentContentRecord
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.identity.models import IdentityStore
from knowledge_hub.modules.identity.permission_models import PermissionStore
from knowledge_hub.modules.ingestion.dispatcher import FileParser
from knowledge_hub.modules.ingestion.models import ObjectStorage
from knowledge_hub.modules.ingestion.router import IngestionServices
from knowledge_hub.modules.pipeline.models import DocumentReader
from knowledge_hub.modules.reviews.models import ReviewStore
from knowledge_hub.modules.reviews.router import ReviewServices
from knowledge_hub.modules.teams.models import TeamStore


@asynccontextmanager
async def application_lifespan(
    app: FastAPI,
    settings: Settings | None,
    document_store: DocumentStore | None,
    object_storage: ObjectStorage | None = None,
    document_publisher: DocumentPipelinePublisher | None = None,
    document_reader: DocumentReader | None = None,
    review_store: ReviewStore | None = None,
    identity_store: IdentityStore | None = None,
    redis_store: RedisStore | None = None,
    mailer: Mailer | None = None,
    permission_store: PermissionStore | None = None,
    team_store: TeamStore | None = None,
) -> AsyncIterator[None]:
    config = settings if settings is not None else Settings()
    validate_strategy_secret(config.jwt_secret.get_secret_value())
    configure_logging()
    clock = SystemClock()
    pipeline = PipelineRuntime(config, clock)
    async with (
        AsyncExitStack() as resources,
        AsyncExitStack() as pipeline_resources,
        verification_resources(config, redis_store, mailer) as (email, activation, reset_codes),
    ):
        pipeline_resources.push_async_callback(pipeline.close)
        if document_store is None:
            postgres = PostgresDatabase(config)
            resources.push_async_callback(postgres.close)
            mongo = MongoDatabase(config)
            resources.push_async_callback(mongo.close)
            async with postgres.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            await mongo.database.command("ping")
            collection = cast(
                AsyncCollection[DocumentContentRecord],
                mongo.database.get_collection("document_content"),
            )
            document_store = PostgresMongoDocumentStore(postgres, collection)
        if document_reader is None:
            document_reader = (
                PostgresMongoDocumentReader(
                    document_store.postgres, document_store.contents.collection
                )
                if isinstance(document_store, PostgresMongoDocumentStore)
                else UnconfiguredDocumentReader()
            )
        pipeline.bind_reader(document_reader)
        await pipeline.rabbit.initialize()
        publisher = document_publisher if document_publisher is not None else pipeline.publisher
        ids = SnowflakeIdGenerator(
            worker_id=config.snowflake_worker_id, offset_ms=config.snowflake_offset, clock=clock
        )
        review_service = build_review_service(
            documents=document_store, store=review_store, publisher=publisher, ids=ids, clock=clock
        )
        identity_services = build_identity_services(
            documents=document_store,
            store=identity_store,
            permission_store=permission_store,
            config=config,
            ids=ids,
            clock=clock,
            email=email,
            activation=activation,
            reset_codes=reset_codes,
        )
        team_service = build_team_service(documents=document_store, store=team_store, ids=ids)
        document_services = DocumentServices(
            store=document_store,
            publisher=publisher,
            ids=ids,
            clock=clock,
            review=review_service,
            require_approval=config.document_require_approval,
        )
        if object_storage is None:
            storage = RustfsStorage(config)
            initialization = asyncio.create_task(storage.initialize())
            resources.push_async_callback(_close_storage, storage, initialization)
            object_storage = storage
        ingestion_services = IngestionServices(
            parser=FileParser(object_storage),
            storage=object_storage,
        )
        await pipeline.initialize_indexes()
        app.state.document_services = document_services
        app.state.review_services = ReviewServices(review_service)
        app.state.identity_services = identity_services
        app.state.team_service = team_service
        app.state.ingestion_services = ingestion_services
        app.state.pipeline = pipeline
        try:
            yield
        finally:
            del app.state.document_services
            del app.state.review_services
            del app.state.identity_services
            del app.state.team_service
            del app.state.ingestion_services
            del app.state.pipeline


async def _close_storage(storage: RustfsStorage, initialization: asyncio.Task[None]) -> None:
    initialization.cancel()
    await asyncio.gather(initialization, return_exceptions=True)
    await storage.close()
