"""面试会话的 HTTP 契约：开场扣额度、续答、结束下限、归属与额度耗尽。"""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import InterviewSession, User
from app.services import rubric, sessions
from app.services.interview_engine import PointPlan, TurnEvaluation
from app.services.jobs import create_job
from app.services.resumes import create_resume


class ApiPort:
    def __init__(self) -> None:
        self.evaluations: list[TurnEvaluation] = []
        self.questions: list[str] = []

    def plan(self, **kwargs):
        return (
            PointPlan("项目经历", "project_depth", 3),
            PointPlan("技术深度", "technical", 3),
            PointPlan("协作沟通", "communication", 3),
            PointPlan("系统设计", "technical", 3),
        )

    def ask(self, *, point, layer, history, state):
        if self.questions:
            return self.questions.pop(0)
        return f"问题 {len(history) + 1}"

    def evaluate(self, *, point, question, answer, rubric):
        if self.evaluations:
            return self.evaluations.pop(0)
        return TurnEvaluation(score=4, evidence=("候选人的原话",))

    def evaluate_closing(self, *, question, answer, rubric):
        return TurnEvaluation(structure_score=3, evidence=("收尾的原话",))


@pytest.fixture(autouse=True)
def _seed_rubric(db) -> None:
    rubric.ensure_bundled(db)


@pytest.fixture
def port(monkeypatch) -> ApiPort:
    scripted = ApiPort()
    monkeypatch.setattr(sessions, "default_port", lambda *_args, **_kwargs: scripted)
    return scripted


def _token(client: TestClient, email: str) -> str:
    sent = client.post("/api/auth/code", json={"email": email})
    code = sent.json()["debug_code"]
    verified = client.post("/api/auth/verify", json={"email": email, "code": code})
    return verified.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _archives(db, email: str) -> tuple[str, str]:
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    resume = create_resume(
        db,
        user.id,
        name="后端版",
        parsed={
            "basics": {"name": "张三", "phone": "13800138000"},
            "skills": ["Go"],
            "projects": [{"name": "订单系统", "summary": "事件驱动改造"}],
        },
    )
    job = create_job(
        db,
        user.id,
        company="北京字节跳动科技有限公司",
        title="后端工程师",
        jd_parsed={"responsibilities": ["负责交易链路"], "keywords": ["Go"]},
    )
    return resume.id, job.id


def _start(client: TestClient, token: str, resume_id: str, job_id: str, **extra):
    return client.post(
        "/api/sessions",
        json={"resume_id": resume_id, "job_id": job_id, "mode": "resume_job", **extra},
        headers=_headers(token),
    )


def test_start_returns_four_points_current_question_and_quota(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-api@example.com")
    resume_id, job_id = _archives(db, "session-api@example.com")

    response = _start(client, token, resume_id, job_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "ongoing"
    assert body["rounds_used"] == 0
    assert len(body["points"]) == 4
    assert body["current_question"]
    assert body["quota"]["remaining"] == 1
    assert body["resume"]["name"] == "后端版"
    assert body["job"]["company"] == "北京字节跳动科技有限公司"

    session = db.get(InterviewSession, body["id"])
    assert session is not None
    snapshot = json.dumps(session.resume_snapshot, ensure_ascii=False) + json.dumps(
        session.job_snapshot, ensure_ascii=False
    )
    assert "13800138000" not in snapshot
    assert "字节跳动" not in snapshot


def test_answer_too_short_does_not_count_a_round(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-short@example.com")
    resume_id, job_id = _archives(db, "session-short@example.com")
    session_id = _start(client, token, resume_id, job_id).json()["id"]

    response = client.post(
        f"/api/sessions/{session_id}/answer", json={"answer": "不知道"}, headers=_headers(token)
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["turn"]["quality"] == "too_short"
    assert body["session"]["rounds_used"] == 0
    assert body["session"]["current_point_idx"] == 1
    assert body["next_question"]


def test_answer_and_end_flow(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-flow@example.com")
    resume_id, job_id = _archives(db, "session-flow@example.com")
    session_id = _start(client, token, resume_id, job_id).json()["id"]

    answered = client.post(
        f"/api/sessions/{session_id}/answer",
        json={"answer": "我负责把订单链路拆成事件驱动，QPS 提升三倍。"},
        headers=_headers(token),
    )
    assert answered.status_code == 200, answered.text
    body = answered.json()
    assert body["turn"]["score"] == 4
    assert body["session"]["rounds_used"] == 1
    assert body["session"]["points"][0]["evidence_state"] == "resolved"

    too_early = client.post(f"/api/sessions/{session_id}/end", headers=_headers(token))
    assert too_early.status_code == 422
    assert too_early.json()["code"] == "rounds_below_minimum"
    assert too_early.json()["remaining_rounds"] == 7


def test_end_after_minimum_finishes(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-end@example.com")
    resume_id, job_id = _archives(db, "session-end@example.com")
    port.evaluations = [TurnEvaluation(insufficient=True)] * 12
    session_id = _start(client, token, resume_id, job_id).json()["id"]
    answer = "这是一个足够长但没有可引用证据的回答。"

    for _ in range(8):
        response = client.post(
            f"/api/sessions/{session_id}/answer",
            json={"answer": answer},
            headers=_headers(token),
        )
        assert response.status_code == 200, response.text

    ended = client.post(f"/api/sessions/{session_id}/end", headers=_headers(token))

    assert ended.status_code == 200, ended.text
    assert ended.json()["status"] == "finished"


def test_quota_exhausted_returns_429(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-quota@example.com")
    resume_id, job_id = _archives(db, "session-quota@example.com")
    assert _start(client, token, resume_id, job_id).status_code == 201
    assert _start(client, token, resume_id, job_id).status_code == 201

    response = _start(client, token, resume_id, job_id)

    assert response.status_code == 429
    assert response.json()["code"] == "quota_exhausted"
    assert response.json()["retry_after_seconds"] > 0


def test_session_belongs_to_its_owner(client: TestClient, db, port: ApiPort) -> None:
    owner = _token(client, "session-owner@example.com")
    stranger = _token(client, "session-stranger@example.com")
    resume_id, job_id = _archives(db, "session-owner@example.com")
    session_id = _start(client, owner, resume_id, job_id).json()["id"]

    assert client.get(f"/api/sessions/{session_id}", headers=_headers(stranger)).status_code == 404
    assert (
        client.post(
            f"/api/sessions/{session_id}/answer",
            json={"answer": "这是一个足够长的回答。"},
            headers=_headers(stranger),
        ).status_code
        == 404
    )


def test_session_endpoints_require_login(client: TestClient) -> None:
    assert client.get("/api/sessions/anything").status_code == 401


def test_job_only_mode_does_not_require_resume(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-jobonly@example.com")
    _, job_id = _archives(db, "session-jobonly@example.com")

    response = client.post(
        "/api/sessions",
        json={"job_id": job_id, "mode": "job_only"},
        headers=_headers(token),
    )

    assert response.status_code == 201, response.text
    assert response.json()["resume"] is None


def test_invalid_mode_is_rejected(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-mode@example.com")
    _, job_id = _archives(db, "session-mode@example.com")

    response = client.post(
        "/api/sessions",
        json={"job_id": job_id, "mode": "no_such_mode"},
        headers=_headers(token),
    )

    assert response.status_code == 422
