"""认证服务的缝：验证码从签发到换出令牌，时间由调用方注入，不睡等真实 5 分钟。"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import LoginCode, User
from app.services.auth import (
    InvalidLoginCode,
    LoginCodeThrottled,
    request_login_code,
    verify_login_code,
)

NOW = datetime(2026, 12, 11, 12, 0, 0)


def test_verify_creates_the_account_on_first_login(db, sender) -> None:
    code = request_login_code(db, "New@Example.com", sender, now=NOW)

    pair = verify_login_code(db, "new@example.com", code, now=NOW)

    assert pair.access_token and pair.refresh_token
    user = db.scalar(select(User).where(User.email == "new@example.com"))
    assert user is not None
    assert user.email_verified_at == NOW
    assert user.last_login_at == NOW
    assert pair.user.id == user.id


def test_same_email_keeps_the_same_account(db, sender) -> None:
    first = verify_login_code(
        db,
        "repeat@example.com",
        request_login_code(db, "repeat@example.com", sender, now=NOW),
        now=NOW,
    )

    later = NOW + timedelta(minutes=10)
    second = verify_login_code(
        db,
        "repeat@example.com",
        request_login_code(db, "repeat@example.com", sender, now=later),
        now=later,
    )

    assert second.user.id == first.user.id


def test_code_is_single_use(db, sender) -> None:
    code = request_login_code(db, "once@example.com", sender, now=NOW)
    verify_login_code(db, "once@example.com", code, now=NOW)

    with pytest.raises(InvalidLoginCode):
        verify_login_code(db, "once@example.com", code, now=NOW)


def test_code_expires_after_five_minutes(db, sender) -> None:
    code = request_login_code(db, "late@example.com", sender, now=NOW)

    with pytest.raises(InvalidLoginCode):
        verify_login_code(db, "late@example.com", code, now=NOW + timedelta(minutes=5, seconds=1))


def test_five_wrong_attempts_burn_the_code(db, sender) -> None:
    code = request_login_code(db, "brute@example.com", sender, now=NOW)

    for _ in range(4):
        with pytest.raises(InvalidLoginCode):
            verify_login_code(db, "brute@example.com", "000000", now=NOW)
    with pytest.raises(InvalidLoginCode):
        verify_login_code(db, "brute@example.com", "000000", now=NOW)

    # 第 6 次即使输入正确也已经作废
    with pytest.raises(InvalidLoginCode):
        verify_login_code(db, "brute@example.com", code, now=NOW)


def test_a_second_code_cannot_be_sent_within_sixty_seconds(db, sender) -> None:
    request_login_code(db, "spam@example.com", sender, now=NOW)

    with pytest.raises(LoginCodeThrottled) as excinfo:
        request_login_code(db, "spam@example.com", sender, now=NOW + timedelta(seconds=30))

    assert excinfo.value.retry_after_seconds == 30
    request_login_code(db, "spam@example.com", sender, now=NOW + timedelta(seconds=60))


def test_only_the_hash_of_a_code_is_stored(db, sender) -> None:
    code = request_login_code(db, "hash@example.com", sender, now=NOW)

    row = db.scalar(select(LoginCode).where(LoginCode.email == "hash@example.com"))
    assert row is not None
    assert code not in row.code_hash
    assert len(row.code_hash) == 64


def test_verify_ignores_an_older_code_once_a_new_one_is_issued(db, sender) -> None:
    old_code = request_login_code(db, "rotate@example.com", sender, now=NOW)
    new_code = request_login_code(db, "rotate@example.com", sender, now=NOW + timedelta(seconds=61))

    with pytest.raises(InvalidLoginCode):
        verify_login_code(db, "rotate@example.com", old_code, now=NOW + timedelta(seconds=62))
    verify_login_code(db, "rotate@example.com", new_code, now=NOW + timedelta(seconds=62))
