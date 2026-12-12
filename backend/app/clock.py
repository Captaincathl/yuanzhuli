"""时间与「一天」的边界。

库里的时间一律是朴素 UTC；但产品语义里的「今天」是用户看到的日期。两者不能混着用，
所以切天的逻辑只放在这里一处——今日进度、每日三题、额度重置都要用它，各写一份迟早
会差一天。

应用时区来自 `settings.app_timezone`（默认 Asia/Shanghai），而不是请求头或浏览器时区：
服务端只认一个时区，「今天」才有唯一定义。
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .config import settings


def utcnow() -> datetime:
    """朴素 UTC，与 `models.base.utcnow` 同一个约定。"""
    return datetime.now(UTC).replace(tzinfo=None)


def zone() -> ZoneInfo:
    return ZoneInfo(settings.app_timezone)


def local_today(now: datetime | None = None) -> date:
    """应用时区下的今天。入参是朴素 UTC。"""
    moment = (now or utcnow()).replace(tzinfo=UTC)
    return moment.astimezone(zone()).date()


def local_day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """某个朴素 UTC 时刻所属本地日的 [起, 止)，仍以朴素 UTC 返回，便于直接和库里的值比。"""
    return local_day_bounds_of(local_today(now))


def local_day_bounds_of(day: date) -> tuple[datetime, datetime]:
    """已知本地日期时取那一天的 [起, 止)。

    「今天的计划」「明天的题单」都是先有日期再有区间；让它们也走这里，切天规则就只
    有 `zone()` 一处。
    """
    start_local = datetime.combine(day, time.min, tzinfo=zone())
    end_local = start_local + timedelta(days=1)
    return (
        start_local.astimezone(UTC).replace(tzinfo=None),
        end_local.astimezone(UTC).replace(tzinfo=None),
    )
