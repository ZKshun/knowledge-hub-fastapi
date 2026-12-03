"""Bind authentication to explicit or already-owned document database resources."""

import random
import secrets
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime
from typing import Never

from knowledge_hub.app.identity_config import build_redis_config, build_smtp_config
from knowledge_hub.core.clock import Clock
from knowledge_hub.core.config import Settings
from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.core.passwords import BcryptPasswordCodec
from knowledge_hub.core.tokens import JsonWebTokenCodec
from knowledge_hub.integrations.mail.client import SmtpMailer
from knowledge_hub.integrations.mail.models import Mailer
from knowledge_hub.integrations.redis.client import RedisClient
from knowledge_hub.integrations.redis.models import RedisStore
from knowledge_hub.modules.documents.models import DocumentStore
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.identity.email import EmailService
from knowledge_hub.modules.identity.email_activation import EmailActivationService
from knowledge_hub.modules.identity.guards import IdentityServices
from knowledge_hub.modules.identity.models import (
    IdentityStore,
    NewLinkValues,
    NewUserValues,
    RoleRecord,
    UserQuery,
    UserRecord,
)
from knowledge_hub.modules.identity.password_reset import PasswordResetService
from knowledge_hub.modules.identity.permission_models import (
    NewPermissionValues,
    NewRolePermissionValues,
    NewUserPermissionValues,
    PermissionQuery,
    PermissionRecord,
    PermissionStore,
)
from knowledge_hub.modules.identity.permission_service import PermissionService
from knowledge_hub.modules.identity.permission_store import PostgresPermissionStore
from knowledge_hub.modules.identity.role_service import RoleService
from knowledge_hub.modules.identity.service import AuthService, UserService
from knowledge_hub.modules.identity.store import PostgresIdentityStore
from knowledge_hub.modules.identity.verification_ports import (
    ActivationTokens,
    IdentityEmail,
    ResetCodes,
)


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

    async def find_user_by_email(self, email: object) -> Never:
        _unconfigured()

    async def find_role_by_id(self, raw_id: object) -> Never:
        _unconfigured()

    async def enabled_roles_by_codes(self, codes: object) -> Never:
        _unconfigured()

    async def list_enabled_roles(self) -> Never:
        _unconfigured()

    async def query_users(self, query: UserQuery) -> Never:
        _unconfigured()

    async def save_user(self, user: UserRecord) -> Never:
        _unconfigured()

    async def save_role(self, role: RoleRecord) -> Never:
        _unconfigured()

    async def delete_user_links(self, raw_id: object) -> Never:
        _unconfigured()

    async def count_role_links(self, raw_id: object) -> Never:
        _unconfigured()

    async def remove_role(self, role: RoleRecord) -> Never:
        _unconfigured()

    async def count_authored_documents(self, raw_id: object) -> Never:
        _unconfigured()

    async def sum_authored_document_metrics(self, raw_id: object) -> Never:
        _unconfigured()


class UnconfiguredPermissionStore:
    @staticmethod
    def _unconfigured() -> Never:
        raise RuntimeError("Permission store is not configured for the injected document store")

    async def list_enabled_permissions(self) -> Never:
        self._unconfigured()

    async def find_permission_by_id(self, raw_id: object) -> Never:
        self._unconfigured()

    async def find_permission_by_code(self, code: object) -> Never:
        self._unconfigured()

    async def list_enabled_children(self, raw_parent_id: object) -> Never:
        self._unconfigured()

    async def save_new_permission(self, values: NewPermissionValues) -> Never:
        self._unconfigured()

    async def save_permission(self, permission: PermissionRecord) -> Never:
        self._unconfigured()

    async def count_existing_children(self, raw_parent_id: object) -> Never:
        self._unconfigured()

    async def count_role_permission_links(self, raw_permission_id: object) -> Never:
        self._unconfigured()

    async def count_user_permission_links(self, raw_permission_id: object) -> Never:
        self._unconfigured()

    async def query_permissions(self, query: PermissionQuery) -> Never:
        self._unconfigured()

    async def find_role_by_id(self, raw_role_id: object) -> Never:
        self._unconfigured()

    async def find_enabled_permissions_by_ids(self, raw_ids: object) -> Never:
        self._unconfigured()

    async def get_role_permission_ids(self, raw_role_id: object) -> Never:
        self._unconfigured()

    async def delete_role_permission_links(self, raw_role_id: object) -> Never:
        self._unconfigured()

    async def save_role_permission_link(self, values: NewRolePermissionValues) -> Never:
        self._unconfigured()

    async def get_user_direct_permission_ids(self, raw_user_id: object) -> Never:
        self._unconfigured()

    async def delete_user_permission_links(self, raw_user_id: object) -> Never:
        self._unconfigured()

    async def save_user_permission_link(self, values: NewUserPermissionValues) -> Never:
        self._unconfigured()

    async def direct_permission_codes(self, raw_user_id: object) -> Never:
        self._unconfigured()

    async def role_permission_codes(self, raw_user_id: object) -> Never:
        self._unconfigured()

    async def enabled_role_codes(self, raw_user_id: object) -> Never:
        self._unconfigured()


@asynccontextmanager
async def verification_resources(
    config: Settings, redis_store: RedisStore | None, mailer: Mailer | None
) -> AsyncIterator[tuple[IdentityEmail, ActivationTokens, ResetCodes]]:
    async with AsyncExitStack() as resources:
        if redis_store is None:
            redis_client = RedisClient(build_redis_config(config))
            resources.push_async_callback(redis_client.close)
            redis_store = redis_client
        if mailer is None:
            smtp_client = SmtpMailer(build_smtp_config(config))
            resources.push_async_callback(smtp_client.close)
            mailer = smtp_client
        yield (
            EmailService(mailer=mailer, public_url=config.app_public_url),
            EmailActivationService(redis=redis_store, entropy=secrets.token_bytes),
            PasswordResetService(redis=redis_store),
        )


def build_identity_services(
    *,
    documents: DocumentStore,
    store: IdentityStore | None,
    permission_store: PermissionStore | None,
    config: Settings,
    ids: IdGenerator,
    clock: Clock,
    email: IdentityEmail,
    activation: ActivationTokens,
    reset_codes: ResetCodes,
) -> IdentityServices:
    if store is None:
        store = (
            PostgresIdentityStore(documents.postgres)
            if isinstance(documents, PostgresMongoDocumentStore)
            else UnconfiguredIdentityStore()
        )
    if permission_store is None:
        permission_store = (
            PostgresPermissionStore(documents.postgres)
            if isinstance(documents, PostgresMongoDocumentStore)
            else UnconfiguredPermissionStore()
        )
    permissions = PermissionService(store=permission_store, ids=ids)
    tokens = JsonWebTokenCodec(secret=config.jwt_secret.get_secret_value(), clock=clock)
    users = UserService(
        store=store, passwords=BcryptPasswordCodec(), ids=ids, clock=clock, permissions=permissions
    )
    return IdentityServices(
        auth=AuthService(
            users=users,
            tokens=tokens,
            access_expires=config.jwt_access_expires,
            refresh_expires=config.jwt_refresh_expires,
            email=email,
            activation=activation,
            reset_codes=reset_codes,
            require_email_verification=config.require_email_verification == "true",
            random=random.random,
        ),
        tokens=tokens,
        users=users,
        roles=RoleService(store=store, ids=ids),
        permissions=permissions,
    )
