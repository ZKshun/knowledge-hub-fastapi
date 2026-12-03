"""v8 resource ownership and shared identity wiring at the application boundary."""

import pytest

from knowledge_hub.app.factory import create_app
from knowledge_hub.core.config import Settings
from tests.contract.api_support import MemoryStore
from tests.support.v8_identity_ports import UnexpectedVerificationIO
from tests.support.v9_identity_ports import HistoricalPermissionStore


class RedisProbe:
    def __init__(self):
        self.closed = False

    async def close(self):
        self.closed = True


class MailProbe:
    def __init__(self):
        self.closed = False

    async def send(self, message):
        pytest.fail("No email operation requested by this wiring test")

    async def close(self):
        self.closed = True


async def test_injected_resources_remain_owned_by_caller_and_share_user_store():
    redis, mailer, store = RedisProbe(), MailProbe(), UnexpectedVerificationIO()
    app = create_app(
        Settings(rustfs_enabled=False),
        document_store=MemoryStore(),
        identity_store=store,
        permission_store=HistoricalPermissionStore(),
        redis_store=redis,
        mailer=mailer,
    )
    async with app.router.lifespan_context(app):
        identity = app.state.identity_services
        assert identity.users is identity.auth.users
        assert identity.roles.store is identity.users.store is store
        assert identity.auth.activation.redis is redis
        assert identity.auth.reset_codes.redis is redis
        assert identity.auth.email.mailer is mailer
        assert not identity.auth.require_email_verification
    assert not redis.closed and not mailer.closed
    assert not hasattr(app.state, "identity_services")


async def test_verification_false_still_constructs_and_closes_owned_clients(monkeypatch):
    from knowledge_hub.app import identity

    events = []
    redis, mailer = RedisProbe(), MailProbe()

    def redis_factory(config):
        events.append("redis")
        return redis

    def mail_factory(config):
        events.append("mail")
        return mailer

    monkeypatch.setattr(identity, "RedisClient", redis_factory)
    monkeypatch.setattr(identity, "SmtpMailer", mail_factory)
    app = create_app(
        Settings(rustfs_enabled=False, require_email_verification="false"),
        document_store=MemoryStore(),
    )
    assert events == []
    async with app.router.lifespan_context(app):
        assert sorted(events) == ["mail", "redis"]
        assert not redis.closed and not mailer.closed
        with pytest.raises(RuntimeError, match="Identity store is not configured"):
            await app.state.identity_services.users.find_by_email("missing@synthetic.invalid")
    assert redis.closed and mailer.closed


async def test_partial_resource_construction_closes_only_created_resource(monkeypatch):
    from knowledge_hub.app import identity

    redis = RedisProbe()
    monkeypatch.setattr(identity, "RedisClient", lambda config: redis)

    def fail(config):
        raise RuntimeError("synthetic mail construction")

    monkeypatch.setattr(identity, "SmtpMailer", fail)
    app = create_app(Settings(rustfs_enabled=False), document_store=MemoryStore())
    with pytest.raises(RuntimeError, match="synthetic mail construction"):
        async with app.router.lifespan_context(app):
            pytest.fail("Unexpected successful startup")
    assert redis.closed
    assert not hasattr(app.state, "identity_services")
