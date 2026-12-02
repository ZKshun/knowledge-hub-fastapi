"""Bind authentication to explicit or already-owned document database resources."""

from datetime import datetime
from typing import Never

from knowledge_hub.core.clock import Clock
from knowledge_hub.core.config import Settings
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.passwords import BcryptPasswordCodec
from knowledge_hub.core.tokens import JsonWebTokenCodec
from knowledge_hub.modules.documents.models import DocumentStore
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.identity.guards import IdentityServices
from knowledge_hub.modules.identity.models import IdentityStore, NewLinkValues, NewUserValues
from knowledge_hub.modules.identity.service import AuthService, UserService
from knowledge_hub.modules.identity.store import PostgresIdentityStore


def _unconfigured() -> Never:
    raise RuntimeError("Identity store is not configured for the injected document store")


class UnconfiguredIdentityStore:
    async def find_user_by_username(self, username: object) -> Never:
        _unconfigured()

    async def find_user_by_id(self, raw_id: object) -> Never:
        _unconfigured()

    async def role_codes(self, user_id: object) -> Never:
        _unconfigured()

    async def save_new_user(self, values: NewUserValues) -> Never:
        _unconfigured()

    async def find_role_by_code(self, code: object) -> Never:
        _unconfigured()

    async def find_user_role(self, user_id: object, role_id: object) -> Never:
        _unconfigured()

    async def save_new_link(self, values: NewLinkValues) -> Never:
        _unconfigured()

    async def touch_last_login(self, raw_id: object, now: datetime) -> Never:
        _unconfigured()

    async def user_ids_by_role_code(self, code: object) -> Never:
        _unconfigured()


def build_identity_services(
    *,
    documents: DocumentStore,
    store: IdentityStore | None,
    config: Settings,
    ids: IdGenerator,
    clock: Clock,
) -> IdentityServices:
    if store is None:
        store = (
            PostgresIdentityStore(documents.postgres)
            if isinstance(documents, PostgresMongoDocumentStore)
            else UnconfiguredIdentityStore()
        )
    tokens = JsonWebTokenCodec(secret=config.jwt_secret.get_secret_value(), clock=clock)
    users = UserService(store=store, passwords=BcryptPasswordCodec(), ids=ids, clock=clock)
    return IdentityServices(
        auth=AuthService(
            users=users,
            tokens=tokens,
            access_expires=config.jwt_access_expires,
            refresh_expires=config.jwt_refresh_expires,
        ),
        tokens=tokens,
    )
