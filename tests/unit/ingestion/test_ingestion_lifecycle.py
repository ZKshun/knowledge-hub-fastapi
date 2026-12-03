import asyncio
import threading

import httpx
import pytest

from knowledge_hub.app import lifespan
from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.ingestion import dispatcher
from tests.contract.api_support import MemoryStore
from tests.support.unit_identity import UnitIdentityStore, authorization
from tests.support.v9_identity_ports import HistoricalPermissionStore


async def test_owned_storage_initializes_without_delaying_http_and_closes_after_cancel(monkeypatch):
    entered = asyncio.Event()
    events = []

    class Storage:
        def __init__(self, settings):
            events.append("created")

        async def initialize(self):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                events.append("initialization-finished")

        async def close(self):
            events.append("closed")

        def is_enabled(self):
            return True

    monkeypatch.setattr(lifespan, "RustfsStorage", Storage)
    app = create_app(
        Settings(_env_file=None),
        document_store=MemoryStore(),
        identity_store=UnitIdentityStore(),
        permission_store=HistoricalPermissionStore(),
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        await asyncio.wait_for(entered.wait(), 1)
        assert (await client.get("/documents", headers=authorization(app))).status_code == 200
        assert events == ["created"]
    assert events == ["created", "initialization-finished", "closed"]
    assert not hasattr(app.state, "ingestion_services")


async def test_disabled_storage_never_constructs_sdk_client(monkeypatch):
    from knowledge_hub.integrations.object_storage import client as storage_client

    def forbidden(*args):
        pytest.fail("Disabled storage constructed an SDK client")

    monkeypatch.setattr(storage_client, "_create_client", forbidden)
    app = create_app(Settings(_env_file=None, rustfs_enabled=False), document_store=MemoryStore())
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0)
        assert not app.state.ingestion_services.storage.is_enabled()


async def test_injected_storage_remains_owned_by_caller(monkeypatch):
    class ExternalStorage:
        def is_enabled(self):
            return False

        async def initialize(self):
            pytest.fail("External storage was initialized by application")

        async def close(self):
            pytest.fail("External storage was closed by application")

    external = ExternalStorage()
    app = create_app(
        Settings(_env_file=None), document_store=MemoryStore(), object_storage=external
    )
    async with app.router.lifespan_context(app):
        assert app.state.ingestion_services.storage is external
    assert not hasattr(app.state, "ingestion_services")


async def test_cancelled_parser_releases_event_loop_and_never_creates_document(monkeypatch):
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()

    def blocked_parse(data):
        entered.set()
        try:
            assert release.wait(5), "Test failed to release parser worker"
            return "parsed"
        finally:
            finished.set()

    monkeypatch.setattr(dispatcher, "parse_docx", blocked_parse)
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=UnitIdentityStore(),
        permission_store=HistoricalPermissionStore(),
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        client.headers.update(authorization(app))
        upload = asyncio.create_task(
            client.post("/documents/upload/parse", files={"file": ("synthetic.docx", b"data")})
        )
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            listing = await asyncio.wait_for(client.get("/documents"), 1)
            assert listing.json()["total"] == 0
            upload.cancel()
            with pytest.raises(asyncio.CancelledError):
                await upload
        finally:
            release.set()
            await asyncio.gather(upload, return_exceptions=True)
            assert await asyncio.to_thread(finished.wait, 2)
        assert (await client.get("/documents")).json()["total"] == 0


async def test_openapi_documents_actual_multipart_and_camel_case_response():
    app = create_app(Settings(_env_file=None, rustfs_enabled=False), document_store=MemoryStore())
    schema = app.openapi()
    operation = schema["paths"]["/documents/upload/parse"]["post"]
    request = operation["requestBody"]["content"]["multipart/form-data"]["schema"]
    assert request["required"] == ["file"]
    assert request["properties"]["file"] == {"type": "string", "format": "binary"}
    assert set(request["properties"]) == {
        "file",
        "categoryId",
        "teamId",
        "authorId",
        "tags",
        "remark",
        "createBy",
        "isPublic",
    }
    response = schema["components"]["schemas"]["UploadResult"]
    assert set(response["properties"]) == {
        "documentId",
        "title",
        "fileUrl",
        "fileSize",
        "fileExtension",
        "contentLength",
        "contentPreview",
        "status",
    }
