"""岗位档案表：建档、状态、软删除（DDL 见 docs/DOMAIN-MODEL.md）。

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-11 23:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("company_enc", sa.LargeBinary(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False, server_default="text"),
        sa.Column("status", sa.Text(), nullable=False, server_default="todo"),
        sa.Column("jd_text_enc", sa.LargeBinary(), nullable=True),
        sa.Column("jd_parsed", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("source IN ('image','text')", name="ck_job_profiles_source"),
        sa.CheckConstraint(
            "status IN ('todo','applied','interviewing')", name="ck_job_profiles_status"
        ),
        sa.CheckConstraint("json_valid(jd_parsed)", name="ck_job_profiles_jd_parsed"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_job_profiles_user_active",
        "job_profiles",
        ["user_id"],
        sqlite_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_job_profiles_user_active", table_name="job_profiles")
    op.drop_table("job_profiles")
