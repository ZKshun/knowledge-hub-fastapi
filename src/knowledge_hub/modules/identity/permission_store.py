# Domain-local TypeORM 0.3.27 save/reload/diff and pg 8.22.0 prepareValue
# compatibility, adapted 2026-12-02; see THIRD_PARTY_NOTICES.md. The old
# identity store stays independent. Original v9 bindings are in the permission
# mapping and tests/fixtures/contracts/v9/permissions/original-001.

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
from sqlalchemy.sql.elements import Cast, ColumnElement

from knowledge_hub.core.json_values import UNDEFINED, JsonValue, encode_json, number_text
from knowledge_hub.core.numbers import javascript_number
from knowledge_hub.core.text import javascript_trim, node_utf8_string
from knowledge_hub.integrations.postgres.database import PostgresDatabase
from knowledge_hub.modules.identity.models import RoleRecord
from knowledge_hub.modules.identity.permission_models import (
    NewPermissionValues,
    NewRolePermissionValues,
    NewUserPermissionValues,
    PermissionQuery,
    PermissionRecord,
)
from knowledge_hub.modules.identity.permission_storage_models import (
    PermissionRow,
    RolePermissionRow,
    UserPermissionRow,
    permission_record,
)
from knowledge_hub.modules.identity.storage_models import (
    RoleRow,
    UserRoleRow,
    node_date,
    role_record,
)

RowType = TypeVar("RowType", bound=PermissionRow | RoleRow | RolePermissionRow | UserPermissionRow)


