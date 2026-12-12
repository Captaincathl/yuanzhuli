"""学习计划与每日三题：7 天窗口、题单、勾掉、8:00 只生成一次。

三条规则在这里被钉住：

- 计划按天排 7 天、每天 3 道，题来自题库，且池子够时避开「已标记会」的题；
- 每天 8:00 的定时任务只把「今天」那一行补出来，跑第二遍不会多一行、也不会换题；
- 计划不存在或定时任务失败时，接口返回 200 + 空状态，不报 500。

「今天」「明天」都走 `app/clock.py`：UTC 16:00 已经是北京的第二天，用 UTC 切天会让
「明天开始的计划」差一天。
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.clock import local_today
from app.config import settings
from app.models import DebriefReport, InterviewSession, StudyPlan, User, new_id
from app.services import practice, rubric, study_plan

# 北京 2026-12-12 10:00
NOW = datetime(2026, 12, 12, 2, 0)


def _user(db, email: str = "plan@example.com") -> str:
    user = User(
        id=new_id(), email=email, email_verified_at=datetime.now(UTC).replace(tzinfo=None)
    )
    db.add(user)
    db.commit()
    return user.id


def _report(db, user_id: str, scores: dict[str, float]) -> None:
    """造一份复盘报告，只留计划关心的部分：三个维度的分数。"""
    rubric.ensure_bundled(db)
    session = InterviewSession(
        id=new_id(),
        user_id=user_id,
        job_snapshot={"title": "后端工程师"},
        mode="job_only",
        status="finished",
        round_budget=12,
        min_rounds=8,
        rounds_used=8,
        scoring_version="v1",
        started_at=NOW,
        last_activity_at=NOW,
        expires_at=NOW,
        ended_at=NOW,
    )
    db.add(session)
    db.flush()
    db.add(
        DebriefReport(
            id=new_id(),
            session_id=session.id,
            scoring_version="v1",
            status="basic",
            payload={
                "dimensions": [
                    {"dimension": dimension, "score": score, "insufficient": False}
                    for dimension, score in scores.items()
                ]
            },
            generated_at=NOW,
        )
    )
    db.commit()


@pytest.fixture(autouse=True)
def _bank(db):
    """每条用例前播种 30 道题；`_clean_tables` 会在用例结束后清空。"""
    practice.ensure_bundled(db)
    yield


# --- 计划窗口 -------------------------------------------------------------


def test_plan_schedules_seven_days_starting_tomorrow(db) -> None:
    user_id = _user(db)

    plan = study_plan.create_plan(db, user_id, now=NOW)

    today = local_today(NOW)
    assert [day.date for day in plan.days] == [
        today + timedelta(days=offset) for offset in range(1, 8)
    ]
    assert plan.status == "active"
    assert all(day.done is False for day in plan.days)


def test_every_day_lists_three_distinct_questions_from_the_bank(db) -> None:
    user_id = _user(db)
    bank = {question.id for question in practice.list_questions(db)}

    plan = study_plan.create_plan(db, user_id, now=NOW)

    assert all(len(day.questions) == 3 for day in plan.days)
    picked = [question.id for day in plan.days for question in day.questions]
    assert set(picked) <= bank
    # 21 道题来自 30 道的池子，没理由重复
    assert len(set(picked)) == len(picked) == 21


def test_plan_avoids_questions_already_marked_known(db) -> None:
    user_id = _user(db)
    seeded = practice.list_questions(db)
    known = {question.id for question in seeded[:8]}
    for question_id in known:
        practice.record_result(db, user_id, question_id, "known", now=NOW)

    plan = study_plan.create_plan(db, user_id, now=NOW)

    picked = {question.id for day in plan.days for question in day.questions}
    assert picked.isdisjoint(known)


def test_plan_still_fills_the_days_when_unknown_questions_run_out(db) -> None:
    """「尽量避开」不是「绝不使用」：剩下的题不够 21 道时，宁可复用也不留空日。"""
    user_id = _user(db)
    seeded = practice.list_questions(db)
    for question in seeded[:27]:
        practice.record_result(db, user_id, question.id, "known", now=NOW)

    plan = study_plan.create_plan(db, user_id, now=NOW)

    assert all(len(day.questions) == 3 for day in plan.days)
    picked = {question.id for day in plan.days for question in day.questions}
    # 不会的题只有 3 道，先全用上，剩下的位置拿「会」的题补
    assert {question.id for question in seeded[27:]} <= picked


# --- 今日任务 -------------------------------------------------------------


def test_today_task_is_generated_once_and_keeps_its_questions(db) -> None:
    user_id = _user(db)

    first = study_plan.materialize_today(db, user_id, now=NOW)
    second = study_plan.materialize_today(db, user_id, now=NOW)

    assert first is not None and second is not None
    assert first.date == local_today(NOW)
    assert [question.id for question in first.questions] == [
        question.id for question in second.questions
    ]
    assert (
        db.execute(
            text("SELECT COUNT(*) FROM study_plan_days WHERE day_date = :day"),
            {"day": local_today(NOW).isoformat()},
        ).scalar_one()
        == 1
    )
    assert len(first.questions) == settings.practice_daily_target


def test_today_task_is_not_one_of_the_seven_planned_days(db) -> None:
    user_id = _user(db)

    today = study_plan.materialize_today(db, user_id, now=NOW)
    plan = study_plan.plan_for(db, user_id, now=NOW)

    assert plan is not None and today is not None
    assert today.date not in {day.date for day in plan.days}
    planned = {question.id for day in plan.days for question in day.questions}
    assert {question.id for question in today.questions}.isdisjoint(planned)


def test_plan_starts_with_the_latest_reports_weak_dimension(db) -> None:
    user_id = _user(db)
    _report(db, user_id, {"technical": 2.0, "project_depth": 4.0, "communication": 4.5})

    assert study_plan.weak_kinds(db, user_id) == ("bagu",)

    plan = study_plan.create_plan(db, user_id, now=NOW)

    # technical 最弱 → 先从八股补；30 道题里八股 18 道，第一天 3 道全落在八股上
    assert all(question.kind == "bagu" for question in plan.days[0].questions)


def test_plan_without_a_report_mixes_both_kinds(db) -> None:
    user_id = _user(db)

    assert study_plan.weak_kinds(db, user_id) == ()

    plan = study_plan.create_plan(db, user_id, now=NOW)

    kinds = {question.kind for day in plan.days for question in day.questions}
    assert kinds == {"bagu", "scenario"}


def test_today_task_is_empty_when_the_bank_is_empty(db) -> None:
    user_id = _user(db)
    db.execute(text("DELETE FROM questions"))
    db.commit()

    assert study_plan.materialize_today(db, user_id, now=NOW) is None


def test_daily_job_creates_one_plan_and_one_today_row_per_user(db) -> None:
    first = _user(db, "first@example.com")
    second = _user(db, "second@example.com")

    touched = study_plan.run_daily(db, now=NOW)

    assert touched == 2
    for user_id in (first, second):
        plan = study_plan.plan_for(db, user_id, now=NOW)
        assert plan is not None
        today = study_plan.today_task(db, user_id, now=NOW)
        assert today is not None
        assert len(today.questions) == settings.practice_daily_target
    assert db.execute(text("SELECT COUNT(*) FROM study_plans")).scalar_one() == 2


def test_daily_job_survives_a_broken_user_and_still_serves_the_rest(db, monkeypatch) -> None:
    broken = _user(db, "broken@example.com")
    healthy = _user(db, "healthy@example.com")
    real = study_plan.materialize_today

    def flaky(session, user_id, *, now=None):
        if user_id == broken:
            raise RuntimeError("boom")
        return real(session, user_id, now=now)

    monkeypatch.setattr(study_plan, "materialize_today", flaky)

    touched = study_plan.run_daily(db, now=NOW)

    assert touched == 1
    assert study_plan.today_task(db, broken, now=NOW) is None
    assert study_plan.today_task(db, healthy, now=NOW) is not None


def test_expired_plan_is_closed_before_a_new_one_starts(db) -> None:
    user_id = _user(db)
    plan = study_plan.create_plan(db, user_id, now=NOW)

    later = NOW + timedelta(days=30)
    fresh = study_plan.create_plan(db, user_id, now=later)

    assert fresh.id != plan.id
    stored = db.execute(
        text("SELECT status FROM study_plans WHERE id = :id"), {"id": plan.id}
    ).scalar_one()
    assert stored == "done"


def test_creating_a_plan_twice_reuses_the_active_one(db) -> None:
    user_id = _user(db)

    first = study_plan.create_plan(db, user_id, now=NOW)
    second = study_plan.create_plan(db, user_id, now=NOW)

    assert first.id == second.id
    assert db.execute(text("SELECT COUNT(*) FROM study_plans")).scalar_one() == 1


def test_only_one_active_plan_per_user_is_allowed_by_the_database(db) -> None:
    user_id = _user(db)
    db.add(StudyPlan(id=new_id(), user_id=user_id, status="active"))
    db.add(StudyPlan(id=new_id(), user_id=user_id, status="active"))

    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_an_expired_plan_is_replaced_when_todays_task_is_materialised(db) -> None:
    user_id = _user(db)
    old = study_plan.create_plan(db, user_id, now=NOW)
    later = NOW + timedelta(days=10)

    today = study_plan.materialize_today(db, user_id, now=later)
    fresh = study_plan.plan_for(db, user_id, now=later)

    assert today is not None and fresh is not None
    assert fresh.id != old.id
    assert today.date not in {day.date for day in fresh.days}
    stored = db.execute(
        text("SELECT status FROM study_plans WHERE id = :id"), {"id": old.id}
    ).scalar_one()
    assert stored == "done"


def test_the_last_day_of_a_window_keeps_its_task_and_can_start_a_new_window(db) -> None:
    """窗口最后一天：今天仍然是计划里的第 7 天；再点生成才换新一期，今天的题不变。"""
    user_id = _user(db)
    first = study_plan.create_plan(db, user_id, now=NOW)
    last_day = NOW + timedelta(days=7)

    task = study_plan.materialize_today(db, user_id, now=last_day)

    assert task is not None
    assert task.date == first.days[-1].date
    assert study_plan.plan_for(db, user_id, now=last_day) is None  # 没有「明天以后」了

    rotated = study_plan.create_plan(db, user_id, now=last_day)
    still = study_plan.today_task(db, user_id, now=last_day)

    assert rotated.id != first.id
    assert rotated.days[0].date == task.date + timedelta(days=1)
    assert still is not None
    assert [question.id for question in still.questions] == [
        question.id for question in task.questions
    ]
    stored = db.execute(
        text("SELECT status FROM study_plans WHERE id = :id"), {"id": first.id}
    ).scalar_one()
    assert stored == "done"


def test_writing_the_same_day_twice_keeps_the_first_questions(db) -> None:
    """并发时第二个写入会被唯一约束忽略：不抛错，也不换掉先写下的题。"""
    user_id = _user(db)
    plan = study_plan.create_plan(db, user_id, now=NOW)
    today = local_today(NOW)

    first = study_plan._write_day(db, plan.id, today, ["q-a", "q-b"])
    second = study_plan._write_day(db, plan.id, today, ["q-c"])

    assert first is not None and second is not None
    assert second.id == first.id
    assert second.question_ids == ["q-a", "q-b"]


# --- 勾掉完成 -------------------------------------------------------------


def test_a_day_can_be_ticked_and_unticked(db) -> None:
    user_id = _user(db)
    plan = study_plan.create_plan(db, user_id, now=NOW)
    day = plan.days[0]

    ticked = study_plan.set_day_done(db, user_id, day.date, True, now=NOW)
    assert ticked.done is True
    refreshed = study_plan.plan_for(db, user_id, now=NOW)
    assert refreshed is not None and refreshed.days[0].done is True

    unticked = study_plan.set_day_done(db, user_id, day.date, False, now=NOW)
    assert unticked.done is False


def test_ticking_a_day_that_is_not_in_the_plan_is_a_readable_404(db) -> None:
    user_id = _user(db)

    with pytest.raises(study_plan.DayNotFound):
        study_plan.set_day_done(db, user_id, local_today(NOW) + timedelta(days=40), True, now=NOW)


def test_another_users_day_cannot_be_ticked(db) -> None:
    owner = _user(db, "owner-day@example.com")
    other = _user(db, "other-day@example.com")
    day = study_plan.create_plan(db, owner, now=NOW).days[0]

    with pytest.raises(study_plan.DayNotFound):
        study_plan.set_day_done(db, other, day.date, True, now=NOW)


# --- 进度 -----------------------------------------------------------------


def test_answered_count_follows_the_practice_stream_and_resets_next_day(db) -> None:
    user_id = _user(db)
    today = study_plan.materialize_today(db, user_id, now=NOW)
    assert today is not None
    practice.record_result(db, user_id, today.questions[0].id, "known", now=NOW)

    refreshed = study_plan.today_task(db, user_id, now=NOW)
    assert refreshed is not None
    assert refreshed.answered == 1

    # 跨天：昨天练的不算今天的，进度当天累计、第二天归零
    tomorrow = NOW + timedelta(days=1)
    tomorrow_task = study_plan.today_task(db, user_id, now=tomorrow)
    assert tomorrow_task is not None
    assert tomorrow_task.date == local_today(tomorrow)
    assert tomorrow_task.answered == 0


def test_tomorrows_task_is_the_plans_first_day(db) -> None:
    """计划从明天开始，明天那一行就是明天的任务——不再另生成一份，否则一天六道题。"""
    user_id = _user(db)
    plan = study_plan.create_plan(db, user_id, now=NOW)

    tomorrow = NOW + timedelta(days=1)
    task = study_plan.today_task(db, user_id, now=tomorrow)

    assert task is not None
    assert task.date == plan.days[0].date
    assert [question.id for question in task.questions] == [
        question.id for question in plan.days[0].questions
    ]


# --- 接口 -----------------------------------------------------------------


def _token(client: TestClient, email: str) -> str:
    sent = client.post("/api/auth/code", json={"email": email})
    assert sent.status_code == 200, sent.text
    code = sent.json()["debug_code"]
    verified = client.post("/api/auth/verify", json={"email": email, "code": code})
    assert verified.status_code == 200, verified.text
    return verified.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_plan_endpoint_is_200_with_empty_state_before_any_plan(client: TestClient) -> None:
    token = _token(client, "no-plan@example.com")

    response = client.get("/api/practice/plan", headers=_headers(token))

    # 定时任务失败、还没生成过、题库空——都走这里，页面显示「今日暂无任务」而不是 500
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan"] is None
    assert body["today"] is None
    assert body["progress"]["target"] == settings.practice_daily_target


def test_creating_a_plan_also_creates_todays_task(client: TestClient) -> None:
    token = _token(client, "create-plan@example.com")

    response = client.post("/api/practice/plan", headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["plan"]["days"]) == 7
    assert all(len(day["questions"]) == 3 for day in body["plan"]["days"])
    assert len(body["today"]["questions"]) == settings.practice_daily_target
    assert body["today"]["date"] == practice.local_today().isoformat()


def test_creating_a_plan_twice_keeps_the_same_questions(client: TestClient) -> None:
    token = _token(client, "twice-plan@example.com")

    first = client.post("/api/practice/plan", headers=_headers(token)).json()
    second = client.post("/api/practice/plan", headers=_headers(token)).json()

    assert first["plan"]["id"] == second["plan"]["id"]
    assert [q["id"] for q in first["today"]["questions"]] == [
        q["id"] for q in second["today"]["questions"]
    ]


def test_plan_payload_does_not_carry_reference_points(client: TestClient) -> None:
    token = _token(client, "plan-points@example.com")

    body = client.post("/api/practice/plan", headers=_headers(token)).json()

    for day in body["plan"]["days"]:
        for question in day["questions"]:
            assert "reference_points" not in question and "points" not in question
    for question in body["today"]["questions"]:
        assert "reference_points" not in question and "points" not in question


def test_ticking_a_day_through_the_api_updates_the_plan(client: TestClient) -> None:
    token = _token(client, "tick@example.com")
    body = client.post("/api/practice/plan", headers=_headers(token)).json()
    day = body["plan"]["days"][0]["date"]

    response = client.patch(
        f"/api/practice/plan/days/{day}", json={"done": True}, headers=_headers(token)
    )

    assert response.status_code == 200, response.text
    assert response.json()["done"] is True
    refreshed = client.get("/api/practice/plan", headers=_headers(token)).json()
    assert refreshed["plan"]["days"][0]["done"] is True


def test_ticking_a_day_outside_the_plan_is_a_readable_404(client: TestClient) -> None:
    token = _token(client, "tick-404@example.com")
    client.post("/api/practice/plan", headers=_headers(token))
    stranger = (practice.local_today() + timedelta(days=90)).isoformat()

    response = client.patch(
        f"/api/practice/plan/days/{stranger}", json={"done": True}, headers=_headers(token)
    )

    assert response.status_code == 404
    assert response.json()["code"] == "plan_day_not_found"


def test_one_users_plan_is_invisible_and_untickable_to_another(client: TestClient) -> None:
    owner = _token(client, "plan-owner@example.com")
    other = _token(client, "plan-other@example.com")
    day = client.post("/api/practice/plan", headers=_headers(owner)).json()["plan"]["days"][0][
        "date"
    ]

    assert client.get("/api/practice/plan", headers=_headers(other)).json()["plan"] is None
    response = client.patch(
        f"/api/practice/plan/days/{day}", json={"done": True}, headers=_headers(other)
    )
    assert response.status_code == 404


def test_progress_in_the_plan_payload_counts_todays_practice(client: TestClient) -> None:
    token = _token(client, "plan-progress@example.com")
    body = client.post("/api/practice/plan", headers=_headers(token)).json()
    question_id = body["today"]["questions"][0]["id"]

    client.post(
        "/api/practice/records",
        json={"question_id": question_id, "result": "unknown"},
        headers=_headers(token),
    )

    refreshed = client.get("/api/practice/plan", headers=_headers(token)).json()
    assert refreshed["progress"]["done"] == 1
    assert refreshed["today"]["answered"] == 1


# --- 定时任务 -------------------------------------------------------------


def test_running_the_daily_job_twice_does_not_duplicate_or_swap_questions(db) -> None:
    user_id = _user(db, "job-twice@example.com")

    study_plan.run_daily(db, now=NOW)
    first = study_plan.today_task(db, user_id, now=NOW)
    study_plan.run_daily(db, now=NOW)
    second = study_plan.today_task(db, user_id, now=NOW)

    assert first is not None and second is not None
    assert [question.id for question in first.questions] == [
        question.id for question in second.questions
    ]
    assert (
        db.execute(text("SELECT COUNT(*) FROM study_plan_days")).scalar_one() == 8  # 7 天 + 今天
    )


def test_scheduler_registers_exactly_one_daily_job_at_eight() -> None:
    from app import scheduler as scheduling

    scheduler = scheduling.build_scheduler()
    jobs = scheduler.get_jobs()

    assert [job.id for job in jobs] == [scheduling.DAILY_JOB_ID]
    job = jobs[0]
    assert job.max_instances == 1  # 上一轮没跑完不叠第二轮
    assert job.coalesce is True  # 错过多次只补一次，不补一整个上午
    fields = {field.name: str(field) for field in job.trigger.fields}
    assert (fields["hour"], fields["minute"]) == ("8", "0")
    # build_scheduler 只负责装配：没 start 过就不该有后台线程
    assert scheduler.running is False


def test_tests_do_not_start_the_scheduler(client: TestClient) -> None:
    from app.main import app

    assert settings.scheduler_enabled is False
    assert getattr(app.state, "study_scheduler", None) is None


def test_daily_task_wrapper_never_raises(monkeypatch) -> None:
    from app import scheduler as scheduling

    def boom(db, *, now=None):
        raise RuntimeError("boom")

    monkeypatch.setattr(scheduling.study_plan, "run_daily", boom)

    assert scheduling.run_daily_tasks() == 0