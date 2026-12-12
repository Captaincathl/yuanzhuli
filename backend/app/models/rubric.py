"""评分口径的两张表：rubric_versions / rubric_anchors。

DDL 以 `docs/DOMAIN-MODEL.md` §6 为准，不在这里重新发明字段。三条约束都不靠调用方自觉：
- 锚点的 update/delete 由 `services/rubric.py` 的 ORM 事件拒绝（I15）；
- 「同时只有一个 active 版本」由部分唯一索引在数据库层保证（I16）；
- 重复档位由复合主键拦下。
"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import utcnow

_ROW_CREATED_AT = text("(datetime('now'))")


class RubricVersion(Base):
    __tablename__ = "rubric_versions"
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

    version: Mapped[str] = mapped_column(String(16), primary_key=True)  # 'v1'
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


class RubricAnchor(Base):
    __tablename__ = "rubric_anchors"
    __table_args__ = (
        CheckConstraint(
            "dimension IN ('project_depth','technical','communication')",
            name="ck_rubric_anchor_dimension",
        ),
        CheckConstraint("score BETWEEN 1 AND 5", name="ck_rubric_anchor_score"),
    )

    version: Mapped[str] = mapped_column(
        String(16), ForeignKey("rubric_versions.version", ondelete="CASCADE"), primary_key=True
    )
    dimension: Mapped[str] = mapped_column(String(32), primary_key=True)
    score: Mapped[int] = mapped_column(Integer, primary_key=True)
    anchor: Mapped[str] = mapped_column(Text, nullable=False)  # 这一档的行为描述
