"""认证：邮箱验证码换令牌，刷新令牌落库并轮换。

规则来自 ADR-0005 与 `.scratch/mvp/issues/01-auth-token.md`：

- 验证码 6 位、5 分钟过期、一次性、连错 5 次作废、同邮箱 60 秒内只发一次；
- access token 是 JWT（30 分钟），但带 `sid` 指向 refresh token 的轮换链，
  登出时整条链作废，所以「当前设备立刻失效」不用等 30 分钟；
- refresh token 每次刷新都换新的；已被替换的旧令牌再次出现 = 判定窃取，
  整条链作废并强制重新登录。

时间一律由调用方注入（`now`），测试不需要 sleep 或改系统时钟。
"""

from __future__ import annotations

import hashlib
import hmac
import math
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError
from ..models import DeletedAccount, LoginCode, RefreshToken, User, new_id, utcnow
from .email import EmailSender


class AuthError(AppError):
    """认证失败的基类；HTTP 状态码与 code 由 API 层的统一处理器翻译。"""

    status_code: int = 401
    code: str = "auth_error"


class InvalidLoginCode(AuthError):
    code = "invalid_code"

    def __init__(self) -> None:
        super().__init__("验证码错误或已过期")


class MissingCredentials(AuthError):
    code = "unauthorized"

    def __init__(self) -> None:
        super().__init__("请先登录")


class LoginCodeThrottled(AuthError):
    status_code = 429
    code = "code_throttled"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(
            "验证码发送太频繁，请稍后再试",
            extra={"retry_after_seconds": retry_after_seconds},
        )
        self.retry_after_seconds = retry_after_seconds


class InvalidRefreshToken(AuthError):
    code = "invalid_refresh_token"

    def __init__(self) -> None:
        super().__init__("登录状态已失效，请重新登录")


class RefreshTokenReused(AuthError):
    code = "refresh_token_reused"

    def __init__(self) -> None:
        super().__init__("检测到令牌重复使用，已作废整条登录链，请重新登录")


class InvalidAccessToken(AuthError):
    code = "invalid_token"

    def __init__(self) -> None:
        super().__init__("登录凭证无效")


class SessionRevoked(AuthError):
    code = "session_revoked"

    def __init__(self) -> None:
        super().__init__("该设备已登出，请重新登录")


class AccountDisabled(AuthError):
    status_code = 403
    code = "account_disabled"

    def __init__(self) -> None:
        super().__init__("账号已被停用")


class AccountDeleted(AuthError):
    """删号后同一邮箱不能再登录；也不允许悄悄重开一个空账号（ADR-0009）。"""

    status_code = 403
    code = "account_deleted"

    def __init__(self) -> None:
        super().__init__("这个邮箱的账号已删除，无法再次登录或注册")


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    user: User


def normalize_email(email: str) -> str:
    return email.strip().lower()


def hash_ip(ip: str) -> str:
    """只留不可逆的 IP 指纹：排查设备异常时能分组，库泄露时还原不出地址。"""
    return _digest(f"ip:{ip}")


