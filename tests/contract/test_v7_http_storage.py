"""The original v7 request sequences against the Python application and two real stores."""

import json
from pathlib import Path

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from scripts.legacy_v7.launch import SECRET
from tests.support.storage import Databases
from tests.support.v7_http_replay import replay

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/contracts/v7/http"


@pytest.mark.parametrize("mode", ["default", "no-review"])
async def test_v7_original_http_and_storage(storage: Databases, mode: str) -> None:
    original = json.loads((FIXTURES / (mode + ".json")).read_text(encoding="utf-8"))
    if mode == "default":
        additional = json.loads((FIXTURES / "additional/observed.json").read_text(encoding="utf-8"))
        original["observations"].extend(additional["observations"])
        original["snapshots"].update(additional["snapshots"])
    config = Settings(
        _env_file=None,
        rabbitmq_enabled=False,
        elasticsearch_enabled=False,
        neo4j_enabled=False,
        rustfs_enabled=False,
        jwt_secret=SECRET,
        document_require_approval="false" if mode == "no-review" else "true",
        embedding_api_key="synthetic-v7-http-only",
    )
    app = create_app(
        config, document_store=PostgresMongoDocumentStore(storage.postgres, storage.collection)
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client,
    ):
        await replay(client, storage, original)
