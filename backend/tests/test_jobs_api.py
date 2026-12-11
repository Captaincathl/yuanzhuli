"""岗位档案的 HTTP 契约：上限 10、状态、关键词、软删除、JD 解析。"""

import json

from fastapi.testclient import TestClient

from app.config import settings
from app.models import JobProfile
from app.services import llm

from .conftest import FakeChatTransport

JD_TEXT = """公司：北京字节跳动科技有限公司
岗位：后端工程师
职责：
1. 负责交易链路的稳定性；
2. 参与订单系统重构。
要求：
1. 熟悉 Go、MySQL；
2. 有高并发经验。
联系方式：13800138000
"""


def _jd_reply() -> str:
    return json.dumps(
        {
            "company": "[公司_1]",
            "title": "后端工程师",
            "responsibilities": ["负责交易链路的稳定性", "参与订单系统重构"],
            "requirements": ["熟悉 Go、MySQL", "有高并发经验"],
            "keywords": ["Go", "MySQL", "高并发"],
        },
        ensure_ascii=False,
    )


def _token(client: TestClient, email: str) -> str:
    sent = client.post("/api/auth/code", json={"email": email})
    assert sent.status_code == 200, sent.text
    code = sent.json()["debug_code"]
    verified = client.post("/api/auth/verify", json={"email": email, "code": code})
    assert verified.status_code == 200, verified.text
    return verified.json()["access_token"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _job(client: TestClient, token: str, **overrides) -> dict:
    payload = {
        "company": "北京字节跳动科技有限公司",
        "title": "后端工程师",
        "jd_text": JD_TEXT,
        "jd_parsed": {
            "responsibilities": ["负责交易链路"],
            "requirements": ["熟悉 Go"],
            "keywords": ["Go", "MySQL"],
        },
        **overrides,
    }
    response = client.post("/api/jobs", json=payload, headers=_headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def test_create_and_list_show_company_title_status_and_keywords(client: TestClient) -> None:
    token = _token(client, "job-list@example.com")
    created = _job(client, token)

    listing = client.get("/api/jobs", headers=_headers(token))

    assert listing.status_code == 200
    body = listing.json()
    assert body["limit"] == settings.job_limit
    assert body["count"] == 1
    assert body["items"][0]["company"] == "北京字节跳动科技有限公司"
    assert body["items"][0]["title"] == "后端工程师"
    assert body["items"][0]["status"] == "todo"
    assert body["items"][0]["keywords"] == ["Go", "MySQL"]
    assert body["items"][0]["updated_at"] is not None
    assert created["id"] == body["items"][0]["id"]


def test_eleventh_job_returns_409_limit_exceeded(client: TestClient) -> None:
    token = _token(client, "job-limit@example.com")
    for index in range(settings.job_limit):
        _job(client, token, title=f"岗位 {index + 1}")

    response = client.post(
        "/api/jobs",
        json={"company": "某公司", "title": "第 11 个"},
        headers=_headers(token),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "limit_exceeded"
    assert response.json()["limit"] == settings.job_limit


def test_status_can_be_switched_and_is_visible_in_the_list(client: TestClient) -> None:
    token = _token(client, "job-status@example.com")
    job = _job(client, token)

    response = client.patch(
        f"/api/jobs/{job['id']}", json={"status": "interviewing"}, headers=_headers(token)
    )

    assert response.status_code == 200
    assert response.json()["status"] == "interviewing"
    items = client.get("/api/jobs", headers=_headers(token)).json()["items"]
    assert items[0]["status"] == "interviewing"


def test_jd_parsed_and_keywords_can_be_edited(client: TestClient) -> None:
    token = _token(client, "job-edit@example.com")
    job = _job(client, token)

    response = client.patch(
        f"/api/jobs/{job['id']}",
        json={
            "jd_parsed": {
                "responsibilities": ["负责支付链路"],
                "requirements": ["熟悉 MySQL"],
                "keywords": ["支付", "MySQL", "Go"],
            }
        },
        headers=_headers(token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["responsibilities"] == ["负责支付链路"]
    assert body["keywords"] == ["支付", "MySQL", "Go"]


def test_soft_delete_frees_the_slot(client: TestClient) -> None:
    token = _token(client, "job-delete@example.com")
    rows = [_job(client, token, title=f"岗位 {index + 1}") for index in range(settings.job_limit)]

    deleted = client.delete(f"/api/jobs/{rows[0]['id']}", headers=_headers(token))

    assert deleted.status_code == 204
    listing = client.get("/api/jobs", headers=_headers(token)).json()
    assert listing["count"] == settings.job_limit - 1
    assert rows[0]["id"] not in [item["id"] for item in listing["items"]]
    _job(client, token, title="补位岗位")


def test_another_user_cannot_touch_the_job(client: TestClient) -> None:
    owner = _token(client, "job-owner@example.com")
    stranger = _token(client, "job-stranger@example.com")
    job = _job(client, owner)

    assert (
        client.patch(
            f"/api/jobs/{job['id']}", json={"status": "applied"}, headers=_headers(stranger)
        ).status_code
        == 404
    )
    assert client.delete(f"/api/jobs/{job['id']}", headers=_headers(stranger)).status_code == 404


def test_job_endpoints_require_login(client: TestClient) -> None:
    response = client.get("/api/jobs")

    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_blank_title_uses_the_shared_error_envelope(client: TestClient) -> None:
    token = _token(client, "job-blank@example.com")

    response = client.post(
        "/api/jobs",
        json={"company": "某公司", "title": "   "},
        headers=_headers(token),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_job"


def test_parse_masks_the_outbound_jd_and_returns_real_company(
    client: TestClient, monkeypatch
) -> None:
    token = _token(client, "job-parse@example.com")
    fake = FakeChatTransport(reply=_jd_reply())
    monkeypatch.setattr(llm, "_transport", fake)

    response = client.post("/api/jobs/parse", json={"text": JD_TEXT}, headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is False
    assert body["company"] == "北京字节跳动科技有限公司"
    assert body["title"] == "后端工程师"
    assert body["keywords"] == ["Go", "MySQL", "高并发"]
    sent = fake.calls[0]["messages"][-1]["content"]
    assert "字节跳动" not in sent
    assert "13800138000" not in sent
    assert "字节跳动" not in body["masked_text"]
    assert "[公司_1]" in body["masked_text"]


def test_parse_failure_returns_a_blank_draft_that_can_be_filled(
    client: TestClient, monkeypatch
) -> None:
    token = _token(client, "job-parse-degraded@example.com")
    monkeypatch.setattr(
        llm, "_transport", FakeChatTransport(error=TimeoutError("upstream timed out"))
    )

    response = client.post("/api/jobs/parse", json={"text": JD_TEXT}, headers=_headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is True
    assert body["company"] == ""
    assert body["error"]

    saved = client.post(
        "/api/jobs",
        json={"company": "手动公司", "title": "手动岗位", "jd_parsed": {"keywords": ["Go"]}},
        headers=_headers(token),
    )
    assert saved.status_code == 201
    assert saved.json()["keywords"] == ["Go"]


def test_blank_jd_text_is_422(client: TestClient) -> None:
    token = _token(client, "job-parse-blank@example.com")

    response = client.post("/api/jobs/parse", json={"text": "   "}, headers=_headers(token))

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_job"


def test_company_and_jd_text_are_encrypted_in_the_database(
    client: TestClient, db
) -> None:
    token = _token(client, "job-encrypted@example.com")
    job = _job(client, token)

    row = db.get(JobProfile, job["id"])
    assert row is not None
    assert "字节跳动".encode() not in row.company_enc
    assert row.jd_text_enc is not None
    assert "交易链路".encode() not in row.jd_text_enc
    assert "字节跳动" not in json.dumps(row.jd_parsed, ensure_ascii=False)
