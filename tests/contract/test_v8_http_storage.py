"""Replay all three original v8 HTTP modes against real isolated stores."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from scripts.legacy_v8.launch import SECRET
from scripts.legacy_v8.smtp_sink import PASSWORD, USER, Sink
from tests.support.storage import Databases
from tests.support.v8_http_replay import owned_redis, replay

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v8/http"


@pytest.mark.parametrize(
    "mode,database", [("default", 10), ("email-verify", 11), ("no-review", 12)]
)
async def test_v8_original_http_and_storage(
    storage: Databases, tmp_path: Path, mode: str, database: int
) -> None:
    original = json.loads((FIXTURES / mode / "observed.json").read_text(encoding="utf-8"))
    sink = Sink(tmp_path, "accept")
    server = await asyncio.start_server(sink.handle, "127.0.0.1", 0, limit=4 * 1024 * 1024)
    port = server.sockets[0].getsockname()[1]
    config = Settings(
        _env_file=None,
        rabbitmq_enabled=False,
        elasticsearch_enabled=False,
        neo4j_enabled=False,
        rustfs_enabled=False,
        jwt_secret=SECRET,
        document_require_approval="false" if mode == "no-review" else "true",
        require_email_verification="true" if mode == "email-verify" else "false",
        embedding_api_key="synthetic-v8-http-only",
        redis_host="127.0.0.1",
        redis_port=56379,
        redis_db=database,
        mail_host="127.0.0.1",
        mail_port=port,
        mail_secure="false",
        mail_user=USER,
        mail_pass=PASSWORD,
        mail_from="Knowledge Hub <noreply@synthetic.invalid>",
        app_public_url="http://127.0.0.1:43118",
    )
    app = create_app(
        config, document_store=PostgresMongoDocumentStore(storage.postgres, storage.collection)
    )
    try:
        async with (
            owned_redis(database, storage.schema) as redis,
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://test",
            ) as client,
        ):
            await replay(client, storage, redis, storage.schema, original)
    finally:
        server.close()
        await server.wait_closed()
