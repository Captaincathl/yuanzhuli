"""学习计划两表：study_plans / study_plan_days

DDL 以 `docs/DOMAIN-MODEL.md` §6 为准。一个人同时只有一份 active 计划；计划里的题只存
题号，题库文案更新后计划跟着更新。`UNIQUE(plan_id, day_date)` 是定时任务幂等的最后一道
闸：同一天跑第二遍会撞唯一约束，而不是多出一份今日任务。

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-12 20:40:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "study_plans",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="active"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.CheckConstraint("status IN ('active','done')", name="ck_study_plan_status"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_study_plan_user_status", "study_plans", ["user_id", "status"])
    # 一个人同时只能有一份 active 计划（I22）：否则「今天练哪份」取决于查询顺序
    op.create_index(
        "ux_study_plan_active",
        "study_plans",
        ["user_id"],
        unique=True,
        sqlite_where=sa.text("status = 'active'"),
    )

    op.create_table(
        "study_plan_days",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("plan_id", sa.String(length=36), nullable=False),
        sa.Column("day_date", sa.String(length=10), nullable=False),
        sa.Column("question_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("done", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("json_valid(question_ids)", name="ck_plan_day_questions"),
        sa.CheckConstraint("done IN (0,1)", name="ck_plan_day_done"),
        sa.ForeignKeyConstraint(["plan_id"], ["study_plans.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_id", "day_date", name="ux_plan_day_date"),
    )


def downgrade() -> None:
    op.drop_table("study_plan_days")
    op.drop_index("ux_study_plan_active", table_name="study_plans")
    op.drop_index("ix_study_plan_user_status", table_name="study_plans")
    op.drop_table("study_plans")
