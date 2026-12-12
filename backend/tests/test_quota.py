"""每日额度：按本地日期扣减，并发也只放行 limit 次。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest

from app.config import settings
from app.models import User, new_id, utcnow
from app.services.quota import (
    QuotaExhausted,
    charge_interview,
    day_key,
    remaining_interviews,
)

NOW = datetime(2026, 12, 12, 2, 0, tzinfo=UTC)  # 上海时间 10:00


def _make_user(db, email: str = "quota@example.com") -> User:
    user = User(id=new_id(), email=email, email_verified_at=utcnow(), last_login_at=utcnow())
    db.add(user)
    db.commit()
    return user


def test_charge_stops_at_the_daily_limit(db) -> None:
    user = _make_user(db)

    charge_interview(db, user.id, now=NOW)
    charge_interview(db, user.id, now=NOW)
    assert remaining_interviews(db, user.id, now=NOW) == 0

    with pytest.raises(QuotaExhausted) as excinfo:
        charge_interview(db, user.id, now=NOW)

    assert excinfo.value.status_code == 429
    assert excinfo.value.code == "quota_exhausted"
    assert excinfo.value.extra["limit"] == settings.free_daily_interviews
    assert excinfo.value.extra["retry_after_seconds"] > 0


def test_quota_resets_on_the_next_local_day(db) -> None:
    user = _make_user(db)
    for _ in range(settings.free_daily_interviews):
        charge_interview(db, user.id, now=NOW)

    tomorrow = NOW + timedelta(days=1)
    assert day_key(NOW) != day_key(tomorrow)
    charge_interview(db, user.id, now=tomorrow)
    assert remaining_interviews(db, user.id, now=tomorrow) == settings.free_daily_interviews - 1


def test_concurrent_charges_cannot_exceed_the_limit(db) -> None:
    user = _make_user(db)
    attempts = 8
    barrier = Barrier(attempts)

    def worker() -> bool:
        from app.db import SessionLocal

        with SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                charge_interview(session, user.id, now=NOW)
                session.commit()
                return True
            except QuotaExhausted:
                session.rollback()
                return False

    with ThreadPoolExecutor(max_workers=attempts) as pool:
        allowed = list(pool.map(lambda _: worker(), range(attempts)))

    assert sum(allowed) == settings.free_daily_interviews
    assert remaining_interviews(db, user.id, now=NOW) == 0
