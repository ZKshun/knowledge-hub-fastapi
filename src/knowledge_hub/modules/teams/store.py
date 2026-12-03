# Team-only adaptation of TypeORM 0.3.27 save/diff/find options and pg 8.22.0
# prepareValue. Modified 2026-12-02; fixed SDK sources/licenses are recorded
# in THIRD_PARTY_NOTICES.md. No cross-repository private helper dependency.
import math
from dataclasses import fields, replace
from datetime import datetime
from typing import TypeVar, cast

from sqlalchemy import (
    BigInteger,
    Integer,
    SmallInteger,
    Text,
    and_,
    delete,
    func,
    insert,
    literal,
    literal_column,
    or_,
    select,
    update,
)
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.base import Executable
from sqlalchemy.sql.elements import Cast, ColumnElement

from knowledge_hub.core.js_values import js_string
from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json, number_text
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.core.text import javascript_trim, node_utf8_string
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.identity.storage_models import UserRow
from knowledge_hub.modules.teams.models import (
    TeamMemberRecord,
    TeamMemberView,
    TeamQuery,
    TeamRecord,
)
from knowledge_hub.modules.teams.storage_models import (
    TeamMemberRow,
    TeamRow,
    member_record,
    node_date,
    team_record,
)

Row = TypeVar("Row", TeamRow, TeamMemberRow)


