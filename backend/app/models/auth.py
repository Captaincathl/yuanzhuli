"""认证域的四张表：users / login_codes / refresh_tokens / identities。

DDL 以 `docs/DOMAIN-MODEL.md` 为准，字段含义、约束与默认值不在这里重新发明。
`default=` 供 ORM 写入使用；`server_default=` 让裸 SQL 写入同样成立。
"""

from datetime import datetime

from sqlalchemy import (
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


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("status IN ('active','disabled')", name="ck_users_status"),
        CheckConstraint("plan IN ('free','pro')", name="ck_users_plan"),
        UniqueConstraint("email", name="uq_users_email"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active", server_default="active"
    )
    plan: Mapped[str] = mapped_column(
        String(16), nullable=False, default="free", server_default="free"
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )

    @property
    def is_active(self) -> bool:
        return self.status == "active"


class LoginCode(Base):
    """注册前就要签发，所以没有 user_id 外键，用 email 关联（见 DOMAIN-MODEL 第 8 节）。"""

    __tablename__ = "login_codes"
    __table_args__ = (
        CheckConstraint("purpose IN ('login','verify_email')", name="ck_login_codes_purpose"),
        # DDL 的 (email, created_at DESC)：取某邮箱最近一枚验证码只走索引
        Index("ix_login_codes_email", "email", text("created_at DESC")),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(
        String(16), nullable=False, default="login", server_default="login"
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
        # DDL 之外新增：access token 的 sid 校验按 family_id 找活跃令牌（ADR-0007）
        Index("ix_refresh_family", "family_id"),
        Index(
            "ix_refresh_user_active",
            "user_id",
            sqlite_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    family_id: Mapped[str] = mapped_column(String(36), nullable=False)
    device_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    ip_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    replaced_by: Mapped[str | None] = mapped_column(String(36), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )


class Identity(Base):
    """预留：GitHub / 微信登录。MVP 只建表，不写业务逻辑。"""

    __tablename__ = "identities"
    __table_args__ = (
        CheckConstraint("provider IN ('github','wechat','email')", name="ck_identities_provider"),
        UniqueConstraint("provider", "subject", name="uq_identities_provider_subject"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    subject: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, server_default=_ROW_CREATED_AT
    )
