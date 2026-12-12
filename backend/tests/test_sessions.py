"""会话编排的缝：快照、扣额度、逐轮落库、续答、过期与收尾。"""

import json
from datetime import datetime, timedelta

import pytest

from app.models import AssessmentPoint, InterviewSession, Turn, User, new_id, utcnow
from app.services import interview_engine as engine
from app.services import quota, rubric, sessions
from app.services.interview_engine import PointPlan, TurnEvaluation
from app.services.jobs import create_job
from app.services.quota import QuotaExhausted
from app.services.resumes import create_resume

NOW = datetime(2026, 12, 12, 2, 0, 0)  # 上海 10:00


class ScriptedPort:
    def __init__(
        self,
        *,
        plans=None,
        evaluations=None,
        questions=None,
    ) -> None:
        self.plans = plans or [
            PointPlan("项目经历", "project_depth", 3),
            PointPlan("技术深度", "technical", 3),
            PointPlan("协作沟通", "communication", 3),
            PointPlan("系统设计", "technical", 3),
        ]
        self.evaluations = list(evaluations or [])
        self.questions = list(questions or [])
        self.plan_calls: list[dict] = []
        self.eval_calls: list[dict] = []
        self.ask_calls: list[dict] = []

    def plan(self, **kwargs):
        self.plan_calls.append(kwargs)
        return tuple(self.plans)

    def ask(self, *, point, layer, history, state):
        self.ask_calls.append({"point": point, "layer": layer})
        if self.questions:
            return self.questions.pop(0)
        return f"问题 {len(self.ask_calls)}"

    def evaluate(self, *, point, question, answer, rubric):
        self.eval_calls.append({"point": point, "answer": answer})
        if self.evaluations:
            return self.evaluations.pop(0)
        return TurnEvaluation(quality="answered", score=4, evidence=("候选人的原话",))

    def evaluate_closing(self, *, question, answer, rubric):
        return TurnEvaluation(quality="answered", structure_score=3, evidence=("收尾的原话",))


def _make_user(db, email: str = "session@example.com") -> User:
    user = User(id=new_id(), email=email, email_verified_at=utcnow(), last_login_at=utcnow())
    db.add(user)
    db.commit()
    rubric.ensure_bundled(db)
    return user


def _archives(db, user):
    resume = create_resume(
        db,
        user.id,
        name="后端版",
        direction="后端",
        parsed={
            "basics": {"name": "张三", "phone": "13800138000"},
            "skills": ["Go", "MySQL"],
            "projects": [{"name": "订单系统", "summary": "事件驱动改造"}],
        },
        now=NOW,
    )
    job = create_job(
        db,
        user.id,
        company="北京字节跳动科技有限公司",
        title="后端工程师",
        jd_text="负责交易链路，要求熟悉 Go。",
        jd_parsed={
            "responsibilities": ["负责交易链路"],
            "requirements": ["熟悉 Go"],
            "keywords": ["Go"],
        },
        now=NOW,
    )
    return resume, job


