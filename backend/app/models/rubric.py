"""评分口径的表结构。

`rubric_versions` 可以改状态（draft → active → retired），`rubric_anchors` 只许 INSERT。
「只许 INSERT」由 `services/rubric.py` 挂 ORM 事件强制执行，不依赖调用方自觉。
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class RubricVersion(Base):
    __tablename__ = "rubric_versions"

    version: Mapped[str] = mapped_column(String, primary_key=True)  # 'v1'
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (
        CheckConstraint("status IN ('draft','active','retired')", name="ck_rubric_version_status"),
    )


class RubricAnchor(Base):
    __tablename__ = "rubric_anchors"

    version: Mapped[str] = mapped_column(
        ForeignKey("rubric_versions.version", ondelete="CASCADE"), primary_key=True
    )
    dimension: Mapped[str] = mapped_column(String, primary_key=True)
    score: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column("anchor", Text, nullable=False)  # 这一档的行为描述

    __table_args__ = (
        CheckConstraint(
            "dimension IN ('project_depth','technical','communication')",
            name="ck_rubric_anchor_dimension",
        ),
        CheckConstraint("score BETWEEN 1 AND 5", name="ck_rubric_anchor_score"),
    )
