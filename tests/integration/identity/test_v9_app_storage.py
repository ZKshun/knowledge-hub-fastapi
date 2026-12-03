"""The real permission/team repositories share the already-injected PostgreSQL owner."""

import pytest
from sqlalchemy import text

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from tests.support.storage import Databases
from tests.unit.test_v8_app_wiring import MailProbe, RedisProbe


async def test_v9_real_stores_share_existing_database_and_do_not_close_it(
    storage: Databases, monkeypatch
):
    from knowledge_hub.app import lifespan

    def forbidden(*args, **kwargs):
        pytest.fail("An injected document database must supply the identity and team stores")

    monkeypatch.setattr(lifespan, "PostgresDatabase", forbidden)
    monkeypatch.setattr(lifespan, "MongoDatabase", forbidden)
    closed = []
    original_close = storage.postgres.close

    async def close():
        closed.append(True)
        await original_close()

    monkeypatch.setattr(storage.postgres, "close", close)
    documents = PostgresMongoDocumentStore(storage.postgres, storage.collection)
    app = create_app(
        Settings(_env_file=None, rustfs_enabled=False),
        document_store=documents,
        redis_store=RedisProbe(),
        mailer=MailProbe(),
    )
    async with app.router.lifespan_context(app):
        identity = app.state.identity_services
        teams = app.state.team_service
        assert identity.users.permissions is identity.permissions
        assert identity.users.store.postgres is storage.postgres
        assert identity.permissions.store.postgres is storage.postgres
        assert teams.store.postgres is storage.postgres
        user = await identity.auth.build_auth_user("1000000000000000003")
        assert user.roles == ["ROLE_USER"]
        assert set(user.permissions) == {
            "dashboard",
            "document",
            "document:list",
            "document:create",
            "search",
            "profile",
        }
        assert len(await identity.permissions.list_all()) == 17
        detail = await teams.get_detail("8000000000000000002")
        assert detail.member_count == 2
        assert len(await teams.list_members("8000000000000000002")) == 2
    assert closed == []
    assert not hasattr(app.state, "team_service")
    async with storage.postgres.engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM kh_permission")) == 17
