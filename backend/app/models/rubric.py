"""评分口径的表结构。

`rubric_versions` 可以改状态（draft → active → retired），`rubric_anchors` 只许 INSERT。
两条约束都不靠调用方自觉：锚点的 update/delete 由 `services/rubric.py` 的 ORM 事件拒绝，
「同时只有一个 active 版本」由部分唯一索引在数据库层保证。
"""

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class RubricVersion(Base):
    __tablename__ = "rubric_versions"

    version: Mapped[str] = mapped_column(String, primary_key=True)  # 'v1'
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, nullable=False, server_default="active")
    # 与 DDL 一致存 TEXT（datetime('now')）：这一列只用来排序，不做时区转换
    created_at: Mapped[str] = mapped_column(
        String, nullable=False, server_default=text("(datetime('now'))")
    )

    __table_args__ = (
        CheckConstraint("status IN ('draft','active','retired')", name="ck_rubric_version_status"),
        # 同时只能有一个生效版本，否则「用哪把尺子」取决于查询顺序
        Index(
            "ux_rubric_version_active",
            "status",
            unique=True,
            sqlite_where=text("status = 'active'"),
        ),
    )


class RubricAnchor(Base):
    __tablename__ = "rubric_anchors"

    version: Mapped[str] = mapped_column(
        ForeignKey("rubric_versions.version", ondelete="CASCADE"), primary_key=True
    )
    dimension: Mapped[str] = mapped_column(String, primary_key=True)
    score: Mapped[int] = mapped_column(Integer, primary_key=True)
    anchor: Mapped[str] = mapped_column(Text, nullable=False)  # 这一档的行为描述

    __table_args__ = (
        CheckConstraint(
            "dimension IN ('project_depth','technical','communication')",
            name="ck_rubric_anchor_dimension",
        ),
        CheckConstraint("score BETWEEN 1 AND 5", name="ck_rubric_anchor_score"),
    )
