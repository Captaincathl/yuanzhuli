"""简历档案的 HTTP 契约：登录归属、上限 409、默认唯一、复制、软删除。"""

from fastapi.testclient import TestClient

from app.config import settings


def _token(client: TestClient, email: str) -> str:
    sent = client.post("/api/auth/code", json={"email": email})
    assert sent.status_code == 200, sent.text
    code = sent.json()["debug_code"]
    verified = client.post("/api/auth/verify", json={"email": email, "code": code})
    assert verified.status_code == 200, verified.text
    return verified.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create(client: TestClient, token: str, name: str, **extra) -> dict:
    response = client.post("/api/resumes", json={"name": name, **extra}, headers=_headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def test_listing_shows_limit_count_and_default(client: TestClient) -> None:
    token = _token(client, "resume-list@example.com")
    first = _create(client, token, "后端版", direction="后端")

    listing = client.get("/api/resumes", headers=_headers(token))

    assert listing.status_code == 200
    body = listing.json()
    assert body["limit"] == settings.resume_limit
    assert body["count"] == 1
    assert body["default_id"] == first["id"]
    assert body["items"][0]["name"] == "后端版"
    assert body["items"][0]["direction"] == "后端"
    assert body["items"][0]["is_default"] is True


def test_fourth_resume_returns_409_limit_exceeded(client: TestClient) -> None:
    token = _token(client, "resume-limit@example.com")
    for index in range(settings.resume_limit):
        _create(client, token, f"第 {index + 1} 份")

    response = client.post("/api/resumes", json={"name": "第 4 份"}, headers=_headers(token))

    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "limit_exceeded"
    assert "删除或替换" in body["message"]


def test_switching_default_is_one_patch(client: TestClient) -> None:
    token = _token(client, "resume-default@example.com")
    first = _create(client, token, "后端版")
    second = _create(client, token, "全栈版")

    response = client.patch(
        f"/api/resumes/{second['id']}", json={"is_default": True}, headers=_headers(token)
    )

    assert response.status_code == 200
    assert response.json()["is_default"] is True
    items = client.get("/api/resumes", headers=_headers(token)).json()["items"]
    assert [item["id"] for item in items if item["is_default"]] == [second["id"]]
    assert next(item for item in items if item["id"] == first["id"])["is_default"] is False


def test_patch_edits_name_and_direction(client: TestClient) -> None:
    token = _token(client, "resume-edit@example.com")
    row = _create(client, token, "草稿")

    response = client.patch(
        f"/api/resumes/{row['id']}",
        json={"name": "后端版", "direction": "后端"},
        headers=_headers(token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "后端版"
    assert body["direction"] == "后端"
    assert body["parsed"] == {}


def test_copy_creates_an_independent_archive(client: TestClient) -> None:
    token = _token(client, "resume-copy@example.com")
    source = _create(client, token, "后端版")

    copied = client.post(f"/api/resumes/{source['id']}/copy", headers=_headers(token))

    assert copied.status_code == 201
    copy = copied.json()
    assert copy["name"] == "后端版 副本"
    assert copy["is_default"] is False
    client.patch(f"/api/resumes/{copy['id']}", json={"name": "大厂版"}, headers=_headers(token))
    source_after = client.get("/api/resumes", headers=_headers(token)).json()["items"]
    assert next(item for item in source_after if item["id"] == source["id"])["name"] == "后端版"


def test_soft_delete_frees_the_slot(client: TestClient) -> None:
    token = _token(client, "resume-delete@example.com")
    rows = [_create(client, token, f"第 {index + 1} 份") for index in range(3)]

    deleted = client.delete(f"/api/resumes/{rows[1]['id']}", headers=_headers(token))

    assert deleted.status_code == 204
    listing = client.get("/api/resumes", headers=_headers(token)).json()
    assert listing["count"] == 2
    assert rows[1]["id"] not in [item["id"] for item in listing["items"]]
    assert _create(client, token, "第 4 份")["name"] == "第 4 份"


def test_another_user_cannot_touch_the_archive(client: TestClient) -> None:
    owner = _token(client, "resume-owner@example.com")
    stranger = _token(client, "resume-stranger@example.com")
    row = _create(client, owner, "私有的")

    assert (
        client.patch(
            f"/api/resumes/{row['id']}", json={"name": "偷改"}, headers=_headers(stranger)
        ).status_code
        == 404
    )
    assert client.delete(f"/api/resumes/{row['id']}", headers=_headers(stranger)).status_code == 404
    assert (
        client.post(f"/api/resumes/{row['id']}/copy", headers=_headers(stranger)).status_code == 404
    )


def test_resume_endpoints_require_login(client: TestClient) -> None:
    response = client.get("/api/resumes")

    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_blank_name_uses_the_shared_error_envelope(client: TestClient) -> None:
    token = _token(client, "resume-blank@example.com")

    response = client.post("/api/resumes", json={"name": "   "}, headers=_headers(token))

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_resume"
