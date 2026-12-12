"""每日免费额度：按上海本地日期计数，开场扣一次。

扣减写成一条 SQLite UPSERT：`INSERT … ON CONFLICT DO UPDATE … WHERE used < limit`。
判定与自增在同一条语句里，并发开场不会同时看到「还剩一个名额」。
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError

LOCAL_TZ = ZoneInfo("Asia/Shanghai")


class QuotaExhausted(AppError):
    status_code = 429
    code = "quota_exhausted"

    def __init__(self, limit: int, resets_at: str, retry_after_seconds: int) -> None:
        super().__init__(
            f"今天的 {limit} 场免费面试已经用完，明天 00:00 重置",
            extra={
                "limit": limit,
                "resets_at": resets_at,
                "retry_after_seconds": retry_after_seconds,
            },
        )


def local_now(now: datetime | None = None) -> datetime:
    moment = now or datetime.now(UTC)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(LOCAL_TZ)


def day_key(now: datetime | None = None) -> str:
    return local_now(now).date().isoformat()


def resets_at(now: datetime | None = None) -> str:
    local = local_now(now)
    tomorrow = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return tomorrow.isoformat()


def seconds_until_reset(now: datetime | None = None) -> int:
    local = local_now(now)
    tomorrow = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(int((tomorrow - local).total_seconds()), 0)


def charge_interview(
    db: Session,
    user_id: str,
    *,
    limit: int | None = None,
    now: datetime | None = None,
) -> None:
    """扣一次额度；已用完则抛 429。调用方要在同一事务里建会话，失败一起回滚。"""
    daily_limit = settings.free_daily_interviews if limit is None else limit
    statement = text(
        """
        INSERT INTO quota_days (user_id, day_date, interviews_used, questions_used)
        VALUES (:user_id, :day, 1, 0)
        ON CONFLICT(user_id, day_date) DO UPDATE
        SET interviews_used = quota_days.interviews_used + 1
        WHERE quota_days.interviews_used < :limit
        """
    )
    result = db.execute(
        statement,
        {"user_id": user_id, "day": day_key(now), "limit": daily_limit},
    )
    if result.rowcount == 0:
        raise QuotaExhausted(
            daily_limit,
            resets_at(now),
            seconds_until_reset(now),
        )


def remaining_interviews(
    db: Session,
    user_id: str,
    *,
    limit: int | None = None,
    now: datetime | None = None,
) -> int:
    daily_limit = settings.free_daily_interviews if limit is None else limit
    used = db.execute(
        text("SELECT interviews_used FROM quota_days WHERE user_id = :user_id AND day_date = :day"),
        {"user_id": user_id, "day": day_key(now)},
    ).scalar_one_or_none()
    return max(daily_limit - int(used or 0), 0)


def quota_snapshot(
    db: Session,
    user_id: str,
    *,
    limit: int | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    daily_limit = settings.free_daily_interviews if limit is None else limit
    remaining = remaining_interviews(db, user_id, limit=daily_limit, now=now)
    return {
        "limit": daily_limit,
        "remaining": remaining,
        "resets_at": resets_at(now),
    }
