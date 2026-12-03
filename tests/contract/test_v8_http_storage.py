"""Retain the v8 498 inputs, using their independently captured v9 expectations."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from scripts.legacy_v8.smtp_sink import PASSWORD, USER, Sink
from scripts.legacy_v9.http_launch import SECRET
from tests.support.storage import Databases
from tests.support.v9_http_replay import owned_redis, replay

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v8/http"


@pytest.mark.parametrize(
    "mode,database", [("default", 10), ("email-verify", 11), ("no-review", 12)]
)
async def test_v8_original_http_and_storage(
    storage: Databases, tmp_path: Path, mode: str, database: int
) -> None:
    historical = json.loads((FIXTURES / mode / "observed.json").read_text(encoding="utf-8"))
    current = FIXTURES.parents[1] / "v9/http" / (mode + "-001") / "observed.json"
    original = json.loads(current.read_text(encoding="utf-8"))
    count = {"default": 452, "email-verify": 27, "no-review": 19}[mode]
    assert len(historical["observations"]) == count
    prefix = original["observations"][:count]
    assert [row["case"] for row in prefix] == [row["case"] for row in historical["observations"]]
    original = original | {"observations": prefix}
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
        redis_port=int(os.environ.get("KH_V9_REDIS_PORT", "56380")),
        redis_db=database,
        mail_host="127.0.0.1",
        mail_port=port,
        mail_secure="false",
        mail_user=USER,
        mail_pass=PASSWORD,
        mail_from="Knowledge Hub <noreply@synthetic.invalid>",
        app_public_url=f"http://127.0.0.1:{43124 + database - 10}",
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