def test_create_session_charges_once_and_freezes_snapshots(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort(questions=["先讲讲订单系统"])

    view = sessions.create_session(
        db,
        user.id,
        job_id=job.id,
        resume_id=resume.id,
        now=NOW,
        port=port,
    )

    assert view.session.status == "ongoing"
    assert view.session.rounds_used == 0
    assert view.session.current_question == "先讲讲订单系统"
    assert len(view.points) == 4
    assert view.session.scoring_version == "v1"
    assert quota.remaining_interviews(db, user.id, now=NOW) == 1

    snapshot = json.dumps(view.session.resume_snapshot, ensure_ascii=False)
    job_snapshot = json.dumps(view.session.job_snapshot, ensure_ascii=False)
    assert "13800138000" not in snapshot
    assert "张三" not in snapshot
    assert "[姓名_1]" in snapshot
    assert "字节跳动" not in job_snapshot
    assert view.session.job_snapshot["company_enc"]


def test_answer_persists_the_turn_and_advances_the_point(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort(
        evaluations=[TurnEvaluation(score=4, structure_score=4, evidence=("我做了事件驱动改造",))]
    )
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )

    result = sessions.answer_session(
        db,
        user.id,
        view.session.id,
        "我负责把订单链路拆成事件驱动，QPS 提升三倍。",
        now=NOW,
        port=port,
    )

    assert result.turn.quality == "answered"
    assert result.turn.score == 4
    assert result.turn.evidence == ["我做了事件驱动改造"]
    assert result.session.rounds_used == 1
    assert result.points[0].layers_used == 1
    assert result.points[0].evidence_state == "resolved"
    assert result.session.current_point_idx == 1
    assert result.next_question
    assert db.query(Turn).filter(Turn.session_id == view.session.id).count() == 1
    assert quota.remaining_interviews(db, user.id, now=NOW) == 1


def test_too_short_answer_does_not_increase_rounds_or_layer(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort()
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )
    question = view.session.current_question

    result = sessions.answer_session(
        db, user.id, view.session.id, "不知道", now=NOW, port=port
    )

    assert result.turn.quality == "too_short"
    assert result.session.rounds_used == 0
    assert result.points[0].layers_used == 0
    # 原地提示：不换考核点、也不换题。
    assert result.session.current_point_idx == 0
    assert result.session.current_question == question
    assert port.eval_calls == []


def test_answering_a_finished_session_is_rejected(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort()
    sessions.create_session(
        db,
        user.id,
        job_id=job.id,
        resume_id=resume.id,
        mode="resume_job",
        now=NOW,
        port=port,
    )
    # 先走完快速场
    quick = sessions.create_session(
        db,
        user.id,
        job_id=job.id,
        resume_id=resume.id,
        strength="quick",
        now=NOW,
        port=port,
    )
    answer = "这是一个足够长的回答，包含具体做法和结果。"
    for _ in range(6):
        sessions.answer_session(db, user.id, quick.session.id, answer, now=NOW, port=port)

    with pytest.raises(engine.SessionNotOngoing):
        sessions.answer_session(db, user.id, quick.session.id, answer, now=NOW, port=port)


def test_end_below_minimum_is_rejected_and_end_after_minimum_finishes(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    insufficient = TurnEvaluation(quality="answered", insufficient=True)
    port = ScriptedPort(evaluations=[insufficient] * 12)
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )
    answer = "这是一个足够长但没有任何可引用证据的回答。"

    for _ in range(3):
        sessions.answer_session(db, user.id, view.session.id, answer, now=NOW, port=port)

    with pytest.raises(engine.RoundsBelowMinimum):
        sessions.end_session(db, user.id, view.session.id, now=NOW)

    for _ in range(5):
        sessions.answer_session(db, user.id, view.session.id, answer, now=NOW, port=port)

    finished = sessions.end_session(db, user.id, view.session.id, now=NOW)
    assert finished.session.status == "finished"
    assert finished.session.ended_at is not None


def test_quota_exhausted_blocks_a_new_session(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort()
    sessions.create_session(db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port)
    sessions.create_session(db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port)

    with pytest.raises(QuotaExhausted):
        sessions.create_session(
            db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
        )


def test_idle_timeout_finishes_after_the_minimum_and_marks_incomplete(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    insufficient = TurnEvaluation(quality="answered", insufficient=True)
    port = ScriptedPort(evaluations=[insufficient] * 12)
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )
    answer = "这是一个足够长但没有任何可引用证据的回答。"
    for _ in range(8):
        sessions.answer_session(db, user.id, view.session.id, answer, now=NOW, port=port)

    later = NOW + timedelta(minutes=11)
    settled = sessions.get_session(db, user.id, view.session.id, now=later)

    assert settled.session.status == "finished"
    assert settled.session.incomplete == 1


def test_expired_ongoing_session_becomes_abandoned_below_the_minimum(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort()
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )

    later = NOW + timedelta(days=8)
    settled = sessions.get_session(db, user.id, view.session.id, now=later)

    assert settled.session.status == "abandoned"
    assert settled.session.current_question is None


def test_expired_session_after_the_minimum_is_finished_incomplete(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    insufficient = TurnEvaluation(quality="answered", insufficient=True)
    port = ScriptedPort(evaluations=[insufficient] * 12)
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )
    answer = "这是一个足够长但没有任何可引用证据的回答。"
    for _ in range(8):
        sessions.answer_session(db, user.id, view.session.id, answer, now=NOW, port=port)

    settled = sessions.get_session(
        db, user.id, view.session.id, now=NOW + timedelta(days=8)
    )

    assert settled.session.status == "finished"
    assert settled.session.incomplete == 1


def test_expire_stale_sessions_sweeps_abandoned(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort()
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )

    count = sessions.expire_stale_sessions(db, now=NOW + timedelta(days=8))

    assert count == 1
    assert db.get(InterviewSession, view.session.id).status == "abandoned"


def test_expire_stale_sessions_finishes_sessions_that_reached_the_minimum(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    insufficient = TurnEvaluation(quality="answered", insufficient=True)
    port = ScriptedPort(evaluations=[insufficient] * 12)
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )
    answer = "这是一个足够长但没有任何可引用证据的回答。"
    for _ in range(8):
        sessions.answer_session(db, user.id, view.session.id, answer, now=NOW, port=port)

    count = sessions.expire_stale_sessions(db, now=NOW + timedelta(days=8))

    assert count == 1
    row = db.get(InterviewSession, view.session.id)
    assert row.status == "finished"
    assert row.incomplete == 1


def test_snapshots_can_be_read_back_for_the_engine(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    port = ScriptedPort()
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=port
    )

    resume_context = sessions._resume_context(view.session.resume_snapshot)
    job_context = sessions._job_context(view.session.job_snapshot)

    assert resume_context["parsed"]["basics"]["name"] == "[姓名_1]"
    assert "secrets_enc" not in view.session.resume_snapshot
    assert job_context["company"] == "北京字节跳动科技有限公司"
    assert job_context["title"] == "后端工程师"


def test_job_only_mode_does_not_need_a_resume(db) -> None:
    user = _make_user(db)
    _, job = _archives(db, user)
    port = ScriptedPort()

    view = sessions.create_session(
        db,
        user.id,
        job_id=job.id,
        mode="job_only",
        now=NOW,
        port=port,
    )

    assert view.session.mode == "job_only"
    assert view.session.resume_snapshot is None


def test_points_are_persisted_with_targets_and_order(db) -> None:
    user = _make_user(db)
    resume, job = _archives(db, user)
    view = sessions.create_session(
        db, user.id, job_id=job.id, resume_id=resume.id, now=NOW, port=ScriptedPort()
    )

    rows = db.query(AssessmentPoint).filter(AssessmentPoint.session_id == view.session.id).all()
    assert [row.idx for row in rows] == [0, 1, 2, 3]
    assert [row.target_layers for row in rows] == [3, 3, 3, 3]
