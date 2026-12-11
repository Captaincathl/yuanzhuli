"""认证路由。契约见 `.scratch/mvp/spec.md` 的 API 要点：

POST /api/auth/code     签发验证码（开发环境回显 debug_code）
POST /api/auth/verify   验证码换 access + refresh
POST /api/auth/refresh  轮换刷新令牌
POST /api/auth/logout   作废当前设备的轮换链
GET  /api/auth/me       当前用户（受保护路由的样板）
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_serializer

from ..config import settings
from ..services.auth import (
    TokenPair,
    hash_ip,
    logout,
    refresh_token_pair,
    request_login_code,
    verify_login_code,
)
from ..services.email import EmailSender, get_email_sender
from .deps import CurrentUser, DbSession

router = APIRouter(prefix="/auth", tags=["认证"])


class EmailIn(BaseModel):
    email: EmailStr


class VerifyIn(EmailIn):
    code: str = Field(pattern=r"^\d{6}$")
    device_label: str | None = Field(default=None, max_length=80)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=256)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    plan: str
    created_at: datetime

    @field_serializer("created_at")
    def _serialize_created_at(self, value: datetime) -> str:
        # 库里是朴素 UTC，出站必须带时区，否则前端会按本地时间解释，差 8 小时。
        return value.replace(tzinfo=UTC).isoformat()


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class CodeSentOut(BaseModel):
    sent: bool = True
    expires_in_seconds: int
    resend_after_seconds: int
    # 只在开发环境（debug + log 发信）出现：方便不接邮件服务也能跑通整条链路
    debug_code: str | None = None


def _token_out(pair: TokenPair) -> TokenOut:
    return TokenOut(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        expires_in=pair.expires_in,
        user=UserOut.model_validate(pair.user),
    )


def _client_ip_hash(request: Request) -> str | None:
    if request.client is None:
        return None
    return hash_ip(request.client.host)


@router.post("/code", response_model=CodeSentOut)
def send_login_code(
    payload: EmailIn,
    db: DbSession,
    sender: Annotated[EmailSender, Depends(get_email_sender)],
) -> CodeSentOut:
    code = request_login_code(db, payload.email, sender)
    return CodeSentOut(
        expires_in_seconds=settings.login_code_ttl_minutes * 60,
        resend_after_seconds=settings.login_code_resend_seconds,
        debug_code=code if settings.debug and settings.email_backend == "log" else None,
    )


@router.post("/verify", response_model=TokenOut)
def verify(
    payload: VerifyIn,
    request: Request,
    db: DbSession,
) -> TokenOut:
    pair = verify_login_code(
        db,
        payload.email,
        payload.code,
        device_label=payload.device_label,
        ip_hash=_client_ip_hash(request),
    )
    return _token_out(pair)


@router.post("/refresh", response_model=TokenOut)
def refresh(payload: RefreshIn, db: DbSession) -> TokenOut:
    return _token_out(refresh_token_pair(db, payload.refresh_token))


@router.post("/logout", status_code=204)
def sign_out(payload: RefreshIn, db: DbSession) -> Response:
    logout(db, payload.refresh_token)
    return Response(status_code=204)


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
