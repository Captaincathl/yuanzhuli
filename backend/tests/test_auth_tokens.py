"""刷新令牌的行为契约：轮换、盗用检测、按设备登出、过期。"""

from datetime import datetime, timedelta

import pytest

from app.services.auth import (
    InvalidAccessToken,
    InvalidRefreshToken,
    RefreshTokenReused,
    SessionRevoked,
    TokenPair,
    logout,
    refresh_token_pair,
    request_login_code,
    resolve_access_token,
    verify_login_code,
)

NOW = datetime(2026, 12, 11, 12, 0, 0)


def _login(db, sender, email: str, *, now: datetime = NOW) -> TokenPair:
    code = request_login_code(db, email, sender, now=now)
    return verify_login_code(db, email, code, now=now)


def test_refresh_rotates_the_token(db, sender) -> None:
    first = _login(db, sender, "rotate@example.com")

    second = refresh_token_pair(db, first.refresh_token, now=NOW + timedelta(minutes=1))

    assert second.refresh_token != first.refresh_token
    assert second.user.id == first.user.id
    assert resolve_access_token(db, second.access_token, now=NOW + timedelta(minutes=1))


def test_replaying_a_replaced_token_revokes_the_whole_chain(db, sender) -> None:
    first = _login(db, sender, "stolen@example.com")
    second = refresh_token_pair(db, first.refresh_token, now=NOW + timedelta(minutes=1))

    with pytest.raises(RefreshTokenReused):
        refresh_token_pair(db, first.refresh_token, now=NOW + timedelta(minutes=2))

    # 新令牌也被连带作废，用户必须重新收验证码
    with pytest.raises(InvalidRefreshToken):
        refresh_token_pair(db, second.refresh_token, now=NOW + timedelta(minutes=3))
    with pytest.raises(SessionRevoked):
        resolve_access_token(db, second.access_token, now=NOW + timedelta(minutes=3))


def test_revoked_token_cannot_be_refreshed(db, sender) -> None:
    first = _login(db, sender, "revoked@example.com")

    logout(db, first.refresh_token, now=NOW + timedelta(minutes=1))

    with pytest.raises(InvalidRefreshToken):
        refresh_token_pair(db, first.refresh_token, now=NOW + timedelta(minutes=2))


def test_logout_only_kills_the_current_device(db, sender) -> None:
    phone = _login(db, sender, "two-devices@example.com")
    laptop = _login(db, sender, "two-devices@example.com", now=NOW + timedelta(seconds=61))
    assert phone.access_token != laptop.access_token

    logout(db, phone.refresh_token, now=NOW + timedelta(minutes=2))

    with pytest.raises(SessionRevoked):
        resolve_access_token(db, phone.access_token, now=NOW + timedelta(minutes=2))
    # 另一台设备的会话原样有效
    assert (
        resolve_access_token(db, laptop.access_token, now=NOW + timedelta(minutes=2)).email
        == "two-devices@example.com"
    )
    assert refresh_token_pair(
        db, laptop.refresh_token, now=NOW + timedelta(minutes=2)
    ).refresh_token


def test_access_token_expires_after_thirty_minutes(db, sender) -> None:
    pair = _login(db, sender, "expiring@example.com")

    with pytest.raises(InvalidAccessToken):
        resolve_access_token(db, pair.access_token, now=NOW + timedelta(minutes=31))


def test_refresh_token_expires_after_seven_days(db, sender) -> None:
    pair = _login(db, sender, "week@example.com")

    with pytest.raises(InvalidRefreshToken):
        refresh_token_pair(db, pair.refresh_token, now=NOW + timedelta(days=7, seconds=1))


def test_logout_with_an_unknown_token_is_a_no_op(db) -> None:
    logout(db, "not-a-real-token")
