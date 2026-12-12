"""复盘报告的 HTTP 契约：只能看结束的场次、只给本人、模型挂了也有基础结论。"""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import InterviewSession, User
from app.services import debrief, llm, rubric, sessions
from app.services.interview_engine import PointPlan, TurnEvaluation
from app.services.jobs import create_job
from app.services.resumes import create_resume


class ApiPort:
    def plan(self, **kwargs):
        return (
            PointPlan("项目经历", "project_depth", 3),
            PointPlan("技术深度", "technical", 3),
            PointPlan("协作沟通", "communication", 3),
            PointPlan("系统设计", "technical", 3),
        )

    def ask(self, *, point, layer, history, state):
        return f"问题 {len(history) + 1}"

    def ask_stream(self, *, point, layer, history, state):
        question = self.ask(point=point, layer=layer, history=history, state=state)
        for start in range(0, len(question), 3):
            yield question[start : start + 3]

    def hint(self, *, point, question, layer):
        return "可以从取舍和指标两个方向想想。"

    def evaluate(self, *, point, question, answer, rubric):
        return TurnEvaluation(score=4, structure_score=3, evidence=("我把 QPS 提升了三倍",))

    def evaluate_closing(self, *, question, answer, rubric):
        return TurnEvaluation(structure_score=4, evidence=("收尾时说清了复盘",))


class FakeNarrator:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    def narrate(self, *, report, job_title):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return debrief.Narrative(
            conclusions={item.dimension: f"模型结论：{item.label}" for item in report.dimensions},
            comments={turn.idx: "模型点评" for turn in report.turns},
            actions=("模型动作一", "模型动作二", "模型动作三"),
        )


@pytest.fixture(autouse=True)
def _seed_rubric(db) -> None:
    rubric.ensure_bundled(db)


@pytest.fixture
def port(monkeypatch) -> ApiPort:
    scripted = ApiPort()
    monkeypatch.setattr(sessions, "default_port", lambda db, user_id: scripted)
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
        parsed={"skills": ["Go"], "projects": [{"name": "订单系统"}]},
    )
    job = create_job(
        db,
        user.id,
        company="北京字节跳动科技有限公司",
        title="后端工程师",
        jd_parsed={"keywords": ["Go"]},
    )
    return resume.id, job.id