class PostgresTeamStore:
    def __init__(self, postgres: PostgresDatabase) -> None:
        self.postgres = postgres

    async def _one(
        self,
        model: type[Row],
        identifiers: tuple[tuple[InstrumentedAttribute[int], object], ...],
        conditions: tuple[ColumnElement[bool], ...] = (),
    ) -> Row | None:
        identifiers = tuple(
            (column, value)
            for column, value in identifiers
            if value is not None and value is not UNDEFINED
        )
        async with self.postgres.sessions() as session:
            if not identifiers:
                return await session.scalar(select(model).where(*conditions).limit(1))
            anchor = select(
                *[_identifier(value).label(f"id_{i}") for i, (_, value) in enumerate(identifiers)]
            ).subquery("team_parameter")
            predicates = [
                column == anchor.c[f"id_{i}"] for i, (column, _) in enumerate(identifiers)
            ]
            query = (
                select(model, *anchor.c)
                .select_from(anchor.outerjoin(model, and_(*predicates, *conditions)))
                .limit(1)
            )
            row = (await session.execute(query)).first()
            return cast(Row | None, row[0]) if row is not None else None

    async def find_team_by_id(self, raw_id: object) -> TeamRecord | None:
        row = await self._one(TeamRow, ((TeamRow.id, raw_id),), (TeamRow.deleted.is_(False),))
        return team_record(row) if row is not None else None

    async def find_member(
        self, raw_team_id: object, raw_user_id: object
    ) -> TeamMemberRecord | None:
        row = await self._one(
            TeamMemberRow,
            ((TeamMemberRow.team_id, raw_team_id), (TeamMemberRow.user_id, raw_user_id)),
        )
        return member_record(row) if row is not None else None

    async def save_team(self, record: TeamRecord) -> TeamRecord:
        query: Executable
        loaded = await self._one(TeamRow, ((TeamRow.id, record.id),))
        values = _values(record)
        if loaded is not None:
            current = team_record(loaded)
            changes = {
                key: value
                for key, value in values.items()
                if not _same(value, getattr(current, key))
            }
            if not changes:
                return record
            if "updated_at" not in changes:
                changes["updated_at"] = func.current_timestamp()
            query = (
                update(TeamRow)
                .where(TeamRow.id == _identifier(record.id))
                .values(**_prepared(changes))
                .returning(TeamRow.updated_at)
            )
        else:
            query = (
                insert(TeamRow)
                .values(id=_identifier(record.id), **_prepared(values))
                .returning(
                    TeamRow.parent_id,
                    TeamRow.sort,
                    TeamRow.status,
                    TeamRow.created_at,
                    TeamRow.updated_at,
                    TeamRow.deleted,
                )
            )
        async with self.postgres.sessions() as session:
            try:
                result = (await session.execute(query)).mappings().first()
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise
        if result is None:
            return record
        generated = dict(result)
        for key in ("created_at", "updated_at"):
            if key in generated:
                generated[key] = node_date(generated[key])
        if "parent_id" in generated:
            generated["parent_id"] = str(generated["parent_id"])
        return replace(record, **generated)

    async def save_member(self, record: TeamMemberRecord) -> None:
        query: Executable
        loaded = await self._one(TeamMemberRow, ((TeamMemberRow.id, record.id),))
        values = _values(record)
        if loaded is not None:
            current = member_record(loaded)
            values = {
                key: value
                for key, value in values.items()
                if not _same(value, getattr(current, key))
            }
            if not values:
                return
            query = (
                update(TeamMemberRow)
                .where(TeamMemberRow.id == _identifier(record.id))
                .values(**_prepared(values))
            )
        else:
            query = (
                insert(TeamMemberRow)
                .values(id=_identifier(record.id), **_prepared(values))
                .returning(TeamMemberRow.member_role, TeamMemberRow.created_at)
            )
        async with self.postgres.sessions() as session:
            try:
                await session.execute(query)
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def count_undeleted_children(self, raw_parent_id: object) -> int:
        return await self._count(
            TeamRow, TeamRow.parent_id, raw_parent_id, (TeamRow.deleted.is_(False),)
        )

    async def count_team_members(self, raw_team_id: object) -> int:
        return await self._count(TeamMemberRow, TeamMemberRow.team_id, raw_team_id)

    async def _count(
        self,
        model: type[Row],
        column: InstrumentedAttribute[int],
        value: object,
        conditions: tuple[ColumnElement[bool], ...] = (),
    ) -> int:
        query = select(func.count()).select_from(model).where(*conditions)
        if value is not None and value is not UNDEFINED:
            bound = select(_identifier(value).label("identifier")).subquery("team_parameter")
            query = (
                select(func.count(model.id))
                .select_from(
                    bound.outerjoin(model, and_(column == bound.c.identifier, *conditions))
                )
                .group_by(bound.c.identifier)
            )
        async with self.postgres.sessions() as session:
            return int((await session.scalar(query)) or 0)

    async def delete_team_members(self, raw_team_id: object) -> None:
        async with self.postgres.sessions() as session:
            await session.execute(delete(TeamMemberRow).where(_delete_team(raw_team_id)))
            await session.commit()

    async def list_undeleted_user_ids(self, raw_user_ids: object) -> list[str]:
        values = _iterable(raw_user_ids)
        query = select(UserRow.id).where(
            UserRow.id.in_([_identifier(value) for value in values]), UserRow.deleted.is_(False)
        )
        async with self.postgres.sessions() as session:
            return [str(value) for value in await session.scalars(query)]

    async def remove_members(self, raw_team_id: object, raw_user_ids: object) -> None:
        values = _iterable(raw_user_ids)
        query = delete(TeamMemberRow).where(
            _delete_team(raw_team_id),
            TeamMemberRow.user_id.in_([_identifier(value) for value in values]),
        )
        async with self.postgres.sessions() as session:
            await session.execute(query)
            await session.commit()

    async def list_member_views(self, raw_team_id: object) -> list[TeamMemberView]:
        query = (
            select(
                TeamMemberRow.user_id,
                TeamMemberRow.member_role,
                UserRow.username,
                UserRow.real_name,
            )
            .join(UserRow, UserRow.id == TeamMemberRow.user_id)
            .where(TeamMemberRow.team_id == _identifier(raw_team_id), UserRow.deleted.is_(False))
        )
        async with self.postgres.sessions() as session:
            return [
                TeamMemberView(
                    user_id=str(row.user_id),
                    member_role=row.member_role,
                    username=row.username,
                    real_name=row.real_name,
                )
                for row in await session.execute(query)
            ]

    async def list_enabled_teams(self) -> list[TeamRecord]:
        query = (
            select(TeamRow)
            .where(TeamRow.deleted.is_(False), TeamRow.status == 1)
            .order_by(TeamRow.sort.asc(), TeamRow.created_at.asc())
        )
        async with self.postgres.sessions() as session:
            return [team_record(row) for row in await session.scalars(query)]

    async def query_teams(self, query: TeamQuery) -> tuple[list[TeamRecord], int]:
        predicates: list[ColumnElement[bool]] = [TeamRow.deleted.is_(False)]
        keyword = _keyword(query.keyword)
        if keyword:
            pattern = node_utf8_string("%" + keyword + "%")
            predicates.append(
                or_(TeamRow.team_name.ilike(pattern), TeamRow.team_code.ilike(pattern))
            )
        if query.status is not UNDEFINED:
            predicates.append(TeamRow.status == _smallint(query.status))
        skip, take = _pagination(query)
        selection = (
            select(TeamRow)
            .where(*predicates)
            .order_by(TeamRow.sort.asc(), TeamRow.created_at.desc())
        )
        selection = selection.offset(literal_column(number_text(skip))).limit(
            literal_column(number_text(take))
        )
        async with self.postgres.sessions() as session:
            rows = list(await session.scalars(selection))
            if len(rows) == take or not rows and skip > 0:
                total = int(
                    (
                        await session.scalar(
                            select(func.count()).select_from(TeamRow).where(*predicates)
                        )
                    )
                    or 0
                )
            else:
                total = len(rows) + int(max(skip, 0))
            return [team_record(row) for row in rows], total


