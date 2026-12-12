"""学习计划：一份按天排布的题单。

DDL 以 `docs/DOMAIN-MODEL.md` 的 `study_plans` / `study_plan_days` /
`study_plan_additions` 为准。三点是有意的：

- **计划是窗口，不是任务队列。** 一个人同时只有一份 `active` 计划；日期过了旧计划就
  收成 `done`，下一次生成从头排 7 天。这样「今天该练什么」永远只有一个答案。
- **题单存题号，不复制题干。** 题库文案更新后，计划里看到的也是新文案；题目下架时计划
  不会因此消失。首版用 JSON 列，超过 3 份计划再拆关联表（DOMAIN-MODEL §10）。
- **「这份复盘加过了」是一条记录，不是一次推断。** 复盘转计划靠
  `study_plan_additions` 里的唯一约束保证只加一次；靠比对题号推断的话，用户中途把某道
  题标成「会」，选题结果一变，重复点击就又加一批。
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


class StudyPlanAddition(Base):
    """「这份复盘已经加进计划」的凭据。

    同一份复盘只加一次，靠 `UNIQUE(user_id, session_id)` 在库里兜住：两个标签页同时点
    按钮时，第二个插入被忽略，不会又追加一批题。记下 `plan_day_id` 是为了回答「加去
    哪天了」——题号本身在那一行的 `question_ids` 里。
    """

    __tablename__ = "study_plan_additions"
    __table_args__ = (
        CheckConstraint("json_valid(question_ids)", name="ck_plan_addition_questions"),
        # 一份复盘只能加一次（I24）：重复点击与并发点击都被这一条挡住
        UniqueConstraint("user_id", "session_id", name="ux_plan_addition_report"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[str] = mapped_column(String(36), nullable=False)
    plan_day_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("study_plan_days.id", ondelete="CASCADE"), nullable=False
    )
    question_ids: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list, server_default=text("'[]'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


__all__ = ["StudyPlan", "StudyPlanAddition", "StudyPlanDay"]
