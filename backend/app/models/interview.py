"""面试会话、考核点、轮次与每日额度。

会话存的是档案快照（JSON），与 resume_profiles / job_profiles 没有外键；档案删了报告
照样能看。`current_question` / `current_point_idx` 是「下一题」的唯一真相源，避免用
「最后一条 turn 有没有 answer」猜状态。
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import new_id, utcnow

_ROW_CREATED_AT = text("(datetime('now'))")


class InterviewSession(Base):
    __tablename__ = "interview_sessions"
    __table_args__ = (
        CheckConstraint("mode IN ('resume_job','job_only')", name="ck_session_mode"),
        CheckConstraint(
            "status IN ('ongoing','finished','abandoned')", name="ck_session_status"
        ),
        CheckConstraint("round_budget BETWEEN 6 AND 12", name="ck_session_budget"),
        CheckConstraint("min_rounds BETWEEN 6 AND 12", name="ck_session_min"),
        CheckConstraint("min_rounds <= round_budget", name="ck_session_min_budget"),
        CheckConstraint("quota_charged IN (0,1)", name="ck_session_quota"),
        CheckConstraint("incomplete IN (0,1)", name="ck_session_incomplete"),
        Index("ix_sessions_user_started", "user_id", "started_at"),
        Index("ix_sessions_status_expires", "status", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    resume_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    job_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="ongoing", server_default="ongoing"
    )
    round_budget: Mapped[int] = mapped_column(Integer, nullable=False)
    min_rounds: Mapped[int] = mapped_column(Integer, nullable=False)
    rounds_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    scoring_version: Mapped[str] = mapped_column(
        String(16), ForeignKey("rubric_versions.version"), nullable=False
    )
    quota_charged: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    current_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    current_point_idx: Mapped[int | None] = mapped_column(Integer, nullable=True)
    current_hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    hint_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    incomplete: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    started_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AssessmentPoint(Base):
    __tablename__ = "assessment_points"
    __table_args__ = (
        CheckConstraint(
            "dimension IN ('project_depth','technical','communication')",
            name="ck_point_dimension",
        ),
        CheckConstraint("target_layers BETWEEN 1 AND 3", name="ck_point_target"),
        CheckConstraint("layers_used BETWEEN 0 AND 3", name="ck_point_layers"),
        CheckConstraint("layers_used <= target_layers", name="ck_point_layers_target"),
        CheckConstraint("evidence_state IN ('pending','resolved')", name="ck_point_evidence"),
        Index("ux_points_session_idx", "session_id", "idx", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False
    )
    idx: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    dimension: Mapped[str] = mapped_column(Text, nullable=False)
    target_layers: Mapped[int] = mapped_column(Integer, nullable=False)
    layers_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    evidence_state: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending", server_default="pending"
    )


class Turn(Base):
    __tablename__ = "turns"
    __table_args__ = (
        CheckConstraint(
            "quality IS NULL OR quality IN "
            "('answered','too_short','unknown','off_topic','skipped')",
            name="ck_turn_quality",
        ),
        CheckConstraint(
            "dimension IS NULL OR dimension IN ('project_depth','technical','communication')",
            name="ck_turn_dimension",
        ),
        CheckConstraint("score IS NULL OR score BETWEEN 1 AND 5", name="ck_turn_score"),
        CheckConstraint(
            "structure_score IS NULL OR structure_score BETWEEN 1 AND 5",
            name="ck_turn_structure",
        ),
        CheckConstraint("insufficient IN (0,1)", name="ck_turn_insufficient"),
        CheckConstraint("hint_used IN (0,1)", name="ck_turn_hint"),
        CheckConstraint(
            "score IS NULL OR (insufficient = 0 AND evidence IS NOT NULL)",
            name="ck_turn_evidence",
        ),
        Index("ux_turns_session_idx", "session_id", "idx", unique=True),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("interview_sessions.id", ondelete="CASCADE"), nullable=False
    )
    point_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("assessment_points.id", ondelete="SET NULL"), nullable=True
    )
    idx: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    quality: Mapped[str | None] = mapped_column(Text, nullable=True)
    dimension: Mapped[str | None] = mapped_column(Text, nullable=True)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    structure_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evidence: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    insufficient: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    hint_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


class DebriefReport(Base):
    """复盘报告的缓存：报告从轮次重算一次就落库，回看不再花模型调用。

    `payload` 是报告的唯一形状（`app.services.debrief.to_payload`），`status` 只记叙述
    来源：`model` 表示人话已生成，`basic` 表示模型不可用时的基础结论，下次回看会重试。
    """

    __tablename__ = "debrief_reports"
    __table_args__ = (
        CheckConstraint("status IN ('basic','model')", name="ck_report_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("interview_sessions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    scoring_version: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="basic", server_default="basic"
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


class QuotaDay(Base):
    __tablename__ = "quota_days"
    __table_args__ = (
        CheckConstraint("interviews_used >= 0", name="ck_quota_interviews"),
        CheckConstraint("questions_used >= 0", name="ck_quota_questions"),
    )

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    day_date: Mapped[str] = mapped_column(String(10), primary_key=True)
    interviews_used: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    questions_used: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )


__all__ = ["AssessmentPoint", "DebriefReport", "InterviewSession", "QuotaDay", "Turn"]
