"""复盘报告编排的缝：落库复用、模型降级、只有结束的场次才有报告。"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import (
    AssessmentPoint,
    DebriefReport,
    InterviewSession,
    Turn,
    User,
    new_id,
)
from app.services import debrief, llm, rubric
from app.services import sessions as session_service
from app.services.debrief import Narrative

NOW = datetime(2026, 12, 12, 2, 0, 0)


class FakeNarrator:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[debrief.Report] = []

    def narrate(self, *, report, job_title):
        self.calls.append(report)
        if self.error is not None:
            raise self.error
        return Narrative(
            conclusions={"project_depth": "模型写的项目深度结论。"},
            comments={1: "模型写的逐题点评。"},
            actions=("模型动作一", "模型动作二", "模型动作三"),
        )


def _seed(db, *, status: str = "finished", incomplete: int = 0) -> InterviewSession:
    user = User(id=new_id(), email="debrief@example.com", email_verified_at=NOW, last_login_at=NOW)
    db.add(user)
    rubric.ensure_bundled(db)
    session = InterviewSession(
        id=new_id(),
        user_id=user.id,
        resume_snapshot={"id": "r-1", "name": "后端版", "direction": "后端"},
        job_snapshot={"id": "j-1", "title": "后端工程师", "company_enc": None, "jd_parsed": {}},
        mode="resume_job",
        status=status,
        round_budget=12,
        min_rounds=8,
        rounds_used=2,
        scoring_version="v1",
        quota_charged=1,
        current_question=None,
        current_point_idx=None,
        incomplete=incomplete,
        started_at=NOW,
        last_activity_at=NOW,
        ended_at=NOW,
        expires_at=NOW + timedelta(days=7),
    )
    db.add(session)
    db.flush()
    points = [
        AssessmentPoint(
            id=new_id(),
            session_id=session.id,
            idx=0,
            label="订单改造",
            dimension="project_depth",
            target_layers=3,
            layers_used=1,
            evidence_state="resolved",
        ),
        AssessmentPoint(
            id=new_id(),
            session_id=session.id,
            idx=1,
            label="缓存一致性",
            dimension="technical",
            target_layers=3,
            layers_used=1,
            evidence_state="pending",
        ),
        AssessmentPoint(
            id=new_id(),
            session_id=session.id,
            idx=2,
            label="跨团队协作",
            dimension="communication",
            target_layers=3,
            layers_used=0,
            evidence_state="pending",
        ),
        AssessmentPoint(
            id=new_id(),
            session_id=session.id,
            idx=3,
            label="容量规划",
            dimension="technical",
            target_layers=3,
            layers_used=0,
            evidence_state="pending",
        ),
    ]
    db.add_all(points)
    db.flush()
    turns = [
        Turn(
            id=new_id(),
            session_id=session.id,
            point_id=points[0].id,
            idx=1,
            question="订单系统怎么改的？",
            answer="我把订单链路拆成事件驱动，QPS 提升三倍。",
            quality="answered",
            dimension="project_depth",
            score=4,
            structure_score=3,
            evidence=["QPS 提升三倍"],
            insufficient=0,
            hint_used=0,
            created_at=NOW,
        ),
        Turn(
            id=new_id(),
            session_id=session.id,
            point_id=points[1].id,
            idx=2,
            question="缓存一致性怎么保证？",
            answer="用版本号加租约。",
            quality="answered",
            dimension="technical",
            score=2,
            structure_score=4,
            evidence=["用版本号加租约"],
            insufficient=0,
            hint_used=0,
            created_at=NOW,
        ),
    ]
    db.add_all(turns)
    db.commit()
    return session


def test_report_is_generated_once_and_reused(db) -> None:
    session = _seed(db)
    narrator = FakeNarrator()

    first = session_service.report_session(
        db, session.user_id, session.id, now=NOW, port=narrator
    )

    assert first.payload["narrative_source"] == "model"
    assert first.payload["scoring_version"] == "v1"
    assert first.payload["total"]["score"] == 3.2
    assert first.payload["dimensions"][0]["conclusion"].startswith("项目深度 4.0 分")
    assert "模型写的项目深度结论。" in first.payload["dimensions"][0]["conclusion"]
    assert first.payload["turns"][0]["comment"] == "模型写的逐题点评。"
    assert first.payload["actions"] == ["模型动作一", "模型动作二", "模型动作三"]
    assert first.payload["coverage"][0]["rounds"] == 1
    assert first.payload["insufficient_turns"] == []
    assert len(narrator.calls) == 1

    second = session_service.report_session(
        db, session.user_id, session.id, now=NOW, port=narrator
    )

    assert second.payload == first.payload
    assert len(narrator.calls) == 1
    assert len(db.scalars(select(DebriefReport)).all()) == 1


def test_model_failure_falls_back_to_a_basic_report_and_retries_later(db) -> None:
    session = _seed(db)
    failing = FakeNarrator(error=llm.LLMUnavailable())

    basic = session_service.report_session(
        db, session.user_id, session.id, now=NOW, port=failing
    )

    assert basic.payload["narrative_source"] == "basic"
    assert basic.payload["total"]["score"] == 3.2
    assert len(basic.payload["actions"]) == 3
    # 基础结论里也能看到维度分与引用原话，模型挂了不是空白页。
    project = basic.payload["dimensions"][0]
    assert project["evidence"][0]["quote"] == "QPS 提升三倍"

    working = FakeNarrator()
    upgraded = session_service.report_session(
        db, session.user_id, session.id, now=NOW, port=working
    )

    assert upgraded.payload["narrative_source"] == "model"
    assert len(working.calls) == 1


def test_ongoing_session_has_no_report_yet(db) -> None:
    session = _seed(db, status="ongoing")

    with pytest.raises(session_service.ReportNotReady) as caught:
        session_service.report_session(
            db, session.user_id, session.id, now=NOW, port=FakeNarrator()
        )

    assert caught.value.status_code == 409
    assert caught.value.code == "report_not_ready"


def test_abandoned_session_with_answers_is_reported_as_incomplete(db) -> None:
    session = _seed(db, status="abandoned")

    view = session_service.report_session(
        db, session.user_id, session.id, now=NOW, port=FakeNarrator()
    )

    assert view.payload["incomplete"] is True
    assert view.payload["session_status"] == "abandoned"
    assert view.payload["total"]["score"] is not None


def test_incomplete_session_is_marked_in_the_report(db) -> None:
    session = _seed(db, incomplete=1)

    view = session_service.report_session(
        db, session.user_id, session.id, now=NOW, port=FakeNarrator()
    )

    assert view.payload["incomplete"] is True
    assert view.payload["session_status"] == "finished"


def test_report_is_only_visible_to_its_owner(db) -> None:
    session = _seed(db)

    with pytest.raises(session_service.SessionNotFound):
        session_service.report_session(
            db, "someone-else", session.id, now=NOW, port=FakeNarrator()
        )
