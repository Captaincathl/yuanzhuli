"""复盘转 7 天计划：报告页的按钮把薄弱题写进**今天**这一行，一份复盘只加一次。

四条规则在这里被钉住：

- 加进来的题按这场复盘最弱的两个维度选：技术弱补八股，项目与表达弱补场景；
- 追加而不是替换：早上 8:00 出的三道还在，今天变六道，不是被覆盖；
- 同一份复盘重复点击（含两个标签页同时点）只有第一批落地，凭据是 `study_plan_additions`
  的唯一约束；
- 加不成的时候给一句人话（没有报告、没有薄弱维度、题库空），不是静默返回 0。

「今天」一律走 `app/clock.py`：UTC 16:00 已经是北京的第二天，用 UTC 切天会加错行。
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.clock import local_today
from app.models import (
    DebriefReport,
    InterviewSession,
    Question,
    StudyPlanAddition,
    StudyPlanDay,
    User,
    new_id,
)
from app.services import practice, rubric, study_plan
from app.services.sessions import SessionNotFound

# 北京 2026-12-12 10:00
NOW = datetime(2026, 12, 12, 2, 0)
TODAY = local_today(NOW)

WEAK_TECHNICAL = {"technical": 2.0, "project_depth": 4.5, "communication": 4.5}
ALL_STRONG = {"technical": 5.0, "project_depth": 4.5, "communication": 4.0}


def _user(db, email: str = "report-plan@example.com") -> str:
    user = User(
        id=new_id(), email=email, email_verified_at=datetime.now(UTC).replace(tzinfo=None)
    )
    db.add(user)
    db.commit()
    return user.id


def _report(db, user_id: str, scores: dict[str, float], *, stored: bool = True) -> str:
    """一场已结束的面试，附带（或不带）它的复盘报告；只要计划关心的三个维度分。"""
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
    if stored:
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
    return session.id


def _more_bagu(db, count: int) -> None:
    """题库首版只有 30 道：排除「这周 21 道 + 今天 3 道」之后，八股就不够选了。"""
    for index in range(count):
        db.add(
            Question(
                id=f"extra-bagu-{index:02d}",
                direction="backend",
                kind="bagu",
                difficulty=2,
                stem=f"补充八股题 {index}",
                reference_points=["占位要点"],
            )
        )
    db.commit()


@pytest.fixture(autouse=True)
def _bank(db):
    """每条用例前播种 30 道题；`_clean_tables` 会在用例结束后清空。"""
    practice.ensure_bundled(db)
    yield


# --- 加入计划 -------------------------------------------------------------


def test_adding_a_report_appends_three_questions_to_todays_task(db) -> None:
    user_id = _user(db)
    session_id = _report(db, user_id, WEAK_TECHNICAL)

    addition = study_plan.add_from_report(db, user_id, session_id, now=NOW)

    assert addition.already is False
    assert addition.added == 3
    assert addition.day is not None and addition.day.date == TODAY
    task = study_plan.today_task(db, user_id, now=NOW)
    assert task is not None
    # 早上那三道还在，后面接着是这场复盘补的三道：今天变六道，不是被替换
    assert len(task.questions) == 6
    assert len({question.id for question in task.questions}) == 6
    assert [question.id for question in addition.day.questions] == [
        question.id for question in task.questions
    ]


def test_the_added_questions_follow_the_weak_dimension(db) -> None:
    user_id = _user(db)
    _more_bagu(db, 30)
    session_id = _report(db, user_id, WEAK_TECHNICAL)

    addition = study_plan.add_from_report(db, user_id, session_id, now=NOW)

    assert addition.added == 3
    assert addition.day is not None
    added = addition.day.questions[-3:]
    assert {question.kind for question in added} == {"bagu"}


def test_a_batch_is_never_doubled_by_clicking_twice(db) -> None:
    user_id = _user(db)
    session_id = _report(db, user_id, WEAK_TECHNICAL)

    first = study_plan.add_from_report(db, user_id, session_id, now=NOW)
    second = study_plan.add_from_report(db, user_id, session_id, now=NOW)

    assert first.added == 3
    assert second.added == 0
    assert second.already is True
    task = study_plan.today_task(db, user_id, now=NOW)
    assert task is not None and len(task.questions) == 6
    assert db.scalar(select(func.count()).select_from(StudyPlanAddition)) == 1


def test_two_reports_each_bring_their_own_batch(db) -> None:
    user_id = _user(db)
    first_session = _report(db, user_id, WEAK_TECHNICAL)
    second_session = _report(
        db, user_id, {"technical": 4.5, "project_depth": 2.0, "communication": 4.5}
    )

    study_plan.add_from_report(db, user_id, first_session, now=NOW)
    second = study_plan.add_from_report(db, user_id, second_session, now=NOW)

    assert second.already is False
    assert second.added == 3
    task = study_plan.today_task(db, user_id, now=NOW)
    assert task is not None
    assert len(task.questions) == 9
    assert len({question.id for question in task.questions}) == 9


def test_adding_creates_the_plan_and_todays_task_when_there_is_none(db) -> None:
    user_id = _user(db)
    session_id = _report(db, user_id, WEAK_TECHNICAL)
    assert study_plan.plan_for(db, user_id, now=NOW) is None

    study_plan.add_from_report(db, user_id, session_id, now=NOW)

    plan = study_plan.plan_for(db, user_id, now=NOW)
    assert plan is not None
    assert [day.date for day in plan.days] == [
        TODAY + timedelta(days=offset) for offset in range(1, 8)
    ]
    task = study_plan.today_task(db, user_id, now=NOW)
    assert task is not None and len(task.questions) == 6


def test_adding_still_lands_on_today_after_the_window_rotates(db) -> None:
    """第 8 天再点：旧窗口过期、新一期从明天起排，今天这一行照样是今天。"""
    user_id = _user(db)
    session_id = _report(db, user_id, WEAK_TECHNICAL)
    study_plan.add_from_report(db, user_id, session_id, now=NOW)

    later = NOW + timedelta(days=8)
    other_session = _report(
        db, user_id, {"technical": 2.0, "project_depth": 4.5, "communication": 4.5}
    )
    addition = study_plan.add_from_report(db, user_id, other_session, now=later)

    assert addition.already is False
    assert addition.day is not None
    assert addition.day.date == local_today(later)


def test_adding_on_the_last_day_does_not_duplicate_the_next_window(db) -> None:
    """轮换当天：今天这一行留在旧计划里，新一期已经排到明天起——补的题不该和新一期撞车。"""
    user_id = _user(db)
    _more_bagu(db, 20)
    first = study_plan.create_plan(db, user_id, now=NOW)
    last_day = NOW + timedelta(days=7)
    task = study_plan.materialize_today(db, user_id, now=last_day)  # 今天 = 旧计划的第 7 天
    # 旧窗口的题标成「会」：新一期会挑另一批，两期的题单不再重合
    for day in first.days:
        for question in day.questions:
            practice.record_result(db, user_id, question.id, "known", now=last_day)
    session_id = _report(db, user_id, WEAK_TECHNICAL)
    rotated = study_plan.create_plan(db, user_id, now=last_day)
    scheduled = {question.id for day in rotated.days for question in day.questions}

    addition = study_plan.add_from_report(db, user_id, session_id, now=last_day)

    assert addition.day is not None and task is not None
    added = {question.id for question in addition.day.questions} - {
        question.id for question in task.questions
    }
    assert added
    assert added.isdisjoint(scheduled)


# --- 加不成的三种情况 -----------------------------------------------------


def test_a_session_without_a_report_is_refused_with_a_reason(db) -> None:
    user_id = _user(db)
    session_id = _report(db, user_id, WEAK_TECHNICAL, stored=False)

    with pytest.raises(study_plan.ReportNotGenerated):
        study_plan.add_from_report(db, user_id, session_id, now=NOW)

    assert db.scalar(select(func.count()).select_from(StudyPlanAddition)) == 0


def test_a_report_with_every_dimension_strong_is_refused_with_a_reason(db) -> None:
    user_id = _user(db)
    session_id = _report(db, user_id, ALL_STRONG)

    with pytest.raises(study_plan.NoWeakDimension):
        study_plan.add_from_report(db, user_id, session_id, now=NOW)

    # 什么都没写：没建计划、没加行、没留凭据
    assert study_plan.plan_for(db, user_id, now=NOW) is None
    assert db.scalar(select(func.count()).select_from(StudyPlanAddition)) == 0


def test_an_empty_question_bank_is_refused_with_a_reason(db) -> None:
    user_id = _user(db)
    session_id = _report(db, user_id, WEAK_TECHNICAL)
    db.execute(delete(Question))
    db.commit()

    with pytest.raises(study_plan.NoQuestionsToAdd):
        study_plan.add_from_report(db, user_id, session_id, now=NOW)

    # 加不成不该在库里留下东西：没有计划、没有空行、没有凭据
    assert study_plan.plan_for(db, user_id, now=NOW) is None
    assert db.scalar(select(func.count()).select_from(StudyPlanDay)) == 0
    assert db.scalar(select(func.count()).select_from(StudyPlanAddition)) == 0


def test_another_users_session_reads_as_missing(db) -> None:
    owner = _user(db, "owner-report-plan@example.com")
    other = _user(db, "other-report-plan@example.com")
    session_id = _report(db, owner, WEAK_TECHNICAL)

    with pytest.raises(SessionNotFound):
        study_plan.add_from_report(db, other, session_id, now=NOW)
    with pytest.raises(SessionNotFound):
        study_plan.add_from_report(db, other, "no-such-session", now=NOW)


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


def test_report_plan_endpoint_feeds_todays_task_once(client: TestClient, db) -> None:
    email = "api-report-plan@example.com"
    user_id = _user(db, email)
    session_id = _report(db, user_id, WEAK_TECHNICAL)
    token = _token(client, email)

    first = client.post(f"/api/sessions/{session_id}/report/plan", headers=_headers(token))
    second = client.post(f"/api/sessions/{session_id}/report/plan", headers=_headers(token))

    today = practice.local_today().isoformat()
    assert first.status_code == 200, first.text
    assert first.json() == {"added": 3, "already": False, "date": today}
    assert second.status_code == 200, second.text
    assert second.json() == {"added": 0, "already": True, "date": today}
    # 工作台的「今日任务」当天就能看到：它读的是同一个快照
    snapshot = client.get("/api/practice/plan", headers=_headers(token)).json()
    assert snapshot["today"] is not None
    assert len(snapshot["today"]["questions"]) == 6


def test_report_plan_endpoint_is_404_for_another_users_session(
    client: TestClient, db
) -> None:
    owner = _user(db, "api-owner-rp@example.com")
    session_id = _report(db, owner, WEAK_TECHNICAL)
    intruder = _token(client, "api-intruder-rp@example.com")

    response = client.post(f"/api/sessions/{session_id}/report/plan", headers=_headers(intruder))

    assert response.status_code == 404
    assert response.json()["code"] == "session_not_found"


def test_report_plan_endpoint_explains_a_missing_report(client: TestClient, db) -> None:
    email = "api-no-report@example.com"
    user_id = _user(db, email)
    session_id = _report(db, user_id, WEAK_TECHNICAL, stored=False)
    token = _token(client, email)

    response = client.post(f"/api/sessions/{session_id}/report/plan", headers=_headers(token))

    assert response.status_code == 409
    assert response.json()["code"] == "report_not_generated"
