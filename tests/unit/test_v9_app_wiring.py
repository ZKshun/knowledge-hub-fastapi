"""The v9 stores use explicit injection and the existing application lifetime."""

import inspect

import httpx
import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore
from tests.support.unit_identity import UnitIdentityStore
from tests.unit.test_v8_app_wiring import MailProbe, RedisProbe


class PermissionProbe:
    def __init__(self):
        self.calls = []
        self.closed = False

    async def direct_permission_codes(self, user_id):
        self.calls.append(("direct", user_id))
        return ["document:list"]

    async def role_permission_codes(self, user_id):
        self.calls.append(("viaRole", user_id))
        return ["document:list", "document:create"]

    async def enabled_role_codes(self, user_id):
        self.calls.append(("adminRoles", user_id))
        return ["ROLE_REVIEWER"]

    async def close(self):
        self.closed = True


class TeamProbe:
    def __init__(self):
        self.closed = False

    async def list_enabled_teams(self):
        return []

    async def close(self):
        self.closed = True


async def test_v9_injected_stores_share_services_and_remain_owned_by_caller(monkeypatch):
    from knowledge_hub.app import lifespan

    assert {"permission_store", "team_store"} <= inspect.signature(create_app).parameters.keys()

    def forbidden(*args, **kwargs):
        pytest.fail("Explicit stores must not open another database connection")

    monkeypatch.setattr(lifespan, "PostgresDatabase", forbidden)
    monkeypatch.setattr(lifespan, "MongoDatabase", forbidden)
    permissions, teams, redis, mail = PermissionProbe(), TeamProbe(), RedisProbe(), MailProbe()
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=UnitIdentityStore(),
        permission_store=permissions,
        team_store=teams,
        redis_store=redis,
        mailer=mail,
    )
    async with app.router.lifespan_context(app):
        identity = app.state.identity_services
        assert identity.users.permissions is identity.permissions
        assert identity.permissions.store is permissions
        assert app.state.team_service.store is teams
        assert (
            identity.permissions.ids
            is app.state.team_service.ids
            is app.state.document_services.ids
        )
        user = await identity.auth.build_auth_user("7001")
        assert user.permissions == ["document:list", "document:create"]
        assert permissions.calls == [
            ("direct", "7001"),
            ("viaRole", "7001"),
            ("adminRoles", "7001"),
        ]
        assert await app.state.team_service.get_tree() == []
    assert not any(probe.closed for probe in (permissions, teams, redis, mail))
    assert not hasattr(app.state, "identity_services")
    assert not hasattr(app.state, "team_service")


async def test_v9_missing_stores_are_explicit_and_never_supply_empty_permissions(monkeypatch):
    from knowledge_hub.app import lifespan

    def forbidden(*args, **kwargs):
        pytest.fail("Missing stores must not silently connect to default databases")

    monkeypatch.setattr(lifespan, "PostgresDatabase", forbidden)
    monkeypatch.setattr(lifespan, "MongoDatabase", forbidden)
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=UnitIdentityStore(),
        redis_store=RedisProbe(),
        mailer=MailProbe(),
    )
    async with app.router.lifespan_context(app):
        assert hasattr(app.state, "team_service")
        assert hasattr(app.state.identity_services, "permissions")
        with pytest.raises(RuntimeError, match="Permission store is not configured"):
            await app.state.identity_services.auth.build_auth_user("7001")
        with pytest.raises(RuntimeError, match="Permission store is not configured"):
            await app.state.identity_services.permissions.list_all()
        with pytest.raises(RuntimeError, match="Team store is not configured"):
            await app.state.team_service.get_tree()
    assert not hasattr(app.state, "team_service")


@pytest.mark.parametrize(
    "kind,code,label", (("missing", 404, "Not Found"), ("bad", 400, "Bad Request"))
)
async def test_v9_team_application_errors_keep_original_http_shape(kind, code, label):
    from knowledge_hub.modules.teams.errors import TeamBadRequest, TeamNotFound

    app = create_app(Settings(_env_file=None))
    error = (
        TeamNotFound("团队不存在") if kind == "missing" else TeamBadRequest("存在子团队，无法删除")
    )

    @app.get("/synthetic-v9-team-error")
    async def fail():
        raise error

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    ) as client:
        response = await client.get("/synthetic-v9-team-error")
    assert response.status_code == code
    assert response.json() == {"message": str(error), "error": label, "statusCode": code}
