import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "kh_document_review",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("reviewer_id", sa.BigInteger()),
        sa.Column("reviewer_name", sa.String()),
        sa.Column("review_result", sa.SmallInteger()),
        sa.Column("review_comment", sa.String()),
        sa.Column("before_status", sa.SmallInteger(), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=False)),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=False),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("idx_kh_document_review_document_id", "kh_document_review", ["document_id"])
    op.create_index(
        "idx_kh_document_review_pending",
        "kh_document_review",
        ["review_result"],
        postgresql_where=sa.text("review_result IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("kh_document_review")
