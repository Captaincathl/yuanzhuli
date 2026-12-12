"""面试会话、考核点、轮次与每日额度（DDL 见 docs/DOMAIN-MODEL.md）。

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12 10:05:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "interview_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("resume_snapshot", sa.JSON(), nullable=True),
        sa.Column("job_snapshot", sa.JSON(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default="ongoing"),
        sa.Column("round_budget", sa.Integer(), nullable=False),
        sa.Column("min_rounds", sa.Integer(), nullable=False),
        sa.Column("rounds_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scoring_version", sa.String(length=16), nullable=False),
        sa.Column("quota_charged", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("current_question", sa.Text(), nullable=True),
        sa.Column("current_point_idx", sa.Integer(), nullable=True),
        sa.Column("incomplete", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "started_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.Column(
            "last_activity_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("mode IN ('resume_job','job_only')", name="ck_session_mode"),
        sa.CheckConstraint(
            "status IN ('ongoing','finished','abandoned')", name="ck_session_status"
        ),
        sa.CheckConstraint("round_budget BETWEEN 6 AND 12", name="ck_session_budget"),
        sa.CheckConstraint("min_rounds BETWEEN 6 AND 12", name="ck_session_min"),
        sa.CheckConstraint("min_rounds <= round_budget", name="ck_session_min_budget"),
        sa.CheckConstraint("quota_charged IN (0,1)", name="ck_session_quota"),
        sa.CheckConstraint("incomplete IN (0,1)", name="ck_session_incomplete"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["scoring_version"], ["rubric_versions.version"]
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sessions_user_started", "interview_sessions", ["user_id", "started_at"])
    op.create_index("ix_sessions_status_expires", "interview_sessions", ["status", "expires_at"])

    op.create_table(
        "assessment_points",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("dimension", sa.Text(), nullable=False),
        sa.Column("target_layers", sa.Integer(), nullable=False),
        sa.Column("layers_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("evidence_state", sa.Text(), nullable=False, server_default="pending"),
        sa.CheckConstraint(
            "dimension IN ('project_depth','technical','communication')",
            name="ck_point_dimension",
        ),
        sa.CheckConstraint("target_layers BETWEEN 1 AND 3", name="ck_point_target"),
        sa.CheckConstraint("layers_used BETWEEN 0 AND 3", name="ck_point_layers"),
        sa.CheckConstraint("layers_used <= target_layers", name="ck_point_layers_target"),
        sa.CheckConstraint("evidence_state IN ('pending','resolved')", name="ck_point_evidence"),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ux_points_session_idx", "assessment_points", ["session_id", "idx"], unique=True
    )

    op.create_table(
        "turns",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("point_id", sa.String(length=36), nullable=True),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("quality", sa.Text(), nullable=True),
        sa.Column("dimension", sa.Text(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("structure_score", sa.Integer(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=True),
        sa.Column("insufficient", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hint_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.CheckConstraint(
            "quality IS NULL OR quality IN ('answered','too_short','unknown','off_topic')",
            name="ck_turn_quality",
        ),
        sa.CheckConstraint(
            "dimension IS NULL OR dimension IN ('project_depth','technical','communication')",
            name="ck_turn_dimension",
        ),
        sa.CheckConstraint("score IS NULL OR score BETWEEN 1 AND 5", name="ck_turn_score"),
        sa.CheckConstraint(
            "structure_score IS NULL OR structure_score BETWEEN 1 AND 5",
            name="ck_turn_structure",
        ),
        sa.CheckConstraint("insufficient IN (0,1)", name="ck_turn_insufficient"),
        sa.CheckConstraint("hint_used IN (0,1)", name="ck_turn_hint"),
        sa.CheckConstraint(
            "score IS NULL OR (insufficient = 0 AND evidence IS NOT NULL)",
            name="ck_turn_evidence",
        ),
        sa.ForeignKeyConstraint(["session_id"], ["interview_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["point_id"], ["assessment_points.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ux_turns_session_idx", "turns", ["session_id", "idx"], unique=True)

    op.create_table(
        "quota_days",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("day_date", sa.String(length=10), nullable=False),
        sa.Column("interviews_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("questions_used", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("interviews_used >= 0", name="ck_quota_interviews"),
        sa.CheckConstraint("questions_used >= 0", name="ck_quota_questions"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "day_date"),
    )


def downgrade() -> None:
    op.drop_table("quota_days")
    op.drop_index("ux_turns_session_idx", table_name="turns")
    op.drop_table("turns")
    op.drop_index("ux_points_session_idx", table_name="assessment_points")
    op.drop_table("assessment_points")
    op.drop_index("ix_sessions_status_expires", table_name="interview_sessions")
    op.drop_index("ix_sessions_user_started", table_name="interview_sessions")
    op.drop_table("interview_sessions")
