"""题库与练习记录两表：questions / practice_records

DDL 以 `docs/DOMAIN-MODEL.md` §6 为准。题目全局共享、人工校对；练习记录归属到人，
只记「会 / 不会」与时间——它是流水，不是状态，所以同一道题可以反复记。

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-12 09:55:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "questions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("direction", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("difficulty", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("reference_points", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("active", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.CheckConstraint(
            "direction IN ('backend','frontend','fullstack','general')",
            name="ck_questions_direction",
        ),
        sa.CheckConstraint("kind IN ('bagu','scenario')", name="ck_questions_kind"),
        sa.CheckConstraint("difficulty BETWEEN 1 AND 3", name="ck_questions_difficulty"),
        sa.CheckConstraint("json_valid(reference_points)", name="ck_questions_reference_points"),
        sa.CheckConstraint("active IN (0,1)", name="ck_questions_active"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "practice_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("question_id", sa.String(length=36), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.CheckConstraint("result IN ('known','unknown')", name="ck_practice_result"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    # 今日进度与「最近练过什么」都按 (user, created_at desc) 取
    op.create_index(
        "ix_practice_user_time",
        "practice_records",
        ["user_id", sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_practice_user_time", table_name="practice_records")
    op.drop_table("practice_records")
    op.drop_table("questions")
