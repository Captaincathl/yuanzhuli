"""面试会话的 HTTP 契约：开场扣额度、续答、结束下限、归属与额度耗尽。"""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import InterviewSession, User
from app.services import llm, rubric, sessions
from app.services.interview_engine import PointPlan, TurnEvaluation
from app.services.jobs import create_job
from app.services.resumes import create_resume


class ApiPort:
    def __init__(self) -> None:
        self.evaluations: list[TurnEvaluation] = []
        self.questions: list[str] = []
        self.stream_errors: list[Exception] = []
        self.plan_errors: list[Exception] = []
        self.hints: list[str] = []

    def plan(self, **kwargs):
        if self.plan_errors:
            raise self.plan_errors.pop(0)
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

    def ask_stream(self, *, point, layer, history, state):
        if self.stream_errors:
            raise self.stream_errors.pop(0)
        question = self.ask(point=point, layer=layer, history=history, state=state)
        for start in range(0, len(question), 3):
            yield question[start : start + 3]

    def hint(self, *, point, question, layer):
        if self.hints:
            return self.hints.pop(0)
        return "可以从取舍和指标这两个方向想想。"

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


def _open(
    client: TestClient, token: str, resume_id: str, job_id: str, **extra
) -> dict:
    """开场（第一题延后）→ 流式取第一题，返回 start 的响应体。"""
    started = _start(client, token, resume_id, job_id, **extra).json()
    _stream(client, token, f"/api/sessions/{started['id']}/question")
    return started


def _stream(client: TestClient, token: str, path: str, payload: dict | None = None) -> dict:
    response = client.post(path, json=payload or {}, headers=_headers(token))
    assert response.status_code == 200, response.text
    events = _events(response.text)
    summary: dict = {"events": events}
    for name, data in events:
        if name == "turn.accepted":
            summary["turn"] = data["turn"]
            summary["session"] = data["session"]
        elif name in {"question.done", "session.finished"}:
            summary["session"] = data["session"]
            summary["next_question"] = data.get("question")
        elif name == "error":
            summary["error"] = data
    return summary


def _answer(client: TestClient, token: str, session_id: str, answer: str) -> dict:
    return _stream(
        client, token, f"/api/sessions/{session_id}/answer", {"answer": answer}
    )


