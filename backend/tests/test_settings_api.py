"""设置与隐私的 HTTP 契约：额度、脱敏开关、外发预览、导出、删号。"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.models import User
from app.services import quota, rubric
from app.services.jobs import create_job
from app.services.resumes import create_resume

COMPANY = "北京字节跳动科技有限公司"
NAME = "张三"


@pytest.fixture(autouse=True)
def _seed_rubric(db) -> None:
    rubric.ensure_bundled(db)


def _token(client: TestClient, email: str) -> str:
    sent = client.post("/api/auth/code", json={"email": email})
    code = sent.json()["debug_code"]
    verified = client.post("/api/auth/verify", json={"email": email, "code": code})
    return verified.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _archives(db, email: str) -> tuple[User, str, str]:
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None
    resume = create_resume(
        db,
        user.id,
        name="后端版",
        parsed={
            "basics": {"name": NAME, "phone": "13800138000"},
            "skills": ["Go"],
        },
    )
    job = create_job(
        db,
        user.id,
        company=COMPANY,
        title="后端工程师",
        jd_text=f"公司：{COMPANY}",
        jd_parsed={"responsibilities": ["负责交易链路"], "keywords": ["Go"]},
    )
    return user, resume.id, job.id


def _preview_text(client: TestClient, token: str) -> str:
    response = client.get("/api/settings/outbound-preview", headers=_headers(token))
    assert response.status_code == 200
    body = response.json()
    # 只看真正承载用户内容的那条消息；system prompt 里的占位符是示例文本。
    return "\n".join(
        message["content"] for message in body["messages"] if message["role"] != "system"
    )


def test_settings_page_shows_quota_reset_time_and_preferences(
    client: TestClient, db
) -> None:
    token = _token(client, "settings@example.com")
    user = db.scalar(select(User).where(User.email == "settings@example.com"))
    quota.charge_interview(db, user.id)
    db.commit()

    response = client.get("/api/settings", headers=_headers(token))

    assert response.status_code == 200
    body = response.json()
    assert body["account"]["email"] == "settings@example.com"
    assert body["quota"]["limit"] == settings.free_daily_interviews
    assert body["quota"]["remaining"] == settings.free_daily_interviews - 1
    # 刷新时间必须带时区，前端才能按本地时间解释。
    assert body["quota"]["resets_at"].endswith("+08:00")
    assert body["quota"]["resets_at"].endswith("T00:00:00+08:00")
    assert body["preferences"]["mask_company_names"] is True


def test_company_masking_toggle_changes_the_outbound_preview(client: TestClient, db) -> None:
    token = _token(client, "toggle@example.com")
    _archives(db, "toggle@example.com")

    before = _preview_text(client, token)
    assert "[公司_1]" in before
    assert COMPANY not in before
    assert "[姓名_1]" in before

    patched = client.patch(
        "/api/settings", json={"mask_company_names": False}, headers=_headers(token)
    )

    assert patched.status_code == 200
    assert patched.json()["preferences"]["mask_company_names"] is False
    after = _preview_text(client, token)
    assert COMPANY in after
    assert "[公司_" not in after
    assert NAME not in after


def test_outbound_preview_says_what_is_missing(client: TestClient, db) -> None:
    token = _token(client, "empty-preview@example.com")

    response = client.get("/api/settings/outbound-preview", headers=_headers(token))

    assert response.status_code == 409
    assert response.json()["code"] == "preview_unavailable"
    assert "岗位" in response.json()["message"]


def test_export_downloads_one_json_file(client: TestClient, db) -> None:
    token = _token(client, "export@example.com")
    _archives(db, "export@example.com")

    response = client.get("/api/settings/export", headers=_headers(token))

    assert response.status_code == 200
    disposition = response.headers["content-disposition"]
    assert "attachment" in disposition
    assert disposition.rstrip('"').endswith(".json")
    bundle = json.loads(response.content)
    assert bundle["account"]["email"] == "export@example.com"
    assert bundle["resumes"][0]["parsed"]["basics"]["name"] == NAME
    assert bundle["jobs"][0]["company"] == COMPANY
    assert bundle["reports"] == []


def test_delete_account_revokes_tokens_and_blocks_the_email(client: TestClient, db) -> None:
    email = "delete-me@example.com"
    token = _token(client, email)
    _archives(db, email)

    response = client.request(
        "DELETE",
        "/api/settings/account",
        json={"email": email},
        headers=_headers(token),
    )

    assert response.status_code == 204
    # 旧 access token 立刻失效。
    assert client.get("/api/settings", headers=_headers(token)).status_code == 401
    # 同一邮箱不能再收到验证码，也就无法重新登录。
    again = client.post("/api/auth/code", json={"email": email})
    assert again.status_code == 403
    assert again.json()["code"] == "account_deleted"


def test_delete_account_requires_the_matching_email(client: TestClient, db) -> None:
    email = "confirm@example.com"
    token = _token(client, email)
    user, *_ = _archives(db, email)

    response = client.request(
        "DELETE",
        "/api/settings/account",
        json={"email": "someone-else@example.com"},
        headers=_headers(token),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "confirm_email_mismatch"
    assert db.get(User, user.id) is not None


def test_settings_routes_require_login(client: TestClient) -> None:
    assert client.get("/api/settings").status_code == 401
    assert client.get("/api/settings/export").status_code == 401