def _digest(value: str) -> str:
    """验证码只有 6 位，裸 sha256 可被穷举；用服务端密钥做 HMAC 加盐。"""
    return hmac.new(
        settings.jwt_secret.encode("utf-8"), value.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def email_fingerprint(email: str) -> str:
    """删号留下的唯一痕迹：不可逆的邮箱指纹，用来拒绝同一邮箱再次登录。

    密钥用 `MASTER_KEY`（缺失时退回 JWT 密钥）：JWT 密钥会轮换，一换指纹就全部
    对不上，被删的邮箱又能登录了；主密钥本来就和「数据能不能读」绑定，不会被单独轮换。
    """
    key = settings.master_key or settings.jwt_secret
    return hmac.new(
        key.encode("utf-8"),
        f"email:{normalize_email(email)}".encode(),
        hashlib.sha256,
    ).hexdigest()


def _ensure_not_deleted(db: Session, email: str) -> None:
    deleted = db.scalar(
        select(DeletedAccount.email_hash).where(
            DeletedAccount.email_hash == email_fingerprint(email)
        )
    )
    if deleted is not None:
        raise AccountDeleted()


def _timestamp(moment: datetime) -> int:
    return int(moment.replace(tzinfo=UTC).timestamp())


def _encode_access_token(user_id: str, family_id: str, now: datetime) -> tuple[str, int]:
    expires_in = settings.access_token_minutes * 60
    payload = {
        "sub": user_id,
        "sid": family_id,
        "typ": "access",
        "iat": _timestamp(now),
        "exp": _timestamp(now) + expires_in,
        "jti": new_id(),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_in


def _decode_access_token(token: str) -> dict[str, object]:
    try:
        return jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={
                # exp/iat 都不交给 PyJWT 对墙钟：认证服务的时间由调用方注入，
                # 过期判定在同一次请求里只做一遍。
                "verify_exp": False,
                "verify_iat": False,
                "require": ["exp", "iat", "sub", "sid", "typ"],
            },
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidAccessToken() from exc


def _issue_pair(
    db: Session,
    user: User,
    family_id: str,
    now: datetime,
    *,
    device_label: str | None = None,
    ip_hash: str | None = None,
) -> tuple[TokenPair, RefreshToken]:
    raw_refresh = secrets.token_urlsafe(48)
    row = RefreshToken(
        id=new_id(),
        user_id=user.id,
        token_hash=_digest(raw_refresh),
        family_id=family_id,
        device_label=device_label,
        ip_hash=ip_hash,
        expires_at=now + timedelta(days=settings.refresh_token_days),
        last_used_at=now,
        created_at=now,
    )
    db.add(row)
    db.flush()

    access_token, expires_in = _encode_access_token(user.id, family_id, now)
    return TokenPair(access_token, raw_refresh, expires_in, user), row


def _revoke_family(db: Session, family_id: str, now: datetime) -> None:
    rows = db.scalars(
        select(RefreshToken).where(
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
        )
    ).all()
    for row in rows:
        row.revoked_at = now


def request_login_code(
    db: Session,
    email: str,
    sender: EmailSender,
    *,
    now: datetime | None = None,
) -> str:
    """签发一枚验证码并交给发信端口；返回明文仅供调用方（开发环境回显）。"""
    email = normalize_email(email)
    now = now or utcnow()
    _ensure_not_deleted(db, email)

    last = db.scalar(
        select(LoginCode)
        .where(LoginCode.email == email)
        .order_by(LoginCode.created_at.desc(), LoginCode.id.desc())
        .limit(1)
    )
    if last is not None:
        elapsed = (now - last.created_at).total_seconds()
        if elapsed < settings.login_code_resend_seconds:
            raise LoginCodeThrottled(math.ceil(settings.login_code_resend_seconds - elapsed))

    code = "".join(secrets.choice("0123456789") for _ in range(6))
    db.add(
        LoginCode(
            id=new_id(),
            email=email,
            code_hash=_digest(code),
            purpose="login",
            expires_at=now + timedelta(minutes=settings.login_code_ttl_minutes),
            created_at=now,
        )
    )
    # 先发信再提交：发信失败就整体回滚，不留一枚用户永远收不到的验证码。
    sender.send_login_code(to=email, code=code, ttl_minutes=settings.login_code_ttl_minutes)
    db.commit()
    return code


def _latest_code(db: Session, email: str) -> LoginCode | None:
    return db.scalar(
        select(LoginCode)
        .where(LoginCode.email == email)
        .order_by(LoginCode.created_at.desc(), LoginCode.id.desc())
        .limit(1)
    )


def _find_or_create_user(db: Session, email: str, now: datetime) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        user.email_verified_at = user.email_verified_at or now
        user.last_login_at = now
        return user

    user = User(
        id=new_id(),
        email=email,
        email_verified_at=now,
        last_login_at=now,
        created_at=now,
    )
    try:
        # 嵌套事务：并发下邮箱唯一约束冲突时只回滚这次插入，不影响验证码消费。
        with db.begin_nested():
            db.add(user)
    except IntegrityError:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:  # pragma: no cover - 唯一约束冲突后必然能查回
            raise
        user.last_login_at = now
    return user


def verify_login_code(
    db: Session,
    email: str,
    code: str,
    *,
    now: datetime | None = None,
    device_label: str | None = None,
    ip_hash: str | None = None,
) -> TokenPair:
    email = normalize_email(email)
    now = now or utcnow()
    _ensure_not_deleted(db, email)

    row = _latest_code(db, email)
    if (
        row is None
        or row.consumed_at is not None
        or row.attempts >= settings.login_code_max_attempts
        or row.expires_at <= now
    ):
        raise InvalidLoginCode()

    if not hmac.compare_digest(_digest(code), row.code_hash):
        row.attempts += 1
        db.commit()
        raise InvalidLoginCode()

    row.consumed_at = now
    user = _find_or_create_user(db, email, now)
    if not user.is_active:
        db.commit()
        raise AccountDisabled()

    pair, _refresh_row = _issue_pair(
        db,
        user,
        family_id=new_id(),
        now=now,
        device_label=device_label,
        ip_hash=ip_hash,
    )
    db.commit()
    return pair


def refresh_token_pair(
    db: Session, refresh_token: str, *, now: datetime | None = None
) -> TokenPair:
    now = now or utcnow()
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _digest(refresh_token)))
    if row is None:
        raise InvalidRefreshToken()

    if row.replaced_by is not None:
        # 已被替换的令牌又出现了：不是手滑，是副本落到了别人手里。
        # 整条链作废，两边都必须重新登录。
        _revoke_family(db, row.family_id, now)
        db.commit()
        raise RefreshTokenReused()

    if row.revoked_at is not None or row.expires_at <= now:
        raise InvalidRefreshToken()

    user = db.get(User, row.user_id)
    if user is None:
        raise InvalidRefreshToken()
    if not user.is_active:
        raise AccountDisabled()

    pair, new_row = _issue_pair(
        db,
        user,
        family_id=row.family_id,
        now=now,
        device_label=row.device_label,
        ip_hash=row.ip_hash,
    )
    row.replaced_by = new_row.id
    row.revoked_at = now
    row.last_used_at = now
    db.commit()
    return pair


def logout(db: Session, refresh_token: str, *, now: datetime | None = None) -> None:
    """登出当前设备：作废这条轮换链。别的设备是别的 family，不受影响。"""
    now = now or utcnow()
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _digest(refresh_token)))
    if row is None:
        return
    _revoke_family(db, row.family_id, now)
    db.commit()


def resolve_access_token(db: Session, access_token: str, *, now: datetime | None = None) -> User:
    """校验 access token 并确认它所属的轮换链仍然有效。"""
    now = now or utcnow()
    claims = _decode_access_token(access_token)
    if claims.get("typ") != "access":
        raise InvalidAccessToken()
    if int(claims["exp"]) <= _timestamp(now):
        raise InvalidAccessToken()

    family_id = str(claims["sid"])
    active = db.scalar(
        select(RefreshToken.id)
        .where(
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
        .limit(1)
    )
    if active is None:
        raise SessionRevoked()

    user = db.get(User, str(claims["sub"]))
    if user is None:
        raise InvalidAccessToken()
    if not user.is_active:
        raise AccountDisabled()
    return user
