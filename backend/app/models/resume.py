"""简历档案：结构化内容 + 软删除 + 每人至多一份默认。

DDL 以 `docs/DOMAIN-MODEL.md` 的 `resume_profiles` 为准；「至多一份默认」用部分唯一索引
兜住，不靠应用层自觉。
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
    LargeBinary,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from .base import new_id, utcnow

_ROW_CREATED_AT = text("(datetime('now'))")


class ResumeProfile(Base):
    __tablename__ = "resume_profiles"
    __table_args__ = (
        CheckConstraint("is_default IN (0,1)", name="ck_resume_profiles_is_default"),
        CheckConstraint("json_valid(parsed)", name="ck_resume_profiles_parsed"),
        Index(
            "ux_resume_default",
            "user_id",
            unique=True,
            sqlite_where=text("is_default = 1 AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    direction: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_default: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # 简历原文：落库前必须 AES-256-GCM 加密（AGENTS 铁律 3），本票不接原文解析
    raw_text_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    parsed: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict, server_default=text("'{}'")
    )
    # parsed 里的敏感值只留占位符；真实值加密放这里（AES-256-GCM，见 resume_content）
    secrets_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    # parsed 是从哪一版原文解析出来的（sha256）；手改过内容就置空，避免拿旧草稿冒充新原文
    parsed_text_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
