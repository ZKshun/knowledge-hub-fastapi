import httpx

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore
from tests.support.unit_identity import UnitIdentityStore, authorization
from tests.support.v9_identity_ports import HistoricalPermissionStore


class CountStore:
    async def count_pending(self) -> int:
        return 7


async def test_review_store_injection_uses_shared_lifespan_without_creating_database(monkeypatch):
    from knowledge_hub.app import lifespan

    def forbidden(*args, **kwargs):
        raise AssertionError("Injected stores must not create database clients")

    monkeypatch.setattr(lifespan, "PostgresDatabase", forbidden)
    monkeypatch.setattr(lifespan, "MongoDatabase", forbidden)
    app = create_app(
        Settings(rustfs_enabled=False),
        document_store=MemoryStore(),
        review_store=CountStore(),
        identity_store=UnitIdentityStore(),
        permission_store=HistoricalPermissionStore(),
    )
    async with app.router.lifespan_context(app):
        service = app.state.review_services.service
        assert service.documents is app.state.document_services.store
        assert service.ids is app.state.document_services.ids
        assert service.clock is app.state.document_services.clock
        assert service.publisher is app.state.document_services.publisher
        assert app.state.document_services.review is service
        assert app.state.document_services.require_approval is True
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get(
                "/documents/reviews/tasks/pending-count", headers=authorization(app)
            )
        assert response.status_code == 200
        assert response.content == b"7"
        assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert not hasattr(app.state, "review_services")


async def test_injected_document_store_without_review_store_fails_explicitly_on_review():
    app = create_app(
        Settings(rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=UnitIdentityStore(),
        permission_store=HistoricalPermissionStore(),
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get(
                "/documents/reviews/tasks/pending-count", headers=authorization(app)
            )
        assert response.status_code == 500
        assert response.json() == {"statusCode": 500, "message": "Internal server error"}
