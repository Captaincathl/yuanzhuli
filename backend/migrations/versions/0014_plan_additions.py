"""复盘转计划：study_plan_additions

DDL 以 `docs/DOMAIN-MODEL.md` §6 为准。这张表只回答一件事：**这份复盘加过了没有**。
重复点击靠 `UNIQUE(user_id, session_id)` 挡在库里，而不是靠比对题号——用户中途把某道
题标成「会」，选题结果一变，按题号推断就会以为没加过、又追加一批。

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-12 22:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "study_plan_additions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("plan_day_id", sa.String(length=36), nullable=False),
        sa.Column("question_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.CheckConstraint("json_valid(question_ids)", name="ck_plan_addition_questions"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_day_id"], ["study_plan_days.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        # 一份复盘只能加一次（I24）
        sa.UniqueConstraint("user_id", "session_id", name="ux_plan_addition_report"),
    )


def downgrade() -> None:
    op.drop_table("study_plan_additions")
