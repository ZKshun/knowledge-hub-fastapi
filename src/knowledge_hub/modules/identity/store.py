# Save/reload/diff behavior adapted from TypeORM 0.3.27 EntityPersistExecutor
# and SubjectChangedColumnsComputer; JSON parameter conversion follows pg 8.22.0
# prepareValue. Modified 2026-12-02. See THIRD_PARTY_NOTICES.md and the fixed
# TypeORM/node-postgres license sources recorded there.

import math
from dataclasses import fields as dataclass_fields
from dataclasses import replace
from datetime import datetime
from typing import TypeVar, cast

from sqlalchemy import (
    BigInteger,
    Boolean,
    Integer,
    SmallInteger,
    Text,
    and_,
    column,
    delete,
    func,
    insert,
    literal,
    literal_column,
    or_,
    select,
    table,
    true,
    update,
)
from sqlalchemy import cast as sql_cast
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.dml import Insert, ReturningInsert, ReturningUpdate, Update
from sqlalchemy.sql.elements import Cast, ColumnElement

from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json, number_text
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.core.security import js_truthy
from knowledge_hub.core.text import javascript_trim, node_utf8_string
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.identity.models import (
    NewLinkValues,
    NewUserValues,
    RoleRecord,
    UserQuery,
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

    async def find_user_by_email(self, email: object) -> UserRecord | None:
        conditions: tuple[ColumnElement[bool], ...] = (UserRow.deleted.is_(False),)
        if email is not None and email is not UNDEFINED:
            conditions += (UserRow.email == _pg_parameter(email),)
        row = await self._one(UserRow, conditions=conditions)
        return user_record(row) if row is not None else None

    async def find_role_by_id(self, raw_id: object) -> RoleRecord | None:
        row = await self._one(RoleRow, ((RoleRow.id, raw_id),))
        return role_record(row) if row is not None else None

    async def enabled_roles_by_codes(self, codes: object) -> list[RoleRecord]:
        if not isinstance(codes, list | str):
            raise TypeError("parameterValue.value is not iterable")
        query = select(RoleRow).where(
            RoleRow.role_code.in_([_pg_parameter(code) for code in codes]), RoleRow.status == 1
        )
        async with self.postgres.sessions() as session:
            return [role_record(row) for row in await session.scalars(query)]

    async def list_enabled_roles(self) -> list[RoleRecord]:
        async with self.postgres.sessions() as session:
            return [
                role_record(row)
                for row in await session.scalars(
                    select(RoleRow).where(RoleRow.status == 1).order_by(RoleRow.role_name.asc())
                )
            ]

    async def query_users(self, query: UserQuery) -> tuple[list[UserRecord], int]:
        page = 1 if query.page is None or query.page is UNDEFINED else query.page
        size = 20 if query.page_size is None or query.page_size is UNDEFINED else query.page_size
        predicates: list[ColumnElement[bool]] = [UserRow.deleted.is_(False)]
        keyword = _keyword(query.keyword)
        if keyword:
            pattern = node_utf8_string("%" + keyword + "%")
            predicates.append(
                or_(
                    UserRow.username.ilike(pattern),
                    UserRow.real_name.ilike(pattern),
                    UserRow.email.ilike(pattern),
                )
            )
        if query.status is not UNDEFINED:
            predicates.append(UserRow.status == _smallint(query.status))
        skip = (javascript_number(page) - 1) * javascript_number(size)
        take = javascript_number(size)
        if math.isnan(skip):
            raise ValueError(
                'Provided "skip" value is not a number. Please provide a numeric value.'
            )
        if math.isnan(take):
            raise ValueError(
                'Provided "take" value is not a number. Please provide a numeric value.'
            )
        joined = js_truthy(query.role_code)
        if joined and (js_truthy(skip) or js_truthy(take)):
            # Fixed TypeORM's JOIN pagination resolves u.created_at as a property,
            # which does not exist (the property is createdAt). Preserve its error.
            raise TypeError("Cannot read properties of undefined (reading 'databaseName')")
        selection = select(UserRow).where(*predicates)
        count_query = select(func.count()).select_from(UserRow).where(*predicates)
        if joined:
            selection = selection.join(UserRoleRow, UserRoleRow.user_id == UserRow.id).join(
                RoleRow,
                and_(
                    RoleRow.id == UserRoleRow.role_id,
                    RoleRow.role_code == _pg_parameter(query.role_code),
                ),
            )
            count_query = (
                select(func.count(func.distinct(UserRow.id)))
                .select_from(UserRow)
                .join(UserRoleRow, UserRoleRow.user_id == UserRow.id)
                .join(
                    RoleRow,
                    and_(
                        RoleRow.id == UserRoleRow.role_id,
                        RoleRow.role_code == _pg_parameter(query.role_code),
                    ),
                )
                .where(*predicates)
            )
        selection = selection.order_by(UserRow.created_at.desc())
        if not joined:
            selection = selection.limit(literal_column(number_text(take))).offset(
                literal_column(number_text(skip))
            )
        async with self.postgres.sessions() as session:
            rows = list((await session.scalars(selection)).unique())
            if len(rows) == take or not rows and skip > 0:
                total = int((await session.scalar(count_query)) or 0)
            else:
                total = len(rows) + int(max(skip, 0))
            return [user_record(row) for row in rows], total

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
            for key in (
                "username",
                "password",
                "email",
                "real_name",
                "avatar",
                "email_verified",
                "status",
            )
            if (value := getattr(values, key)) is not UNDEFINED
        }
        if loaded is not None:
            changes = {
                key: value
                for key, value in fields.items()
                if not _same(value, getattr(loaded, key))
            }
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
                        UserRow.email_verified,
                        UserRow.status,
                        UserRow.created_at,
                        UserRow.updated_at,
                        UserRow.deleted,
                    )
                )
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def save_user(self, user: UserRecord) -> UserRecord:
        query: ReturningInsert[datetime] | ReturningUpdate[datetime]
        loaded = await self._one(UserRow, ((UserRow.id, user.id),))
        values = {
            field.name: getattr(user, field.name)
            for field in dataclass_fields(user)
            if field.name != "id" and getattr(user, field.name) is not UNDEFINED
        }
        if loaded is not None:
            current = user_record(loaded)
            values = {
                key: value
                for key, value in values.items()
                if not _same(value, getattr(current, key))
            }
            if not values:
                return user
            if "updated_at" not in values:
                values["updated_at"] = func.current_timestamp()
            query = (
                update(UserRow)
                .where(UserRow.id == _identifier(user.id))
                .values(**_text_values(values))
                .returning(UserRow.updated_at)
            )
        else:
            query = (
                insert(UserRow)
                .values(id=_identifier(user.id), **_text_values(values))
                .returning(UserRow.updated_at)
            )
        async with self.postgres.sessions() as session:
            try:
                result = await session.scalar(query)
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise
        return replace(user, updated_at=node_date(result)) if result is not None else user

    async def save_role(self, role: RoleRecord) -> RoleRecord:
        query: Insert | Update
        loaded = await self._one(RoleRow, ((RoleRow.id, role.id),))
        values = {
            key: getattr(role, key)
            for key in ("role_name", "role_code", "description", "status")
            if getattr(role, key) is not UNDEFINED
        }
        if loaded is not None:
            values = {
                key: value
                for key, value in values.items()
                if not _same(value, getattr(loaded, key))
            }
            if not values:
                return role
            query = (
                update(RoleRow)
                .where(RoleRow.id == _identifier(role.id))
                .values(**_text_values(values))
            )
        else:
            query = insert(RoleRow).values(id=_identifier(role.id), **_text_values(values))
        async with self.postgres.sessions() as session:
            try:
                await session.execute(query)
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise
        return role

    async def delete_user_links(self, raw_id: object) -> None:
        # Repository.delete({userId:null/undefined}) emits IS NULL, unlike findOne.
        predicate = (
            UserRoleRow.user_id.is_(None)
            if raw_id is None or raw_id is UNDEFINED
            else UserRoleRow.user_id == _identifier(raw_id)
        )
        async with self.postgres.sessions() as session:
            await session.execute(delete(UserRoleRow).where(predicate))
            await session.commit()

    async def count_role_links(self, raw_id: object) -> int:
        query = select(func.count()).select_from(UserRoleRow)
        if raw_id is not None and raw_id is not UNDEFINED:
            bound = select(_identifier(raw_id).label("role_id")).subquery("identity_parameter")
            query = (
                select(func.count(UserRoleRow.id))
                .select_from(bound.outerjoin(UserRoleRow, UserRoleRow.role_id == bound.c.role_id))
                .group_by(bound.c.role_id)
            )
        async with self.postgres.sessions() as session:
            return int((await session.scalar(query)) or 0)

    async def remove_role(self, role: RoleRecord) -> None:
        await self._one(RoleRow, ((RoleRow.id, role.id),))
        async with self.postgres.sessions() as session:
            try:
                await session.execute(delete(RoleRow).where(RoleRow.id == _identifier(role.id)))
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def count_authored_documents(self, raw_id: object) -> int:
        query = select(func.count()).select_from(_DOCUMENTS).where(_DOCUMENTS.c.deleted.is_(False))
        if raw_id is not None and raw_id is not UNDEFINED:
            bound = select(_identifier(raw_id).label("author_id")).subquery("identity_parameter")
            query = (
                select(func.count(_DOCUMENTS.c.id))
                .select_from(
                    bound.outerjoin(
                        _DOCUMENTS,
                        and_(
                            _DOCUMENTS.c.author_id == bound.c.author_id,
                            _DOCUMENTS.c.deleted.is_(False),
                        ),
                    )
                )
                .group_by(bound.c.author_id)
            )
        async with self.postgres.sessions() as session:
            return int((await session.scalar(query)) or 0)

    async def sum_authored_document_metrics(self, raw_id: object) -> dict[str, object] | None:
        bound = select(_identifier(raw_id).label("author_id")).subquery("identity_parameter")
        query = (
            select(
                *[
                    func.coalesce(func.sum(_DOCUMENTS.c[column_name]), 0).label(alias)
                    for column_name, alias in (
                        ("view_count", "viewCount"),
                        ("like_count", "likeCount"),
                        ("comment_count", "commentCount"),
                    )
                ]
            )
            .select_from(
                bound.outerjoin(
                    _DOCUMENTS,
                    and_(
                        _DOCUMENTS.c.author_id == bound.c.author_id, _DOCUMENTS.c.deleted.is_(False)
                    ),
                )
            )
            .group_by(bound.c.author_id)
        )
        async with self.postgres.sessions() as session:
            row = (await session.execute(query)).mappings().first()
            return {key: str(value) for key, value in row.items()} if row is not None else None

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
        if key
        in {
            "username",
            "password",
            "email",
            "real_name",
            "avatar",
            "role_name",
            "role_code",
            "description",
        }
        else _smallint(value)
        if key in {"status", "email_verified"}
        else node_date(value).replace(tzinfo=None)
        if isinstance(value, datetime)
        else value
        for key, value in values.items()
    }


def _smallint(value: object) -> Cast[int]:
    return sql_cast(literal(_pg_parameter(value), type_=Text()), SmallInteger())


def _keyword(value: object) -> str:
    if value is None or value is UNDEFINED:
        return ""
    if not isinstance(value, str):
        raise TypeError("query.keyword?.trim is not a function")
    return javascript_trim(value)


def _same(left: object, right: object) -> bool:
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    if isinstance(left, int | float) and isinstance(right, int | float):
        return left == right
    return type(left) is type(right) and left == right


_DOCUMENTS = table(
    "kh_document",
    column("id", BigInteger),
    column("author_id", BigInteger),
    column("deleted", Boolean),
    column("view_count", Integer),
    column("like_count", Integer),
    column("comment_count", Integer),
)
