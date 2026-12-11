"""岗位档案：公司名与 JD 原文加密，状态是轻量投递看板。

DDL 以 `docs/DOMAIN-MODEL.md` 的 `job_profiles` 为准。上限与软删除复用档案类资源的
同一套写法：计数子查询嵌进 INSERT，删除只是 `deleted_at` 置值。
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import new_id, utcnow

_ROW_CREATED_AT = text("(datetime('now'))")


class JobProfile(Base):
    __tablename__ = "job_profiles"
    __table_args__ = (
        CheckConstraint("source IN ('image','text')", name="ck_job_profiles_source"),
        CheckConstraint(
            "status IN ('todo','applied','interviewing')", name="ck_job_profiles_status"
        ),
        CheckConstraint("json_valid(jd_parsed)", name="ck_job_profiles_jd_parsed"),
        Index(
            "ix_job_profiles_user_active",
            "user_id",
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # 公司名：出站默认换成 [公司_1]，落库必须密文（AGENTS 铁律 3）
    company_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="text", server_default="text")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="todo", server_default="todo")
    # JD 原文：编辑与重新解析要用，但不外发整段，落库加密
    jd_text_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # 只放职责/要求/关键词；公司名单独进 company_enc，正文里出现时替换为 [公司]
    jd_parsed: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


__all__ = ["JobProfile"]
