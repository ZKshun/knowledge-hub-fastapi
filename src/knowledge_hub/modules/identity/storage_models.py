from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from knowledge_hub.integrations.postgres.database import Base
from knowledge_hub.modules.identity.models import RoleRecord, UserRecord, UserRoleRecord


class UserRow(Base):
    __tablename__ = "kh_user"
    __table_args__ = (
        Index(
            "uk_kh_user_username", "username", unique=True, postgresql_where=text("deleted = false")
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[str] = mapped_column(String(50))
    password: Mapped[str] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(100))
    real_name: Mapped[str | None] = mapped_column(String(50))
    avatar: Mapped[str | None] = mapped_column(String(500))
    email_verified: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    status: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    deleted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class RoleRow(Base):
    __tablename__ = "kh_role"
    __table_args__ = (UniqueConstraint("role_code", name="kh_role_role_code_key"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    role_name: Mapped[str] = mapped_column(String(50))
    role_code: Mapped[str] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))


class UserRoleRow(Base):
    __tablename__ = "kh_user_role"
    __table_args__ = (
        UniqueConstraint("user_id", "role_id", name="kh_user_role_user_id_role_id_key"),
        Index("idx_kh_user_role_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_user.id", name="kh_user_role_user_id_fkey")
    )
    role_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_role.id", name="kh_user_role_role_id_fkey")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )


def node_date(value: datetime) -> datetime:
    value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def user_record(row: UserRow) -> UserRecord:
    return UserRecord(
        id=str(row.id),
        username=row.username,
        password=row.password,
        email=row.email,
        real_name=row.real_name,
        avatar=row.avatar,
        email_verified=row.email_verified,
        status=row.status,
        last_login_at=node_date(row.last_login_at) if row.last_login_at is not None else None,
        created_at=node_date(row.created_at),
        updated_at=node_date(row.updated_at),
        deleted=row.deleted,
    )


def role_record(row: RoleRow) -> RoleRecord:
    return RoleRecord(
        id=str(row.id),
        role_name=row.role_name,
        role_code=row.role_code,
        description=row.description,
        status=row.status,
    )


def link_record(row: UserRoleRow) -> UserRoleRecord:
    return UserRoleRecord(
        id=str(row.id),
        user_id=str(row.user_id),
        role_id=str(row.role_id),
        created_at=node_date(row.created_at),
    )
