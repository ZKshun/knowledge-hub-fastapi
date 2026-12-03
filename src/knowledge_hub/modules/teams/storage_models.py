from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from knowledge_hub.integrations.postgres.database import Base
from knowledge_hub.modules.teams.models import TeamMemberRecord, TeamRecord


class TeamRow(Base):
    __tablename__ = "kh_team"
    __table_args__ = (Index("idx_kh_team_parent_id", "parent_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    team_name: Mapped[str] = mapped_column(String(100))
    team_code: Mapped[str | None] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(String(500))
    leader_id: Mapped[int | None] = mapped_column(BigInteger)
    parent_id: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    sort: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    status: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )
    deleted: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class TeamMemberRow(Base):
    __tablename__ = "kh_team_member"
    __table_args__ = (
        UniqueConstraint("team_id", "user_id", name="kh_team_member_team_id_user_id_key"),
        Index("idx_kh_team_member_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    team_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_team.id", name="kh_team_member_team_id_fkey")
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("kh_user.id", name="kh_team_member_user_id_fkey")
    )
    member_role: Mapped[str] = mapped_column(String(20), server_default=text("'member'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=False), server_default=text("now()")
    )


def node_date(value: datetime) -> datetime:
    value = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return value.replace(microsecond=value.microsecond // 1000 * 1000)


def team_record(row: TeamRow) -> TeamRecord:
    return TeamRecord(
        id=str(row.id),
        team_name=row.team_name,
        team_code=row.team_code,
        description=row.description,
        leader_id=str(row.leader_id) if row.leader_id is not None else None,
        parent_id=str(row.parent_id),
        sort=row.sort,
        status=row.status,
        created_at=node_date(row.created_at),
        updated_at=node_date(row.updated_at),
        deleted=row.deleted,
    )


def member_record(row: TeamMemberRow) -> TeamMemberRecord:
    return TeamMemberRecord(
        id=str(row.id),
        team_id=str(row.team_id),
        user_id=str(row.user_id),
        member_role=row.member_role,
        created_at=node_date(row.created_at),
    )
