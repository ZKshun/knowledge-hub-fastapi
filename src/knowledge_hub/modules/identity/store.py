# Save/reload/diff behavior adapted from TypeORM 0.3.27 EntityPersistExecutor
# and SubjectChangedColumnsComputer; JSON parameter conversion follows pg 8.22.0
# prepareValue. Modified 2026-12-02. See THIRD_PARTY_NOTICES.md and the fixed
# TypeORM/node-postgres license sources recorded there.

from datetime import datetime
from typing import TypeVar, cast

from sqlalchemy import BigInteger, Text, and_, func, insert, literal, select, true, update
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import Cast, ColumnElement

from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json, number_text
from knowledge_hub.core.text import node_utf8_string
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.identity.models import (
    NewLinkValues,
    NewUserValues,
    RoleRecord,
    UserRecord,
    UserRoleRecord,
)
from knowledge_hub.modules.identity.storage_models import (
    RoleRow,
    UserRoleRow,
    UserRow,
    link_record,
    node_date,
    role_record,
    user_record,
)

RowType = TypeVar("RowType", UserRow, RoleRow, UserRoleRow)


class PostgresIdentityStore:
    def __init__(self, postgres: PostgresDatabase) -> None:
        self.postgres = postgres

    async def _one(
        self,
        model: type[RowType],
        identifiers: tuple[tuple[InstrumentedAttribute[int], object], ...] = (),
        conditions: tuple[ColumnElement[bool], ...] = (),
    ) -> RowType | None:
        # TypeORM findOne skips null/undefined predicates. Other BIGINT values
        # must be parsed even when a generic plan finds no matching row.
        identifiers = tuple(
            (column, value)
            for column, value in identifiers
            if value is not None and value is not UNDEFINED
        )
        async with self.postgres.sessions() as session:
            if not identifiers:
                row = await session.scalar(select(model).where(*conditions).limit(1))
                return row
            anchor = select(
                *[
                    _identifier(value).label(f"id_{index}")
                    for index, (_, value) in enumerate(identifiers)
                ]
            ).subquery("identity_parameter")
            predicates = [
                column == anchor.c[f"id_{index}"] for index, (column, _) in enumerate(identifiers)
            ]
            query = (
                select(model, *anchor.c)
                .select_from(anchor.outerjoin(model, and_(*predicates, *conditions)))
                .limit(1)
            )
            result = (await session.execute(query)).first()
            return cast(RowType | None, result[0]) if result is not None else None

    async def find_user_by_username(self, username: object) -> UserRecord | None:
        conditions: tuple[ColumnElement[bool], ...] = (UserRow.deleted.is_(False),)
        if username is not None and username is not UNDEFINED:
            conditions += (UserRow.username == _pg_parameter(username),)
        row = await self._one(UserRow, conditions=conditions)
        return user_record(row) if row is not None else None

    async def find_user_by_id(self, raw_id: object) -> UserRecord | None:
        row = await self._one(UserRow, ((UserRow.id, raw_id),), (UserRow.deleted.is_(False),))
        return user_record(row) if row is not None else None

    async def role_codes(self, user_id: object) -> list[str]:
        anchor = select(_identifier(user_id).label("user_id")).subquery("identity_parameter")
        roles = UserRoleRow.__table__.join(RoleRow, RoleRow.id == UserRoleRow.role_id)
        query = select(RoleRow.role_code, anchor.c.user_id).select_from(
            anchor.outerjoin(
                roles, and_(UserRoleRow.user_id == anchor.c.user_id, RoleRow.status == 1)
            )
        )
        async with self.postgres.sessions() as session:
            return [row[0] for row in await session.execute(query) if row[0] is not None]

    async def find_role_by_code(self, code: object) -> RoleRecord | None:
        conditions = (
            () if code is None or code is UNDEFINED else (RoleRow.role_code == _pg_parameter(code),)
        )
        row = await self._one(RoleRow, conditions=conditions)
        return role_record(row) if row is not None else None

    async def find_user_role(self, user_id: object, role_id: object) -> UserRoleRecord | None:
        row = await self._one(
            UserRoleRow, ((UserRoleRow.user_id, user_id), (UserRoleRow.role_id, role_id))
        )
        return link_record(row) if row is not None else None

    async def user_ids_by_role_code(self, code: object) -> list[str]:
        query = (
            select(UserRow.id)
            .select_from(UserRoleRow)
            .join(RoleRow, RoleRow.id == UserRoleRow.role_id)
            .join(UserRow, UserRow.id == UserRoleRow.user_id)
            .where(
                RoleRow.role_code == _pg_parameter(code),
                UserRow.deleted.is_(False),
                UserRow.status == 1,
            )
        )
        async with self.postgres.sessions() as session:
            return [str(value) for value in await session.scalars(query)]

    async def save_new_user(self, values: NewUserValues) -> None:
        loaded = await self._one(UserRow, ((UserRow.id, values.id),))
        fields = {
            key: value
            for key in ("username", "password", "email", "real_name", "status")
            if (value := getattr(values, key)) is not UNDEFINED
        }
        if loaded is not None:
            changes = {key: value for key, value in fields.items() if value != getattr(loaded, key)}
            if changes:
                changes["updated_at"] = func.current_timestamp()
                await self._update_user(values.id, changes)
            return
        async with self.postgres.sessions() as session:
            try:
                await session.execute(
                    insert(UserRow)
                    .values(id=_identifier(values.id), **_text_values(fields))
                    .returning(
                        UserRow.status, UserRow.created_at, UserRow.updated_at, UserRow.deleted
                    )
                )
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def save_new_link(self, values: NewLinkValues) -> None:
        loaded = await self._one(UserRoleRow, ((UserRoleRow.id, values.id),))
        fields = {"user_id": values.user_id, "role_id": values.role_id}
        if loaded is not None:
            fields = {
                key: value for key, value in fields.items() if value != str(getattr(loaded, key))
            }
            if not fields:
                return
        bound_id = _identifier(values.id)
        bound_fields = {key: _identifier(value) for key, value in fields.items()}
        async with self.postgres.sessions() as session:
            try:
                if loaded is None:
                    await session.execute(
                        insert(UserRoleRow)
                        .values(id=bound_id, **bound_fields)
                        .returning(UserRoleRow.created_at)
                    )
                else:
                    mutation = (
                        update(UserRoleRow)
                        .where(UserRoleRow.id == bound_id)
                        .values(**bound_fields)
                        .cte("identity_link_update")
                    )
                    await session.execute(
                        select(bound_id, *bound_fields.values()).add_cte(mutation)
                    )
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def touch_last_login(self, raw_id: object, now: datetime) -> None:
        if (
            raw_id is None
            or raw_id is UNDEFINED
            or raw_id == ""
            or isinstance(raw_id, list | dict)
            and not raw_id
        ):
            raise ValueError("Empty criteria(s) are not allowed for the update method.")
        await self._update_user(
            raw_id,
            {
                "last_login_at": node_date(now).replace(tzinfo=None),
                "updated_at": func.current_timestamp(),
            },
        )

    async def _update_user(self, raw_id: object, fields: dict[str, object]) -> None:
        bound_id = _identifier(raw_id)
        predicate = true() if isinstance(raw_id, bool) else UserRow.id == bound_id
        mutation = (
            update(UserRow)
            .where(predicate)
            .values(**_text_values(fields))
            .returning(UserRow.updated_at)
            .cte("identity_user_update")
        )
        # TypeORM update(false) has no criteria. Do not parse false as BIGINT.
        query = select(literal(1) if isinstance(raw_id, bool) else bound_id).add_cte(mutation)
        async with self.postgres.sessions() as session:
            try:
                await session.execute(query)
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise


def _identifier(value: object) -> Cast[int]:
    return sql_cast(literal(_pg_parameter(value), type_=Text()), BigInteger())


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


def _text_values(values: dict[str, object]) -> dict[str, object]:
    return {
        key: _pg_parameter(value)
        if key in {"username", "password", "email", "real_name"}
        else value
        for key, value in values.items()
    }
