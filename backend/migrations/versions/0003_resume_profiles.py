"""简历档案表：建档、软删除、每人至多一份默认（DDL 见 docs/DOMAIN-MODEL.md）。

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11 21:20:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "resume_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=True),
        sa.Column("is_default", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("raw_text_enc", sa.LargeBinary(), nullable=True),
        sa.Column("parsed", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("is_default IN (0,1)", name="ck_resume_profiles_is_default"),
        sa.CheckConstraint("json_valid(parsed)", name="ck_resume_profiles_parsed"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    # 每人至多一份默认简历；软删除的那份自动退出索引
    op.create_index(
        "ux_resume_default",
        "resume_profiles",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("is_default = 1 AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ux_resume_default", table_name="resume_profiles")
    op.drop_table("resume_profiles")
