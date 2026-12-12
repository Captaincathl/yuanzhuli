"""题库与练习记录。

DDL 以 `docs/DOMAIN-MODEL.md` 的 `questions` / `practice_records` 为准：
题目全局共享、人工校对；练习记录归属到人，只记「会 / 不会」与时间。

两点是产品承诺，不只是实现细节：
- **要点不是答案。** `reference_points` 是「该答到什么」的清单，不是一段可背诵的范文。
- **先答后看。** 要点不进列表接口，只能单独取；前端写错也漏不出去。
"""

from datetime import datetime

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


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        CheckConstraint(
            "direction IN ('backend','frontend','fullstack','general')",
            name="ck_questions_direction",
        ),
        CheckConstraint("kind IN ('bagu','scenario')", name="ck_questions_kind"),
        CheckConstraint("difficulty BETWEEN 1 AND 3", name="ck_questions_difficulty"),
        CheckConstraint("json_valid(reference_points)", name="ck_questions_reference_points"),
        CheckConstraint("active IN (0,1)", name="ck_questions_active"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # 稳定 slug，便于复盘时引用
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    difficulty: Mapped[int] = mapped_column(Integer, nullable=False, default=2, server_default="2")
    stem: Mapped[str] = mapped_column(Text, nullable=False)
    # 要点清单，不是标准答案；出站与列表都不带它（见 services/practice.py）
    reference_points: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    active: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


class PracticeRecord(Base):
    __tablename__ = "practice_records"
    __table_args__ = (
        CheckConstraint("result IN ('known','unknown')", name="ck_practice_result"),
        Index("ix_practice_user_time", "user_id", text("created_at DESC")),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    question_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("questions.id", ondelete="CASCADE"), nullable=False
    )
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


__all__ = ["PracticeRecord", "Question"]
