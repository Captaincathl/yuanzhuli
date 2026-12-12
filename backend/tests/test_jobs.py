"""岗位档案的服务缝：上限 10、状态流转、软删除、公司名与 JD 加密。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import JobProfile, User, new_id, utcnow
from app.services.jobs import (
    JobInvalid,
    JobLimitExceeded,
    JobNotFound,
    company_of,
    create_job,
    delete_job,
    get_job,
    jd_parsed_of,
    jd_text_of,
    list_jobs,
    update_job,
)

NOW = datetime(2026, 12, 11, 12, 0, 0)


def _make_user(db, email: str = "jobs@example.com") -> User:
    user = User(id=new_id(), email=email, email_verified_at=utcnow(), last_login_at=utcnow())
    db.add(user)
    db.commit()
    return user


def _count(db, user_id: str) -> int:
    return db.scalar(
        select(func.count())
        .select_from(JobProfile)
        .where(JobProfile.user_id == user_id, JobProfile.deleted_at.is_(None))
    )


def _job(db, user, **overrides):
    payload = {
        "company": "北京字节跳动科技有限公司",
        "title": "后端工程师",
        "jd_text": "负责交易链路；要求熟悉 Go、MySQL。",
        "jd_parsed": {
            "responsibilities": ["负责交易链路"],
            "requirements": ["熟悉 Go", "熟悉 MySQL"],
            "keywords": ["Go", "MySQL"],
        },
        "now": NOW,
    }
    payload.update(overrides)
    return create_job(db, user.id, **payload)


def test_create_and_list_show_company_title_status_and_keywords(db) -> None:
    user = _make_user(db)

    row = _job(db, user)

    assert row.status == "todo"
    assert row.source == "text"
    assert company_of(row) == "北京字节跳动科技有限公司"
    assert jd_text_of(row) == "负责交易链路；要求熟悉 Go、MySQL。"
    assert jd_parsed_of(row)["keywords"] == ["Go", "MySQL"]
    assert [item.id for item in list_jobs(db, user.id)] == [row.id]


def test_eleventh_job_is_rejected(db) -> None:
    user = _make_user(db)
    for index in range(settings.job_limit):
        _job(db, user, title=f"岗位 {index + 1}")

    with pytest.raises(JobLimitExceeded) as excinfo:
        _job(db, user, title="第 11 个岗位")

    assert excinfo.value.code == "limit_exceeded"
    assert excinfo.value.extra["limit"] == settings.job_limit
    assert _count(db, user.id) == settings.job_limit


def test_status_can_move_between_the_three_states(db) -> None:
    user = _make_user(db)
    row = _job(db, user)

    for status in ("applied", "interviewing", "todo"):
        updated = update_job(db, user.id, row.id, status=status, now=NOW + timedelta(minutes=1))
        assert updated.status == status

    with pytest.raises(JobInvalid):
        update_job(db, user.id, row.id, status="ghosted", now=NOW)


def test_soft_delete_frees_a_slot_and_hides_from_the_list(db) -> None:
    user = _make_user(db)
    rows = [_job(db, user, title=f"岗位 {index + 1}") for index in range(settings.job_limit)]

    delete_job(db, user.id, rows[0].id, now=NOW + timedelta(minutes=1))

    assert rows[0].id not in [item.id for item in list_jobs(db, user.id)]
    assert db.get(JobProfile, rows[0].id).deleted_at is not None
    assert _count(db, user.id) == settings.job_limit - 1
    _job(db, user, title="补位岗位")


def test_company_and_jd_text_are_encrypted_at_rest(db) -> None:
    user = _make_user(db)
    row = _job(db, user)

    assert row.company_enc is not None
    assert "字节跳动".encode() not in row.company_enc
    assert row.jd_text_enc is not None
    assert "交易链路".encode() not in row.jd_text_enc
    assert company_of(row) == "北京字节跳动科技有限公司"
    assert jd_text_of(row) == "负责交易链路；要求熟悉 Go、MySQL。"


def test_company_mentions_inside_jd_parsed_do_not_land_in_cleartext(db) -> None:
    user = _make_user(db)
    row = _job(
        db,
        user,
        jd_parsed={
            "responsibilities": ["在北京字节跳动科技有限公司负责交易链路"],
            "requirements": ["在字节跳动做过高并发系统"],
            "keywords": ["Go"],
        },
    )

    assert "字节跳动" not in str(jd_parsed_of(row))
    assert "[公司]" in jd_parsed_of(row)["responsibilities"][0]
    assert "[公司]" in jd_parsed_of(row)["requirements"][0]


def test_missing_master_key_is_not_silently_swallowed(db, monkeypatch) -> None:
    from app.config import settings
    from app.security import crypto

    user = _make_user(db)
    row = _job(db, user)
    monkeypatch.setattr(settings, "master_key", "")

    with pytest.raises(crypto.CryptoConfigError):
        company_of(row)


def test_keywords_are_deduped_and_bounded(db) -> None:
    user = _make_user(db)
    row = _job(
        db,
        user,
        jd_parsed={"responsibilities": [], "requirements": [], "keywords": ["Go", "Go", " MySQL "]},
    )

    assert jd_parsed_of(row)["keywords"] == ["Go", "MySQL"]

    with pytest.raises(JobInvalid):
        update_job(
            db,
            user.id,
            row.id,
            jd_parsed={"keywords": [f"k{index}" for index in range(21)]},
            now=NOW,
        )


def test_list_is_ordered_by_updated_at_desc(db) -> None:
    user = _make_user(db)
    first = _job(db, user, title="最早", now=NOW)
    second = _job(db, user, title="中间", now=NOW + timedelta(minutes=1))
    third = _job(db, user, title="最新", now=NOW + timedelta(minutes=2))

    assert [item.id for item in list_jobs(db, user.id)] == [third.id, second.id, first.id]

    update_job(db, user.id, first.id, status="applied", now=NOW + timedelta(minutes=3))
    assert [item.id for item in list_jobs(db, user.id)] == [first.id, third.id, second.id]


def test_blank_company_or_title_is_rejected(db) -> None:
    user = _make_user(db)

    with pytest.raises(JobInvalid):
        _job(db, user, company="  ")
    with pytest.raises(JobInvalid):
        _job(db, user, title="")


def test_another_user_cannot_touch_the_job(db) -> None:
    owner = _make_user(db, "job-owner@example.com")
    stranger = _make_user(db, "job-stranger@example.com")
    row = _job(db, owner)

    assert list_jobs(db, stranger.id) == []
    with pytest.raises(JobNotFound):
        get_job(db, stranger.id, row.id)
    with pytest.raises(JobNotFound):
        update_job(db, stranger.id, row.id, status="applied", now=NOW)
    with pytest.raises(JobNotFound):
        delete_job(db, stranger.id, row.id, now=NOW)


def test_concurrent_creates_cannot_exceed_the_limit(db) -> None:
    user = _make_user(db)
    attempts = settings.job_limit + 4
    barrier = Barrier(attempts)

    def worker(index: int) -> bool:
        from app.db import SessionLocal

        with SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                _job(session, user, title=f"并发 {index}")
                return True
            except JobLimitExceeded:
                return False

    with ThreadPoolExecutor(max_workers=attempts) as pool:
        results = list(pool.map(worker, range(attempts)))

    assert sum(results) == settings.job_limit
    assert _count(db, user.id) == settings.job_limit