def _events(text: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    name = ""
    data: list[str] = []
    for line in text.splitlines():
        if line.startswith("event:"):
            name = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data.append(line[len("data:") :].strip())
        elif not line.strip() and name:
            events.append((name, json.loads("\n".join(data))))
            name, data = "", []
    return events


def _stream(client: TestClient, token: str, path: str, payload: dict | None = None) -> dict:
    response = client.post(path, json=payload or {}, headers=_headers(token))
    assert response.status_code == 200, response.text
    events = _events(response.text)
    summary: dict = {"events": events}
    for name, data in events:
        if name in {"turn.accepted", "question.done", "session.finished"}:
            summary["session"] = data["session"]
        if name == "question.done":
            summary["next_question"] = data.get("question")
    return summary


def _finished_session(client: TestClient, token: str, resume_id: str, job_id: str) -> str:
    started = client.post(
        "/api/sessions",
        json={"resume_id": resume_id, "job_id": job_id, "mode": "resume_job"},
        headers=_headers(token),
    ).json()
    session_id = started["id"]
    _stream(client, token, f"/api/sessions/{session_id}/question")
    for _ in range(8):
        body = _stream(
            client,
            token,
            f"/api/sessions/{session_id}/answer",
            {"answer": "我负责把订单链路拆成事件驱动，QPS 提升三倍。"},
        )
        if body["session"]["status"] == "finished":
            break
    return session_id


def test_report_returns_dimensions_coverage_and_actions(
    client: TestClient, db, port: ApiPort, monkeypatch
) -> None:
    token = _token(client, "report@example.com")
    resume_id, job_id = _archives(db, "report@example.com")
    narrator = FakeNarrator()
    monkeypatch.setattr(
        sessions, "default_debrief_port", lambda db, user_id: narrator
    )
    session_id = _finished_session(client, token, resume_id, job_id)

    response = client.get(f"/api/sessions/{session_id}/report", headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scoring_version"] == "v1"
    assert body["session"]["status"] == "finished"
    assert len(body["dimensions"]) == 3
    project = next(item for item in body["dimensions"] if item["dimension"] == "project_depth")
    assert project["score"] == 4.0
    assert project["evidence"][0]["round"] == 1
    assert "我把 QPS 提升了三倍" in project["evidence"][0]["quote"]
    assert len(body["coverage"]) == 4
    assert body["coverage"][0]["rounds"] >= 1
    assert body["coverage"][0]["resolved"] is True
    assert len(body["actions"]) == 3
    assert body["actions"][0] == "模型动作一"
    assert body["turns"][0]["comment"] == "模型点评"
    assert narrator.calls == 1

    # 回看不重复调用模型。
    again = client.get(f"/api/sessions/{session_id}/report", headers=_headers(token))
    assert again.status_code == 200
    assert again.json()["actions"] == body["actions"]
    assert narrator.calls == 1


def test_report_falls_back_to_basic_conclusions_when_the_model_is_down(
    client: TestClient, db, port: ApiPort, monkeypatch
) -> None:
    token = _token(client, "report-down@example.com")
    resume_id, job_id = _archives(db, "report-down@example.com")
    monkeypatch.setattr(
        sessions,
        "default_debrief_port",
        lambda db, user_id: FakeNarrator(error=llm.LLMUnavailable()),
    )
    session_id = _finished_session(client, token, resume_id, job_id)

    response = client.get(f"/api/sessions/{session_id}/report", headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["narrative_source"] == "basic"
    assert body["total"]["score"] is not None
    assert len(body["actions"]) == 3
    assert all(item["conclusion"] for item in body["dimensions"])
    assert body["turns"][0]["comment"]


def test_report_is_not_ready_for_an_ongoing_session(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "report-ongoing@example.com")
    resume_id, job_id = _archives(db, "report-ongoing@example.com")
    started = client.post(
        "/api/sessions",
        json={"resume_id": resume_id, "job_id": job_id, "mode": "resume_job"},
        headers=_headers(token),
    ).json()

    response = client.get(f"/api/sessions/{started['id']}/report", headers=_headers(token))

    assert response.status_code == 409
    assert response.json()["code"] == "report_not_ready"
    assert response.json()["remaining_rounds"] == 8


def test_report_is_not_available_for_an_abandoned_session(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "report-abandoned@example.com")
    resume_id, job_id = _archives(db, "report-abandoned@example.com")
    started = client.post(
        "/api/sessions",
        json={"resume_id": resume_id, "job_id": job_id, "mode": "resume_job"},
        headers=_headers(token),
    ).json()
    session = db.get(InterviewSession, started["id"])
    assert session is not None
    session.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)
    db.commit()

    response = client.get(f"/api/sessions/{started['id']}/report", headers=_headers(token))

    assert response.status_code == 409
    assert response.json()["code"] == "report_unavailable"


def test_report_is_only_visible_to_its_owner(
    client: TestClient, db, port: ApiPort, monkeypatch
) -> None:
    owner = _token(client, "report-owner@example.com")
    stranger = _token(client, "report-stranger@example.com")
    resume_id, job_id = _archives(db, "report-owner@example.com")
    monkeypatch.setattr(
        sessions, "default_debrief_port", lambda db, user_id: FakeNarrator()
    )
    session_id = _finished_session(client, owner, resume_id, job_id)

    response = client.get(f"/api/sessions/{session_id}/report", headers=_headers(stranger))

    assert response.status_code == 404


def test_overview_lists_finished_sessions_for_review(
    client: TestClient, db, port: ApiPort, monkeypatch
) -> None:
    token = _token(client, "report-recent@example.com")
    resume_id, job_id = _archives(db, "report-recent@example.com")
    monkeypatch.setattr(
        sessions, "default_debrief_port", lambda db, user_id: FakeNarrator()
    )
    session_id = _finished_session(client, token, resume_id, job_id)

    overview = client.get("/api/sessions/overview", headers=_headers(token)).json()

    assert overview["ongoing"] == []
    assert [item["id"] for item in overview["recent"]] == [session_id]


def test_report_requires_login(client: TestClient) -> None:
    assert client.get("/api/sessions/anything/report").status_code == 401