def _values(record: TeamRecord | TeamMemberRecord) -> dict[str, object]:
    return {
        field.name: value
        for field in fields(record)
        if field.name != "id" and (value := getattr(record, field.name)) is not UNDEFINED
    }


def _prepared(values: dict[str, object]) -> dict[str, object]:
    return {key: _prepare_column(key, value) for key, value in values.items()}


def _prepare_column(key: str, value: object) -> object:
    if key in {"team_name", "team_code", "description", "member_role"}:
        return literal(_pg_parameter(value), type_=Text())
    if key in {"leader_id", "parent_id", "team_id", "user_id"}:
        return _identifier(value)
    if key == "status":
        return _smallint(value)
    if key == "sort":
        return sql_cast(literal(_pg_parameter(value), type_=Text()), Integer())
    if isinstance(value, datetime):
        return node_date(value).replace(tzinfo=None)
    return value


def _identifier(value: object) -> Cast[int]:
    return sql_cast(literal(_pg_parameter(value), type_=Text()), BigInteger())


def _smallint(value: object) -> Cast[int]:
    return sql_cast(literal(_pg_parameter(value), type_=Text()), SmallInteger())


def _pg_parameter(value: object) -> str | None:
    if value is None or value is UNDEFINED:
        return None
    if isinstance(value, str):
        return node_utf8_string(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return number_text(value)
    if isinstance(value, list):
        return "{" + ",".join(_array_element(item) for item in value) + "}"
    return node_utf8_string(encode_json(cast(JsonValue, value)).decode("utf-8"))


def _array_element(value: object) -> str:
    if value is None or value is UNDEFINED:
        return "NULL"
    converted = _pg_parameter(value)
    assert converted is not None
    if isinstance(value, list):
        return converted
    return '"' + converted.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _same(left: object, right: object) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    if isinstance(left, list | dict) or isinstance(right, list | dict):
        return left is right
    return type(left) is type(right) and left == right


def _iterable(value: object) -> list[object] | str:
    if not isinstance(value, list | str):
        raise TypeError("parameterValue.value is not iterable")
    return value


def _delete_team(value: object) -> ColumnElement[bool]:
    return (
        TeamMemberRow.team_id.is_(None)
        if value is None or value is UNDEFINED
        else TeamMemberRow.team_id == _identifier(value)
    )


def _keyword(value: object) -> str:
    if value is None or value is UNDEFINED:
        return ""
    if not isinstance(value, str):
        raise TypeError("query.keyword?.trim is not a function")
    return javascript_trim(value)


def _pagination(query: TeamQuery) -> tuple[float, float]:
    page = 1 if query.page is None or query.page is UNDEFINED else query.page
    size = 20 if query.page_size is None or query.page_size is UNDEFINED else query.page_size
    page_number = (
        javascript_number(js_string(page))
        if isinstance(page, list | dict)
        else javascript_number(page)
    )
    take = (
        javascript_number(js_string(size))
        if isinstance(size, list | dict)
        else javascript_number(size)
    )
    skip = (page_number - 1) * take
    if math.isnan(skip):
        raise ValueError('Provided "skip" value is not a number. Please provide a numeric value.')
    if math.isnan(take):
        raise ValueError('Provided "take" value is not a number. Please provide a numeric value.')
    return skip, take