def test_start_returns_four_points_and_defers_the_first_question(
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
    # 第一题走面试间的 SSE，不在开场响应里同步生成。
    assert body["current_question"] is None
    assert body["quota"]["remaining"] == 1
    assert body["resume"]["name"] == "后端版"
    assert body["job"]["company"] == "北京字节跳动科技有限公司"

    first = _stream(client, token, f"/api/sessions/{body['id']}/question")
    assert first["next_question"]
    assert first["session"]["current_question"] == first["next_question"]
    assert [name for name, _ in first["events"]][0] == "question.delta"
    assert [name for name, _ in first["events"]][-1] == "question.done"

    session = db.get(InterviewSession, body["id"])
    assert session is not None
    snapshot = json.dumps(session.resume_snapshot, ensure_ascii=False) + json.dumps(
        session.job_snapshot, ensure_ascii=False
    )
    assert "13800138000" not in snapshot
    assert "字节跳动" not in snapshot


def test_answer_too_short_stays_on_the_same_question(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-short@example.com")
    resume_id, job_id = _archives(db, "session-short@example.com")
    session_id = _open(client, token, resume_id, job_id)["id"]
    question = client.get(f"/api/sessions/{session_id}", headers=_headers(token)).json()[
        "current_question"
    ]

    body = _answer(client, token, session_id, "不知道")

    assert body["turn"]["quality"] == "too_short"
    assert body["session"]["rounds_used"] == 0
    assert body["session"]["current_point_idx"] == 0
    assert body["next_question"] == question
    assert [name for name, _ in body["events"]].count("score.pending") == 0


def test_answer_streams_turn_then_question_deltas_in_order(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-sse@example.com")
    resume_id, job_id = _archives(db, "session-sse@example.com")
    session_id = _open(client, token, resume_id, job_id)["id"]
    port.questions = ["下一题：说说你做的取舍？"]

    body = _answer(client, token, session_id, "我负责把订单链路拆成事件驱动，QPS 提升三倍。")

    names = [name for name, _ in body["events"]]
    assert names[0] == "turn.accepted"
    assert names[1] == "score.pending"
    assert names[-1] == "question.done"
    assert "question.delta" in names
    deltas = "".join(
        data["text"] for name, data in body["events"] if name == "question.delta"
    )
    assert deltas == "下一题：说说你做的取舍？"
    assert body["next_question"] == deltas
    assert body["turn"]["score"] == 4
    assert body["session"]["rounds_used"] == 1
    assert body["session"]["points"][0]["evidence_state"] == "resolved"


def test_skip_records_insufficient_without_score_and_advances(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-skip@example.com")
    resume_id, job_id = _archives(db, "session-skip@example.com")
    session_id = _open(client, token, resume_id, job_id)["id"]

    body = _stream(client, token, f"/api/sessions/{session_id}/skip")

    assert body["turn"]["quality"] == "skipped"
    assert body["turn"]["insufficient"] is True
    assert body["turn"]["score"] is None
    assert body["session"]["rounds_used"] == 1
    assert body["session"]["points"][0]["layers_used"] == 1
    assert body["session"]["points"][0]["evidence_state"] == "pending"
    assert body["next_question"]
    assert [name for name, _ in body["events"]].count("score.pending") == 0


def test_hint_is_returned_and_kept_for_the_current_question(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-hint@example.com")
    resume_id, job_id = _archives(db, "session-hint@example.com")
    port.hints = ["可以从取舍和可观测性两个方向展开。"]
    session_id = _open(client, token, resume_id, job_id)["id"]

    response = client.post(f"/api/sessions/{session_id}/hint", headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["hint"] == "可以从取舍和可观测性两个方向展开。"
    assert body["session"]["current_hint"] == body["hint"]
    assert body["session"]["hint_used"] is True

    # 提示不改变轮次，也不生成新题。
    refreshed = client.get(f"/api/sessions/{session_id}", headers=_headers(token)).json()
    assert refreshed["rounds_used"] == 0
    assert refreshed["current_hint"] == body["hint"]

    # 答完这一轮后提示清空，轮次记录 hint_used。
    answered = _answer(client, token, session_id, "我负责把订单链路拆成事件驱动，QPS 提升三倍。")
    assert answered["turn"]["hint_used"] is True
    assert answered["session"]["current_hint"] is None


def test_question_retry_only_regenerates_the_question(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-retry@example.com")
    resume_id, job_id = _archives(db, "session-retry@example.com")
    session_id = _open(client, token, resume_id, job_id)["id"]
    port.stream_errors = [TimeoutError("upstream timed out")]

    failed = _answer(client, token, session_id, "我负责把订单链路拆成事件驱动，QPS 提升三倍。")

    assert failed["error"]["retryable"] is True
    # 这一轮已经落库，失败只影响下一题。
    assert failed["session"]["rounds_used"] == 1
    assert failed["session"]["current_question"] is None

    retried = _stream(client, token, f"/api/sessions/{session_id}/question")

    assert retried.get("error") is None
    assert retried["next_question"]
    assert retried["session"]["rounds_used"] == 1
    assert retried["session"]["current_question"] == retried["next_question"]


def test_overview_lists_ongoing_sessions_without_recharging_quota(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-overview@example.com")
    resume_id, job_id = _archives(db, "session-overview@example.com")
    session_id = _open(client, token, resume_id, job_id)["id"]

    overview = client.get("/api/sessions/overview", headers=_headers(token))

    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert [item["id"] for item in body["ongoing"]] == [session_id]
    assert body["quota"]["remaining"] == 1
    # 回到同一场不扣额度，也不再生成新场次。
    resumed = client.get(f"/api/sessions/{session_id}", headers=_headers(token))
    assert resumed.status_code == 200
    after = client.get("/api/sessions/overview", headers=_headers(token)).json()
    assert after["quota"]["remaining"] == 1
    assert len(after["ongoing"]) == 1


def test_answer_and_end_flow(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-flow@example.com")
    resume_id, job_id = _archives(db, "session-flow@example.com")
    session_id = _open(client, token, resume_id, job_id)["id"]

    body = _answer(
        client, token, session_id, "我负责把订单链路拆成事件驱动，QPS 提升三倍。"
    )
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
    session_id = _open(client, token, resume_id, job_id)["id"]
    answer = "这是一个足够长但没有可引用证据的回答。"

    for _ in range(8):
        body = _answer(client, token, session_id, answer)
        assert body.get("error") is None, body.get("error")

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
    session_id = _open(client, owner, resume_id, job_id)["id"]

    assert client.get(f"/api/sessions/{session_id}", headers=_headers(stranger)).status_code == 404
    assert (
        client.post(
            f"/api/sessions/{session_id}/answer",
            json={"answer": "这是一个足够长的回答。"},
            headers=_headers(stranger),
        ).status_code
        == 404
    )


def test_failed_start_does_not_burn_quota(client: TestClient, db, port: ApiPort) -> None:
    token = _token(client, "session-startfail@example.com")
    resume_id, job_id = _archives(db, "session-startfail@example.com")
    port.plan_errors = [llm.LLMUnavailable()]

    response = _start(client, token, resume_id, job_id)

    assert response.status_code == 503
    overview = client.get("/api/sessions/overview", headers=_headers(token)).json()
    assert overview["quota"]["remaining"] == 2
    assert overview["ongoing"] == []


def test_overview_settles_an_idle_session_instead_of_offering_resume(
    client: TestClient, db, port: ApiPort
) -> None:
    token = _token(client, "session-idle@example.com")
    resume_id, job_id = _archives(db, "session-idle@example.com")
    session_id = _open(client, token, resume_id, job_id)["id"]
    session = db.get(InterviewSession, session_id)
    assert session is not None
    session.rounds_used = session.min_rounds
    session.last_activity_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=11)
    db.commit()

    body = client.get("/api/sessions/overview", headers=_headers(token)).json()

    assert body["ongoing"] == []
    db.expire_all()
    assert db.get(InterviewSession, session_id).status == "finished"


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
