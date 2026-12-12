"""评分口径两表：rubric_versions / rubric_anchors

锚点是产品内容，发布后只读；改口径 = 新增一条版本，不改旧版本（ADR-0002、I15）。
「同时只有一个生效版本」用部分唯一索引兜住（I16），不靠应用层顺手退役。

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12 09:15:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rubric_versions",
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.CheckConstraint(
            "status IN ('draft','active','retired')", name="ck_rubric_version_status"
        ),
        sa.PrimaryKeyConstraint("version"),
    )
    # 同时只能有一个生效版本（I16）；裸 SQL 写库也绕不过这条
    op.create_index(
        "ux_rubric_version_active",
        "rubric_versions",
        ["status"],
        unique=True,
        sqlite_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "rubric_anchors",
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("dimension", sa.String(length=32), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("anchor", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "dimension IN ('project_depth','technical','communication')",
            name="ck_rubric_anchor_dimension",
        ),
        sa.CheckConstraint("score BETWEEN 1 AND 5", name="ck_rubric_anchor_score"),
        sa.ForeignKeyConstraint(["version"], ["rubric_versions.version"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("version", "dimension", "score"),
    )


def downgrade() -> None:
    op.drop_table("rubric_anchors")
    op.drop_index("ux_rubric_version_active", table_name="rubric_versions")
    op.drop_table("rubric_versions")
