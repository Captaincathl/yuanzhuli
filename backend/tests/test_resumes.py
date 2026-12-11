"""简历档案的服务缝：上限、默认、复制、软删除与并发。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import ResumeProfile, User, new_id, utcnow
from app.services.resumes import (
    ResumeInvalid,
    ResumeLimitExceeded,
    ResumeNotFound,
    copy_resume,
    create_resume,
    delete_resume,
    get_resume,
    list_resumes,
    update_resume,
)

NOW = datetime(2026, 12, 11, 12, 0, 0)


def _make_user(db, email: str = "owner@example.com") -> User:
    user = User(id=new_id(), email=email, email_verified_at=utcnow(), last_login_at=utcnow())
    db.add(user)
    db.commit()
    return user


def _count(db, user_id: str) -> int:
    return db.scalar(
        select(func.count())
        .select_from(ResumeProfile)
        .where(ResumeProfile.user_id == user_id, ResumeProfile.deleted_at.is_(None))
    )


def test_first_resume_becomes_default(db) -> None:
    user = _make_user(db)

    row = create_resume(db, user.id, name="后端版", direction="后端", now=NOW)

    assert row.is_default == 1
    assert row.created_at == NOW
    assert row.updated_at == NOW
    assert [r.id for r in list_resumes(db, user.id)] == [row.id]


def test_fourth_resume_is_rejected(db) -> None:
    user = _make_user(db)
    for index in range(settings.resume_limit):
        create_resume(db, user.id, name=f"第 {index + 1} 份", now=NOW)

    with pytest.raises(ResumeLimitExceeded) as excinfo:
        create_resume(db, user.id, name="第 4 份", now=NOW)

    assert excinfo.value.code == "limit_exceeded"
    assert excinfo.value.extra["limit"] == settings.resume_limit
    assert _count(db, user.id) == settings.resume_limit


def test_deleted_resume_frees_a_slot_and_disappears_from_list(db) -> None:
    user = _make_user(db)
    rows = [create_resume(db, user.id, name=f"第 {index + 1} 份", now=NOW) for index in range(3)]

    delete_resume(db, user.id, rows[1].id, now=NOW + timedelta(minutes=1))

    assert [row.id for row in list_resumes(db, user.id)] == [rows[0].id, rows[2].id]
    assert _count(db, user.id) == 2
    # 软删除：行还在，只是不再参与列表与计数
    assert db.get(ResumeProfile, rows[1].id).deleted_at is not None
    create_resume(db, user.id, name="第 4 份", now=NOW + timedelta(minutes=2))


def test_only_one_resume_is_default_and_switching_is_one_step(db) -> None:
    user = _make_user(db)
    first = create_resume(db, user.id, name="后端版", now=NOW)
    second = create_resume(db, user.id, name="全栈版", now=NOW + timedelta(minutes=1))

    update_resume(db, user.id, second.id, is_default=True, now=NOW + timedelta(minutes=2))

    rows = list_resumes(db, user.id)
    defaults = [row for row in rows if row.is_default]
    assert [row.id for row in defaults] == [second.id]
    assert db.get(ResumeProfile, first.id).is_default == 0


def test_deleting_the_default_promotes_the_most_recent_remaining(db) -> None:
    user = _make_user(db)
    older = create_resume(db, user.id, name="旧版", now=NOW)
    newer = create_resume(db, user.id, name="新版", now=NOW + timedelta(minutes=1))
    update_resume(db, user.id, newer.id, is_default=True, now=NOW + timedelta(minutes=2))

    delete_resume(db, user.id, newer.id, now=NOW + timedelta(minutes=3))

    assert db.get(ResumeProfile, older.id).is_default == 1
    assert [row.id for row in list_resumes(db, user.id) if row.is_default] == [older.id]


def test_copy_is_independent_and_does_not_take_over_default(db) -> None:
    user = _make_user(db)
    source = create_resume(
        db,
        user.id,
        name="后端版",
        direction="后端",
        parsed={"skills": ["python"]},
        now=NOW,
    )

    copied = copy_resume(db, user.id, source.id, now=NOW + timedelta(minutes=1))

    assert copied.id != source.id
    assert copied.name == "后端版 副本"
    assert copied.direction == "后端"
    assert copied.parsed["skills"] == ["python"]
    assert copied.is_default == 0
    assert db.get(ResumeProfile, source.id).is_default == 1

    update_resume(
        db,
        user.id,
        copied.id,
        name="大厂版",
        parsed={"skills": ["go"]},
        now=NOW + timedelta(minutes=2),
    )
    db.refresh(source)
    assert source.name == "后端版"
    assert source.parsed["skills"] == ["python"]


def test_copy_also_counts_against_the_limit(db) -> None:
    user = _make_user(db)
    rows = [create_resume(db, user.id, name=f"第 {index + 1} 份", now=NOW) for index in range(3)]

    with pytest.raises(ResumeLimitExceeded):
        copy_resume(db, user.id, rows[0].id, now=NOW + timedelta(minutes=1))


def test_switching_default_does_not_bump_updated_at(db) -> None:
    user = _make_user(db)
    first = create_resume(db, user.id, name="旧版", now=NOW)
    second = create_resume(db, user.id, name="新版", now=NOW + timedelta(minutes=1))

    update_resume(db, user.id, first.id, is_default=True, now=NOW + timedelta(minutes=5))

    assert db.get(ResumeProfile, first.id).updated_at == NOW
    assert [row.id for row in list_resumes(db, user.id)] == [second.id, first.id]


def test_cannot_clear_the_only_default(db) -> None:
    user = _make_user(db)
    row = create_resume(db, user.id, name="唯一默认", now=NOW)

    with pytest.raises(ResumeInvalid):
        update_resume(db, user.id, row.id, is_default=False, now=NOW)

    assert db.get(ResumeProfile, row.id).is_default == 1


def test_copy_preserves_the_encrypted_raw_text(db) -> None:
    user = _make_user(db)
    source = create_resume(db, user.id, name="后端版", now=NOW)
    source.raw_text_enc = b"ciphertext"
    db.commit()

    copied = copy_resume(db, user.id, source.id, now=NOW + timedelta(minutes=1))

    assert copied.raw_text_enc == b"ciphertext"


def test_copy_preserves_the_encrypted_secrets(db) -> None:
    user = _make_user(db)
    source = create_resume(
        db,
        user.id,
        name="后端版",
        parsed={"basics": {"name": "张三", "phone": "13800138000"}},
        now=NOW,
    )
    assert source.secrets_enc is not None

    copied = copy_resume(db, user.id, source.id, now=NOW + timedelta(minutes=1))

    assert copied.secrets_enc == source.secrets_enc
    assert copied.parsed_text_hash == source.parsed_text_hash
    assert copied.parsed["basics"]["name"] == "[姓名_1]"


def test_concurrent_default_switches_keep_exactly_one_default(db) -> None:
    user = _make_user(db)
    first = create_resume(db, user.id, name="第一份", now=NOW)
    second = create_resume(db, user.id, name="第二份", now=NOW + timedelta(minutes=1))
    targets = [first.id, second.id]
    barrier = Barrier(2)

    def worker(resume_id: str) -> bool:
        from app.db import SessionLocal

        with SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                update_resume(session, user.id, resume_id, is_default=True, now=NOW)
                return True
            except Exception:
                session.rollback()
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(worker, targets))

    assert all(results)
    rows = list_resumes(db, user.id)
    assert len([row for row in rows if row.is_default]) == 1


def test_list_is_ordered_by_updated_at_desc(db) -> None:
    user = _make_user(db)
    first = create_resume(db, user.id, name="最早", now=NOW)
    second = create_resume(db, user.id, name="中间", now=NOW + timedelta(minutes=1))
    third = create_resume(db, user.id, name="最新", now=NOW + timedelta(minutes=2))

    assert [row.id for row in list_resumes(db, user.id)] == [third.id, second.id, first.id]

    update_resume(db, user.id, first.id, direction="后端", now=NOW + timedelta(minutes=3))
    assert [row.id for row in list_resumes(db, user.id)] == [first.id, third.id, second.id]


def test_other_users_resumes_are_invisible(db) -> None:
    owner = _make_user(db, "owner@example.com")
    stranger = _make_user(db, "stranger@example.com")
    row = create_resume(db, owner.id, name="私有的", now=NOW)

    assert list_resumes(db, stranger.id) == []
    with pytest.raises(ResumeNotFound):
        get_resume(db, stranger.id, row.id)
    with pytest.raises(ResumeNotFound):
        update_resume(db, stranger.id, row.id, name="偷改", now=NOW)
    with pytest.raises(ResumeNotFound):
        delete_resume(db, stranger.id, row.id, now=NOW)
    with pytest.raises(ResumeNotFound):
        copy_resume(db, stranger.id, row.id, now=NOW)


def test_blank_name_is_rejected(db) -> None:
    user = _make_user(db)

    with pytest.raises(ResumeInvalid):
        create_resume(db, user.id, name="   ", now=NOW)


def test_concurrent_creates_cannot_exceed_the_limit(db) -> None:
    user = _make_user(db)
    attempts = 6
    barrier = Barrier(attempts)

    def worker(index: int) -> bool:
        from app.db import SessionLocal

        with SessionLocal() as session:
            barrier.wait(timeout=10)
            try:
                create_resume(session, user.id, name=f"并发 {index}", now=NOW)
                return True
            except ResumeLimitExceeded:
                return False

    with ThreadPoolExecutor(max_workers=attempts) as pool:
        results = list(pool.map(worker, range(attempts)))

    assert sum(results) == settings.resume_limit
    assert _count(db, user.id) == settings.resume_limit
    defaults = db.scalars(
        select(ResumeProfile).where(
            ResumeProfile.user_id == user.id,
            ResumeProfile.is_default == 1,
            ResumeProfile.deleted_at.is_(None),
        )
    ).all()
    assert len(defaults) == 1
