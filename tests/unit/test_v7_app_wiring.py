from datetime import UTC, datetime

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.identity.models import UserRecord
from tests.contract.api_support import MemoryStore
from tests.support.v9_identity_ports import HistoricalPermissionStore


def test_authentication_configuration_preserves_original_defaults_and_empty_values(monkeypatch):
    for key in ("JWT_SECRET", "JWT_ACCESS_EXPIRES", "JWT_REFRESH_EXPIRES"):
        monkeypatch.delenv(key, raising=False)
    config = Settings()
    assert config.jwt_secret.get_secret_value() == "dev-secret-change-me"
    assert config.jwt_access_expires == "2h"
    assert config.jwt_refresh_expires == "7d"
    monkeypatch.setenv("JWT_SECRET", "")
    monkeypatch.setenv("JWT_ACCESS_EXPIRES", "120")
    monkeypatch.setenv("JWT_REFRESH_EXPIRES", " 2h ")
    config = Settings()
    assert config.jwt_secret.get_secret_value() == ""
    assert config.jwt_access_expires == "120"
    assert config.jwt_refresh_expires == " 2h "
    assert Settings(jwt_access_expires=None).jwt_access_expires is None


class IdentityStore:
    def __init__(self):
        self.calls = []

    async def find_user_by_id(self, raw_id):
        self.calls.append(("user", raw_id))
        return UserRecord(
            id="7001",
            username="synthetic-app-user",
            password="unused",
            status=1,
            created_at=datetime(2024, 1, 1, tzinfo=UTC),
            updated_at=datetime(2024, 1, 1, tzinfo=UTC),
        )

    async def role_codes(self, user_id):
        self.calls.append(("roles", user_id))
        return ["ROLE_REVIEWER"]


async def test_identity_injection_shares_ids_clock_and_keeps_me_second_read(monkeypatch):
    from knowledge_hub.app import lifespan

    def forbidden(*args, **kwargs):
        raise AssertionError("Injected identity must not construct database clients")

    monkeypatch.setattr(lifespan, "PostgresDatabase", forbidden)
    monkeypatch.setattr(lifespan, "MongoDatabase", forbidden)
    store = IdentityStore()
    app = create_app(
        Settings(rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=store,
        permission_store=HistoricalPermissionStore(),
    )
    async with app.router.lifespan_context(app):
        identity = app.state.identity_services
        assert identity.auth.users.store is store
        assert identity.auth.users.ids is app.state.document_services.ids
        assert identity.auth.users.clock is app.state.document_services.clock
        token = identity.tokens.sign({"sub": "7001", "type": "access"}, expires_in="2h")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/auth/me", headers={"authorization": "Bearer " + token})
        assert response.status_code == 200
        assert response.json() == {
            "userId": "7001",
            "username": "synthetic-app-user",
            "realName": None,
            "email": None,
            "avatar": None,
            "roles": ["ROLE_REVIEWER"],
            "permissions": [],
        }
        assert store.calls == [
            ("user", "7001"),
            ("roles", "7001"),
            ("user", "7001"),
            ("roles", "7001"),
        ]
    assert not hasattr(app.state, "identity_services")


async def test_unconfigured_identity_is_explicit_and_does_not_fabricate_user():
    app = create_app(Settings(rustfs_enabled=False), document_store=MemoryStore())
    async with app.router.lifespan_context(app):
        token = app.state.identity_services.tokens.sign(
            {"sub": "7001", "type": "access"}, expires_in="2h"
        )
        with pytest.raises(RuntimeError, match="Identity store is not configured"):
            await app.state.identity_services.auth.build_auth_user("7001")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client:
            response = await client.get("/auth/me", headers={"authorization": "Bearer " + token})
        assert response.status_code == 500


async def test_empty_secret_rejects_startup_without_leaving_identity_state():
    app = create_app(Settings(rustfs_enabled=False, jwt_secret=""), document_store=MemoryStore())
    with pytest.raises(Exception, match="JwtStrategy requires a secret or key"):
        async with app.router.lifespan_context(app):
            pytest.fail("The original strategy rejects the empty configured key")
    assert not hasattr(app.state, "identity_services")
