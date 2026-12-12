"""题库与刷题：30 道题、筛选、先答后看、会/不会、今日进度。

「先答后看」在这里是服务端保证而非前端隐藏：列表接口的响应里根本没有 `reference_points`，
要点只能从 `/practice/questions/{id}/points` 取。这样前端写错也不会把答案漏出去。

「今日」按应用时区算，不按 UTC：UTC 16:00 已经是北京的第二天，用 UTC 切天会让
「今天做了 3 题」在晚上零点前后算错一天。
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import settings
from app.models import Question, User
from app.services import practice


def _token(client: TestClient, email: str) -> str:
    sent = client.post("/api/auth/code", json={"email": email})
    assert sent.status_code == 200, sent.text
    code = sent.json()["debug_code"]
    verified = client.post("/api/auth/verify", json={"email": email, "code": code})
    assert verified.status_code == 200, verified.text
    return verified.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _user(db, email: str) -> str:
    user = User(email=email, email_verified_at=datetime.now(UTC).replace(tzinfo=None))
    db.add(user)
    db.commit()
    return user.id


@pytest.fixture(autouse=True)
def _bank(db):
    """每条用例前把 30 道题播种进去；`_clean_tables` 会在用例结束后清空。"""
    practice.ensure_bundled(db)
    yield


# --- 题库内容 -------------------------------------------------------------


def test_seed_publishes_thirty_questions(db) -> None:
    seeded = practice.list_questions(db)

    assert len(seeded) == 30
    kinds = [q.kind for q in seeded]
    assert kinds.count("bagu") == 18
    assert kinds.count("scenario") == 12  # 八股 : 场景 = 6 : 4


def test_seed_is_idempotent(db) -> None:
    practice.ensure_bundled(db)
    practice.ensure_bundled(db)

    assert db.execute(text("SELECT COUNT(*) FROM questions")).scalar_one() == 30


def test_every_question_has_direction_kind_difficulty_and_points(db) -> None:
    seeded = practice.list_questions(db)

    for question in seeded:
        assert question.direction in practice.DIRECTIONS, question.stem
        assert question.kind in practice.KINDS, question.stem
        assert 1 <= question.difficulty <= 3, question.stem
        assert question.stem.strip(), question.id
        points = practice.reference_points_of(question)
        assert len(points) >= 3, f"{question.id} 只有 {len(points)} 条要点"
        assert all(4 <= len(p) <= 60 for p in points), (question.id, points)


def test_questions_are_unique_by_stem(db) -> None:
    stems = [q.stem for q in practice.list_questions(db)]
    assert len(set(stems)) == 30


def test_backend_questions_outnumber_other_directions(db) -> None:
    seeded = practice.list_questions(db)

    backend = [q for q in seeded if q.direction == "backend"]
    assert len(backend) >= 18  # 目标用户以后端为主


# --- 筛选 -----------------------------------------------------------------


def test_list_filters_by_direction_kind_and_difficulty(db) -> None:
    backend = practice.list_questions(db, direction="backend")
    assert backend and all(q.direction == "backend" for q in backend)

    scenario = practice.list_questions(db, kind="scenario")
    assert len(scenario) == 12 and all(q.kind == "scenario" for q in scenario)

    hard = practice.list_questions(db, difficulty=3)
    assert hard and all(q.difficulty == 3 for q in hard)

    combined = practice.list_questions(db, direction="backend", kind="bagu", difficulty=2)
    assert combined
    assert all(
        q.direction == "backend" and q.kind == "bagu" and q.difficulty == 2 for q in combined
    )


def test_unknown_filter_value_returns_nothing_rather_than_everything(db) -> None:
    assert practice.list_questions(db, direction="android") == []


def test_inactive_question_is_not_listed(db) -> None:
    victim = practice.list_questions(db)[0]
    victim.active = 0
    db.commit()

    assert victim.id not in {q.id for q in practice.list_questions(db)}


# --- 先答后看 -------------------------------------------------------------


def test_list_payload_never_contains_reference_points(client: TestClient) -> None:
    token = _token(client, "points@example.com")

    response = client.get("/api/practice/questions", headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["items"]) == 30
    for item in body["items"]:
        assert "reference_points" not in item
        assert "points" not in item


def test_points_endpoint_returns_the_checklist(client: TestClient) -> None:
    token = _token(client, "points-detail@example.com")
    listing = client.get("/api/practice/questions", headers=_headers(token)).json()
    question_id = listing["items"][0]["id"]

    response = client.get(f"/api/practice/questions/{question_id}/points", headers=_headers(token))

    assert response.status_code == 200, response.text
    points = response.json()["points"]
    assert len(points) >= 3
    assert all(isinstance(p, str) and p.strip() for p in points)


def test_points_of_unknown_question_is_404(client: TestClient) -> None:
    token = _token(client, "points-404@example.com")

    response = client.get("/api/practice/questions/nope/points", headers=_headers(token))

    assert response.status_code == 404
    assert response.json()["code"] == "question_not_found"


# --- 会 / 不会 ------------------------------------------------------------


def test_record_known_and_unknown_writes_practice_records(db, client: TestClient) -> None:
    token = _token(client, "record@example.com")
    listing = client.get("/api/practice/questions", headers=_headers(token)).json()["items"]
    first, second = listing[0]["id"], listing[1]["id"]

    for question_id, result in ((first, "known"), (second, "unknown")):
        response = client.post(
            "/api/practice/records",
            json={"question_id": question_id, "result": result},
            headers=_headers(token),
        )
        assert response.status_code == 201, response.text

    stored = db.execute(text("SELECT result FROM practice_records")).scalars().all()
    assert sorted(stored) == ["known", "unknown"]


def test_record_rejects_unknown_question_and_bad_result(client: TestClient) -> None:
    token = _token(client, "record-bad@example.com")
    listing = client.get("/api/practice/questions", headers=_headers(token)).json()["items"]

    missing = client.post(
        "/api/practice/records",
        json={"question_id": "nope", "result": "known"},
        headers=_headers(token),
    )
    assert missing.status_code == 404

    bad = client.post(
        "/api/practice/records",
        json={"question_id": listing[0]["id"], "result": "maybe"},
        headers=_headers(token),
    )
    assert bad.status_code == 422


def test_recent_records_can_be_reviewed(client: TestClient) -> None:
    token = _token(client, "history@example.com")
    listing = client.get("/api/practice/questions", headers=_headers(token)).json()["items"]
    client.post(
        "/api/practice/records",
        json={"question_id": listing[0]["id"], "result": "unknown"},
        headers=_headers(token),
    )

    response = client.get("/api/practice/records", headers=_headers(token))

    assert response.status_code == 200, response.text
    items = response.json()["items"]
    assert items[0]["result"] == "unknown"
    assert items[0]["stem"] == listing[0]["stem"]


def test_records_are_scoped_to_the_owner(client: TestClient) -> None:
    owner = _token(client, "owner@example.com")
    other = _token(client, "other@example.com")
    listing = client.get("/api/practice/questions", headers=_headers(owner)).json()["items"]
    client.post(
        "/api/practice/records",
        json={"question_id": listing[0]["id"], "result": "known"},
        headers=_headers(owner),
    )

    assert client.get("/api/practice/records", headers=_headers(other)).json()["items"] == []


# --- 今日进度 -------------------------------------------------------------


def test_progress_counts_only_today(db) -> None:
    user_id = _user(db, "progress@example.com")
    seeded = practice.list_questions(db)
    now = datetime.now(UTC).replace(tzinfo=None)

    practice.record_result(db, user_id, seeded[0].id, "known", now=now)
    practice.record_result(db, user_id, seeded[1].id, "unknown", now=now)
    practice.record_result(db, user_id, seeded[2].id, "known", now=now - timedelta(days=1))

    progress = practice.progress_today(db, user_id, now=now)

    assert progress.done == 2
    assert progress.target == settings.practice_daily_target
    assert progress.remaining == max(progress.target - 2, 0)


def test_progress_counts_questions_not_clicks(db) -> None:
    """同一道题今天标两次（先不会、再会）仍是一道——进度数的是题，不是点击。"""
    user_id = _user(db, "clicks@example.com")
    seeded = practice.list_questions(db)
    now = datetime.now(UTC).replace(tzinfo=None)

    practice.record_result(db, user_id, seeded[0].id, "unknown", now=now)
    practice.record_result(db, user_id, seeded[0].id, "known", now=now)

    assert practice.progress_today(db, user_id, now=now).done == 1
    # 记录本身是流水，两条都留着
    assert len(practice.recent_records(db, user_id)) == 2


def test_progress_resets_across_the_day_boundary(db) -> None:
    user_id = _user(db, "boundary@example.com")
    seeded = practice.list_questions(db)

    # 北京 23:59 与次日 00:01，在 UTC 里只差两分钟，但分属两天
    late = datetime(2026, 12, 11, 15, 59, tzinfo=UTC).replace(tzinfo=None)
    early = datetime(2026, 12, 11, 16, 1, tzinfo=UTC).replace(tzinfo=None)

    practice.record_result(db, user_id, seeded[0].id, "known", now=late)

    assert practice.progress_today(db, user_id, now=late).done == 1
    assert practice.progress_today(db, user_id, now=early).done == 0


def test_progress_is_zero_for_a_new_user(db) -> None:
    user_id = _user(db, "fresh@example.com")

    progress = practice.progress_today(db, user_id)

    assert progress.done == 0
    assert progress.remaining == progress.target


def test_progress_endpoint_reports_target_and_done(client: TestClient) -> None:
    token = _token(client, "progress-api@example.com")
    listing = client.get("/api/practice/questions", headers=_headers(token)).json()["items"]
    client.post(
        "/api/practice/records",
        json={"question_id": listing[0]["id"], "result": "known"},
        headers=_headers(token),
    )

    response = client.get("/api/practice/progress", headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["done"] == 1
    assert body["target"] == settings.practice_daily_target
    assert body["date"] == practice.local_today().isoformat()


def test_content_rejects_too_many_or_too_few_points() -> None:
    base = {
        "id": "q-x",
        "direction": "backend",
        "kind": "bagu",
        "difficulty": 1,
        "stem": "题面",
    }

    too_many = {**base, "reference_points": [f"要点第 {i} 条" for i in range(6)]}
    with pytest.raises(practice.InvalidQuestionContent, match="要点"):
        practice._validate_item(too_many)

    too_few = {**base, "reference_points": ["只有一条要点"]}
    with pytest.raises(practice.InvalidQuestionContent, match="要点"):
        practice._validate_item(too_few)


def test_content_rejects_bool_difficulty() -> None:
    """`True in (1, 2, 3)` 为真；JSON 里写 true 不算难度 1。"""
    item = {
        "id": "q-y",
        "direction": "backend",
        "kind": "bagu",
        "difficulty": True,
        "stem": "题面",
        "reference_points": ["第一条要点", "第二条要点", "第三条要点"],
    }

    with pytest.raises(practice.InvalidQuestionContent, match="难度"):
        practice._validate_item(item)


# --- 空状态 ---------------------------------------------------------------


def test_empty_filter_keeps_total_so_the_ui_can_tell_the_two_cases_apart(
    client: TestClient,
) -> None:
    token = _token(client, "empty-filter@example.com")

    response = client.get(
        "/api/practice/questions", params={"direction": "android"}, headers=_headers(token)
    )

    body = response.json()
    assert body["items"] == []
    assert body["total"] == 30  # 题库有题，只是筛不到
    assert body["count"] == 0


def test_empty_bank_reports_zero_total(db, client: TestClient) -> None:
    db.query(Question).delete()
    db.commit()
    token = _token(client, "empty-bank@example.com")

    response = client.get("/api/practice/questions", headers=_headers(token))

    # 没有题时是「题目不足」，不是「筛选无结果」——两者要给不同的空状态文案
    body = response.json()
    assert body["total"] == 0
    assert body["items"] == []