class PostgresPermissionStore:
    def __init__(self, postgres: PostgresDatabase) -> None:
        self.postgres = postgres

    async def _one(
        self,
        model: type[RowType],
        column: InstrumentedAttribute[int],
        value: object,
        conditions: tuple[ColumnElement[bool], ...] = (),
    ) -> RowType | None:
        async with self.postgres.sessions() as session:
            if value is None or value is UNDEFINED:
                return await session.scalar(select(model).where(*conditions).limit(1))
            anchor = select(_identifier(value).label("id")).subquery("permission_parameter")
            result = (
                await session.execute(
                    select(model, anchor.c.id)
                    .select_from(anchor.outerjoin(model, and_(column == anchor.c.id, *conditions)))
                    .limit(1)
                )
            ).first()
            return cast(RowType | None, result[0]) if result is not None else None

    async def _permissions(
        self, conditions: tuple[ColumnElement[bool], ...], *, children: bool = False
    ) -> list[PermissionRecord]:
        selection = select(PermissionRow).where(*conditions).order_by(PermissionRow.sort.asc())
        if not children:
            selection = selection.order_by(PermissionRow.created_at.asc())
        async with self.postgres.sessions() as session:
            return [permission_record(row) for row in await session.scalars(selection)]

    async def list_enabled_permissions(self) -> list[PermissionRecord]:
        return await self._permissions(
            (PermissionRow.deleted.is_(False), PermissionRow.status == 1)
        )

    async def find_permission_by_id(self, raw_id: object) -> PermissionRecord | None:
        row = await self._one(
            PermissionRow, PermissionRow.id, raw_id, (PermissionRow.deleted.is_(False),)
        )
        return permission_record(row) if row is not None else None

    async def find_permission_by_code(self, code: object) -> PermissionRecord | None:
        conditions: list[ColumnElement[bool]] = [PermissionRow.deleted.is_(False)]
        if code is not None and code is not UNDEFINED:
            conditions.append(PermissionRow.permission_code == _pg_parameter(code))
        async with self.postgres.sessions() as session:
            row = await session.scalar(select(PermissionRow).where(*conditions).limit(1))
            return permission_record(row) if row is not None else None

    async def list_enabled_children(self, raw_parent_id: object) -> list[PermissionRecord]:
        conditions: tuple[ColumnElement[bool], ...] = (
            PermissionRow.deleted.is_(False),
            PermissionRow.status == 1,
        )
        if raw_parent_id is not None and raw_parent_id is not UNDEFINED:
            conditions += (PermissionRow.parent_id == _identifier(raw_parent_id),)
        return await self._permissions(conditions, children=True)

    async def find_role_by_id(self, raw_role_id: object) -> RoleRecord | None:
        row = await self._one(RoleRow, RoleRow.id, raw_role_id)
        return role_record(row) if row is not None else None

    async def find_enabled_permissions_by_ids(self, raw_ids: object) -> list[PermissionRecord]:
        if not isinstance(raw_ids, list | str):
            raise TypeError("parameterValue.value is not iterable")
        async with self.postgres.sessions() as session:
            return [
                permission_record(row)
                for row in await session.scalars(
                    select(PermissionRow).where(
                        PermissionRow.id.in_([_identifier(v) for v in raw_ids]),
                        PermissionRow.deleted.is_(False),
                        PermissionRow.status == 1,
                    )
                )
            ]

    async def _count(
        self,
        model: type[RowType],
        column: InstrumentedAttribute[int],
        value: object,
        conditions: tuple[ColumnElement[bool], ...] = (),
    ) -> int:
        async with self.postgres.sessions() as session:
            if value is None or value is UNDEFINED:
                return int(
                    (
                        await session.scalar(
                            select(func.count()).select_from(model).where(*conditions)
                        )
                    )
                    or 0
                )
            anchor = select(_identifier(value).label("id")).subquery("permission_parameter")
            query = (
                select(func.count(model.id), anchor.c.id)
                .select_from(anchor.outerjoin(model, and_(column == anchor.c.id, *conditions)))
                .group_by(anchor.c.id)
            )
            return int((await session.execute(query)).one()[0])

    async def count_existing_children(self, raw_parent_id: object) -> int:
        return await self._count(
            PermissionRow,
            PermissionRow.parent_id,
            raw_parent_id,
            (PermissionRow.deleted.is_(False),),
        )

    async def count_role_permission_links(self, raw_permission_id: object) -> int:
        return await self._count(
            RolePermissionRow, RolePermissionRow.permission_id, raw_permission_id
        )

    async def count_user_permission_links(self, raw_permission_id: object) -> int:
        return await self._count(
            UserPermissionRow, UserPermissionRow.permission_id, raw_permission_id
        )

    async def _link_ids(
        self,
        model: type[RolePermissionRow] | type[UserPermissionRow],
        column: InstrumentedAttribute[int],
        value: object,
    ) -> list[str]:
        conditions = () if value is None or value is UNDEFINED else (column == _identifier(value),)
        async with self.postgres.sessions() as session:
            return [
                str(item)
                for item in await session.scalars(select(model.permission_id).where(*conditions))
            ]

    async def get_role_permission_ids(self, raw_role_id: object) -> list[str]:
        return await self._link_ids(RolePermissionRow, RolePermissionRow.role_id, raw_role_id)

    async def get_user_direct_permission_ids(self, raw_user_id: object) -> list[str]:
        return await self._link_ids(UserPermissionRow, UserPermissionRow.user_id, raw_user_id)

    async def _delete_links(
        self, model: type[RowType], column: InstrumentedAttribute[int], value: object
    ) -> None:
        bound = _identifier(value)
        predicate = column.is_(None) if value is None or value is UNDEFINED else column == bound
        mutation = delete(model).where(predicate).cte("permission_link_delete")
        async with self.postgres.sessions() as session:
            try:
                await session.execute(select(bound).add_cte(mutation))
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def delete_role_permission_links(self, raw_role_id: object) -> None:
        await self._delete_links(RolePermissionRow, RolePermissionRow.role_id, raw_role_id)

    async def delete_user_permission_links(self, raw_user_id: object) -> None:
        await self._delete_links(UserPermissionRow, UserPermissionRow.user_id, raw_user_id)

    async def _save_link(
        self,
        model: type[RolePermissionRow] | type[UserPermissionRow],
        values: NewRolePermissionValues | NewUserPermissionValues,
    ) -> None:
        loaded = await self._one(model, model.id, values.id)
        changes = {
            f.name: getattr(values, f.name)
            for f in fields(values)
            if f.name != "id" and getattr(values, f.name) is not UNDEFINED
        }
        if loaded is not None:
            changes = {
                key: value
                for key, value in changes.items()
                if not _same(value, str(getattr(loaded, key)))
            }
            if not changes:
                return
        bound_id = _identifier(values.id)
        bound = {key: _identifier(value) for key, value in changes.items()}
        async with self.postgres.sessions() as session:
            try:
                if loaded is None:
                    await session.execute(
                        insert(model).values(id=bound_id, **bound).returning(model.created_at)
                    )
                else:
                    mutation = (
                        update(model)
                        .where(model.id == bound_id)
                        .values(**bound)
                        .cte("permission_link_update")
                    )
                    await session.execute(select(bound_id, *bound.values()).add_cte(mutation))
                await session.commit()
            except BaseException:
                await session.invalidate()
                raise

    async def save_role_permission_link(self, values: NewRolePermissionValues) -> None:
        await self._save_link(RolePermissionRow, values)

    async def save_user_permission_link(self, values: NewUserPermissionValues) -> None:
        await self._save_link(UserPermissionRow, values)

    async def save_new_permission(self, values: NewPermissionValues) -> PermissionRecord:
        return await self._save_permission(values)

    async def save_permission(self, permission: PermissionRecord) -> PermissionRecord:
        return await self._save_permission(permission)

    async def _save_permission(self, values: NewPermissionValues) -> PermissionRecord:
        loaded = await self._one(PermissionRow, PermissionRow.id, values.id)
        changes = {
            f.name: getattr(values, f.name)
            for f in fields(values)
            if f.name != "id" and getattr(values, f.name) is not UNDEFINED
        }
        if loaded is not None:
            previous = permission_record(loaded)
            changes = {
                key: value
                for key, value in changes.items()
                if not _same(value, getattr(previous, key))
            }
            if not changes:
                return cast(PermissionRecord, values)
            if "updated_at" not in changes:
                changes["updated_at"] = func.current_timestamp()
        bound = _bound_values(changes)
        async with self.postgres.sessions() as session:
            try:
                if loaded is None:
                    result = (
                        await session.execute(
                            insert(PermissionRow)
                            .values(id=_identifier(values.id), **bound)
                            .returning(
                                PermissionRow.created_at,
                                PermissionRow.updated_at,
                                PermissionRow.deleted,
                                PermissionRow.parent_id,
                                PermissionRow.sort,
                                PermissionRow.status,
                            )
                        )
                    ).one()
                    output = PermissionRecord(
                        id=values.id,
                        parent_id=str(result[3]),
                        sort=result[4],
                        status=result[5],
                        permission_name=values.permission_name,
                        permission_code=values.permission_code,
                        permission_type=values.permission_type,
                        menu_url=values.menu_url,
                        api_url=values.api_url,
                        method=values.method,
                        icon=values.icon,
                        created_at=node_date(result[0]),
                        updated_at=node_date(result[1]),
                        deleted=result[2],
                    )
                else:
                    updated = (
                        await session.execute(
                            update(PermissionRow)
                            .where(PermissionRow.id == _identifier(values.id))
                            .values(**bound)
                            .returning(PermissionRow.updated_at)
                        )
                    ).one()
                    output = replace(
                        cast(PermissionRecord, values), updated_at=node_date(updated[0])
                    )
                await session.commit()
                return output
            except BaseException:
                await session.invalidate()
                raise

    async def query_permissions(self, query: PermissionQuery) -> tuple[list[PermissionRecord], int]:
        page = 1 if query.page is None or query.page is UNDEFINED else query.page
        size = 20 if query.page_size is None or query.page_size is UNDEFINED else query.page_size
        keyword = _keyword(query.keyword)
        predicates: list[ColumnElement[bool]] = [PermissionRow.deleted.is_(False)]
        if keyword:
            pattern = node_utf8_string("%" + keyword + "%")
            predicates.append(
                or_(
                    PermissionRow.permission_name.ilike(pattern),
                    PermissionRow.permission_code.ilike(pattern),
                )
            )
        skip, take = (
            (javascript_number(page) - 1) * javascript_number(size),
            javascript_number(size),
        )
        if math.isnan(skip):
            raise ValueError(
                'Provided "skip" value is not a number. Please provide a numeric value.'
            )
        if math.isnan(take):
            raise ValueError(
                'Provided "take" value is not a number. Please provide a numeric value.'
            )
        selection = (
            select(PermissionRow)
            .where(*predicates)
            .order_by(PermissionRow.sort.asc(), PermissionRow.created_at.asc())
            .limit(literal_column(number_text(take)))
            .offset(literal_column(number_text(skip)))
        )
        async with self.postgres.sessions() as session:
            rows = list(await session.scalars(selection))
            total = (
                int(
                    (
                        await session.scalar(
                            select(func.count()).select_from(PermissionRow).where(*predicates)
                        )
                    )
                    or 0
                )
                if len(rows) == take or not rows and skip > 0
                else len(rows) + int(max(skip, 0))
            )
            return [permission_record(row) for row in rows], total

    async def direct_permission_codes(self, raw_user_id: object) -> list[str]:
        anchor = select(_identifier(raw_user_id).label("id")).subquery("permission_parameter")
        joined = UserPermissionRow.__table__.join(
            PermissionRow, PermissionRow.id == UserPermissionRow.permission_id
        )
        query = select(PermissionRow.permission_code, anchor.c.id).select_from(
            anchor.outerjoin(
                joined,
                and_(
                    UserPermissionRow.user_id == anchor.c.id,
                    PermissionRow.status == 1,
                    PermissionRow.deleted.is_(False),
                ),
            )
        )
        async with self.postgres.sessions() as session:
            return [r[0] for r in await session.execute(query) if r[0] is not None]

    async def role_permission_codes(self, raw_user_id: object) -> list[str]:
        anchor = select(_identifier(raw_user_id).label("id")).subquery("permission_parameter")
        joined = UserRoleRow.__table__.join(
            RolePermissionRow, RolePermissionRow.role_id == UserRoleRow.role_id
        ).join(PermissionRow, PermissionRow.id == RolePermissionRow.permission_id)
        query = (
            select(PermissionRow.permission_code, anchor.c.id)
            .distinct()
            .select_from(
                anchor.outerjoin(
                    joined,
                    and_(
                        UserRoleRow.user_id == anchor.c.id,
                        PermissionRow.status == 1,
                        PermissionRow.deleted.is_(False),
                    ),
                )
            )
        )
        async with self.postgres.sessions() as session:
            return [r[0] for r in await session.execute(query) if r[0] is not None]

    async def enabled_role_codes(self, raw_user_id: object) -> list[str]:
        anchor = select(_identifier(raw_user_id).label("id")).subquery("permission_parameter")
        joined = UserRoleRow.__table__.join(RoleRow, RoleRow.id == UserRoleRow.role_id)
        query = select(RoleRow.role_code, anchor.c.id).select_from(
            anchor.outerjoin(joined, and_(UserRoleRow.user_id == anchor.c.id, RoleRow.status == 1))
        )
        async with self.postgres.sessions() as session:
            return [r[0] for r in await session.execute(query) if r[0] is not None]


def _bound_values(values: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in values.items():
        if key == "parent_id":
            result[key] = _identifier(value)
        elif key in {"permission_type", "status", "sort"}:
            result[key] = sql_cast(
                literal(_pg_parameter(value), type_=Text()),
                Integer() if key == "sort" else SmallInteger(),
            )
        elif key in {"permission_name", "permission_code", "menu_url", "api_url", "method", "icon"}:
            result[key] = _pg_parameter(value)
        elif isinstance(value, datetime):
            result[key] = node_date(value).replace(tzinfo=None)
        else:
            result[key] = value
    return result


def _identifier(value: object) -> Cast[int]:
    return sql_cast(literal(_pg_parameter(value), type_=Text()), BigInteger())


def _pg_parameter(value: object) -> str | None:
    if callable(value):
        raise TypeError("Cannot convert undefined or null to object")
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
