"""Original v9 permission DDL; no parent FK, cascade, or extra indexes."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from knowledge_hub.integrations.postgres.database import Base
from knowledge_hub.modules.identity.permission_models import PermissionRecord
from knowledge_hub.modules.identity.storage_models import node_date


class PermissionRow(Base):
    __tablename__ = "kh_permission"
    __table_args__ = (
        UniqueConstraint("permission_code", name="kh_permission_permission_code_key"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    parent_id: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    permission_name: Mapped[str] = mapped_column(String(50))
    permission_code: Mapped[str] = mapped_column(String(100))
    permission_type: Mapped[int] = mapped_column(SmallInteger)
    menu_url: Mapped[str | None] = mapped_column(String(200))
    api_url: Mapped[str | None] = mapped_column(String(500))
    method: Mapped[str | None] = mapped_column(String(10))
    icon: Mapped[str | None] = mapped_column(String(50))
    sort: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    status: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    deleted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class RolePermissionRow(Base):
    __tablename__ = "kh_role_permission"
    __table_args__ = (
        UniqueConstraint(
            "role_id", "permission_id", name="kh_role_permission_role_id_permission_id_key"
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    role_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_role.id", name="kh_role_permission_role_id_fkey")
    )
    permission_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_permission.id", name="kh_role_permission_permission_id_fkey")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )


class UserPermissionRow(Base):
    __tablename__ = "kh_user_permission"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "permission_id", name="kh_user_permission_user_id_permission_id_key"
        ),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_user.id", name="kh_user_permission_user_id_fkey")
    )
    permission_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_permission.id", name="kh_user_permission_permission_id_fkey")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )


def permission_record(row: PermissionRow) -> PermissionRecord:
    return PermissionRecord(
        id=str(row.id),
        parent_id=str(row.parent_id),
        permission_name=row.permission_name,
        permission_code=row.permission_code,
        permission_type=row.permission_type,
        menu_url=row.menu_url,
        api_url=row.api_url,
        method=row.method,
        icon=row.icon,
        sort=row.sort,
        status=row.status,
        created_at=node_date(row.created_at),
        updated_at=node_date(row.updated_at),
        deleted=row.deleted,
    )
