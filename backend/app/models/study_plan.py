"""学习计划：一份按天排布的题单。

DDL 以 `docs/DOMAIN-MODEL.md` 的 `study_plans` / `study_plan_days` 为准。两点是有意的：

- **计划是窗口，不是任务队列。** 一个人同时只有一份 `active` 计划；日期过了旧计划就
  收成 `done`，下一次生成从头排 7 天。这样「今天该练什么」永远只有一个答案。
- **题单存题号，不复制题干。** 题库文案更新后，计划里看到的也是新文案；题目下架时计划
  不会因此消失。首版用 JSON 列，超过 3 份计划再拆关联表（DOMAIN-MODEL §10）。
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
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import new_id, utcnow

_ROW_CREATED_AT = text("(datetime('now'))")


class StudyPlan(Base):
    __tablename__ = "study_plans"
    __table_args__ = (
        CheckConstraint("status IN ('active','done')", name="ck_study_plan_status"),
        # 「这个人当前的那份计划」是每次打开工作台都要查的
        Index("ix_study_plan_user_status", "user_id", "status"),
        # 一个人同时只能有一份 active 计划，否则「今天练哪份」取决于查询顺序（I22）
        Index(
            "ux_study_plan_active",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'active'"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


class StudyPlanDay(Base):
    """计划里的一天。今天的「今日任务」也是一行——它只是不在 7 天窗口里。"""

    __tablename__ = "study_plan_days"
    __table_args__ = (
        CheckConstraint("json_valid(question_ids)", name="ck_plan_day_questions"),
        CheckConstraint("done IN (0,1)", name="ck_plan_day_done"),
        # 同一天只能有一行：定时任务跑第二遍也不会多出一份今日任务
        UniqueConstraint("plan_id", "day_date", name="ux_plan_day_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    plan_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("study_plans.id", ondelete="CASCADE"), nullable=False
    )
    day_date: Mapped[str] = mapped_column(String(10), nullable=False)  # 应用时区的 YYYY-MM-DD
    question_ids: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    done: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


__all__ = ["StudyPlan", "StudyPlanDay"]
