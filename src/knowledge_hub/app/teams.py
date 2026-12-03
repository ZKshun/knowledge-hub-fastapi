"""Bind team operations to the document database or an explicit caller-owned store."""

from typing import Never

from knowledge_hub.core.ids import IdGenerator
from knowledge_hub.modules.documents.models import DocumentStore
from knowledge_hub.modules.documents.store import PostgresMongoDocumentStore
from knowledge_hub.modules.teams.models import TeamMemberRecord, TeamQuery, TeamRecord, TeamStore
from knowledge_hub.modules.teams.service import TeamService
from knowledge_hub.modules.teams.store import PostgresTeamStore


def _unconfigured() -> Never:
    raise RuntimeError("Team store is not configured for the injected document store")


class UnconfiguredTeamStore:
    async def find_team_by_id(self, raw_id: object) -> Never:
        _unconfigured()

    async def save_team(self, record: TeamRecord) -> Never:
        _unconfigured()

    async def count_undeleted_children(self, raw_parent_id: object) -> Never:
        _unconfigured()

    async def delete_team_members(self, raw_team_id: object) -> Never:
        _unconfigured()

    async def count_team_members(self, raw_team_id: object) -> Never:
        _unconfigured()

    async def query_teams(self, query: TeamQuery) -> Never:
        _unconfigured()

    async def list_enabled_teams(self) -> Never:
        _unconfigured()

    async def list_undeleted_user_ids(self, raw_user_ids: object) -> Never:
        _unconfigured()

    async def find_member(self, raw_team_id: object, raw_user_id: object) -> Never:
        _unconfigured()

    async def save_member(self, record: TeamMemberRecord) -> Never:
        _unconfigured()

    async def remove_members(self, raw_team_id: object, raw_user_ids: object) -> Never:
        _unconfigured()

    async def list_member_views(self, raw_team_id: object) -> Never:
        _unconfigured()


def build_team_service(
    *, documents: DocumentStore, store: TeamStore | None, ids: IdGenerator
) -> TeamService:
    if store is None:
        store = (
            PostgresTeamStore(documents.postgres)
            if isinstance(documents, PostgresMongoDocumentStore)
            else UnconfiguredTeamStore()
        )
    return TeamService(store=store, ids=ids)
