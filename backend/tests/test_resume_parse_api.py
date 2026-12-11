"""解析通路的 HTTP 契约：草稿可编辑、失败可手填、重复进入不重复外发。"""

import json

from fastapi.testclient import TestClient

from app.models import ResumeProfile
from app.services import llm

from .conftest import FakeChatTransport

SAMPLE = """张三
手机：13800138000
邮箱：zhangsan@example.com
公司：北京字节跳动科技有限公司
学校：北京大学
技能：Python、Go
项目：分布式订单系统
"""


def _draft_reply() -> str:
    return json.dumps(
        {
            "basics": {
                "name": "[姓名_1]",
                "title": "后端工程师",
                "years": 5,
                "location": "北京",
                "phone": "[手机_1]",
                "email": "[邮箱_1]",
            },
            "summary": "五年后端经验",
            "skills": ["Python", "Go"],
            "projects": [
                {
                    "name": "分布式订单系统",
                    "role": "负责人",
                    "period": "2023-2024",
                    "summary": "事件驱动改造",
                    "highlights": ["QPS 提升三倍"],
                }
            ],
            "experience": [
                {
                    "company": "[公司_1]",
                    "title": "后端工程师",
                    "period": "2021-2024",
                    "summary": "负责交易链路",
                }
            ],
            "education": [
                {"school": "[学校_1]", "major": "计算机", "degree": "本科", "period": "2017-2021"}
            ],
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


def _create(client: TestClient, token: str, name: str = "后端版") -> dict:
    response = client.post("/api/resumes", json={"name": name}, headers=_headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def _parse(client: TestClient, token: str, resume_id: str, text: str = SAMPLE):
    return client.post(
        "/api/resumes/parse",
        json={"resume_id": resume_id, "text": text},
        headers=_headers(token),
    )


def test_parse_returns_real_values_to_the_owner_and_masked_text_for_the_preview(
    client: TestClient, monkeypatch
) -> None:
    token = _token(client, "parse-api@example.com")
    resume = _create(client, token)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))

    response = _parse(client, token, resume["id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["cached"] is False
    assert body["degraded"] is False
    assert body["parsed"]["basics"]["name"] == "张三"
    assert body["parsed"]["basics"]["phone"] == "13800138000"
    assert "13800138000" not in body["masked_text"]
    assert "[手机_1]" in body["masked_text"]
    assert "张三" not in body["masked_text"]


def test_the_archive_list_restores_real_values_from_encrypted_storage(
    client: TestClient, monkeypatch, db
) -> None:
    token = _token(client, "parse-restore@example.com")
    resume = _create(client, token)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))
    _parse(client, token, resume["id"])

    listing = client.get("/api/resumes", headers=_headers(token)).json()
    item = listing["items"][0]

    assert item["parsed"]["basics"]["name"] == "张三"
    assert item["parsed"]["experience"][0]["company"] == "北京字节跳动科技有限公司"
    row = db.get(ResumeProfile, resume["id"])
    assert row is not None
    assert row.parsed["basics"]["name"] == "[姓名_1]"
    assert row.secrets_enc is not None


def test_repeating_the_parse_for_the_same_text_uses_the_stored_draft(
    client: TestClient, monkeypatch
) -> None:
    token = _token(client, "parse-cache@example.com")
    resume = _create(client, token)
    fake = FakeChatTransport(reply=_draft_reply())
    monkeypatch.setattr(llm, "_transport", fake)

    first = _parse(client, token, resume["id"]).json()
    second = _parse(client, token, resume["id"]).json()

    assert len(fake.calls) == 1
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["parsed"] == first["parsed"]


def test_saving_the_edited_draft_makes_it_the_archive_content(
    client: TestClient, monkeypatch
) -> None:
    token = _token(client, "parse-save@example.com")
    resume = _create(client, token)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))
    draft = _parse(client, token, resume["id"]).json()["parsed"]
    draft["basics"]["title"] = "资深后端工程师"
    draft["skills"] = ["Python", "Go", "SQLite"]

    saved = client.patch(
        f"/api/resumes/{resume['id']}", json={"parsed": draft}, headers=_headers(token)
    )

    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["parsed"]["basics"]["title"] == "资深后端工程师"
    assert body["parsed"]["skills"] == ["Python", "Go", "SQLite"]
    listing = client.get("/api/resumes", headers=_headers(token)).json()
    assert listing["items"][0]["parsed"]["skills"] == ["Python", "Go", "SQLite"]


def test_model_failure_returns_a_blank_draft_that_still_saves(
    client: TestClient, monkeypatch
) -> None:
    token = _token(client, "parse-degraded@example.com")
    resume = _create(client, token)
    monkeypatch.setattr(
        llm, "_transport", FakeChatTransport(error=TimeoutError("upstream timed out"))
    )

    response = _parse(client, token, resume["id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["degraded"] is True
    assert body["error"]
    assert body["parsed"]["basics"]["name"] == ""

    body["parsed"]["basics"]["name"] = "李四"
    body["parsed"]["skills"] = ["Python"]
    saved = client.patch(
        f"/api/resumes/{resume['id']}", json={"parsed": body["parsed"]}, headers=_headers(token)
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["parsed"]["basics"]["name"] == "李四"


def test_parse_requires_login_and_ownership(client: TestClient, monkeypatch) -> None:
    owner = _token(client, "parse-owner@example.com")
    stranger = _token(client, "parse-stranger@example.com")
    resume = _create(client, owner)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))

    assert (
        client.post(
            "/api/resumes/parse", json={"resume_id": resume["id"], "text": SAMPLE}
        ).status_code
        == 401
    )
    response = _parse(client, stranger, resume["id"])
    assert response.status_code == 404
    assert response.json()["code"] == "resume_not_found"


def test_blank_text_is_rejected_with_the_shared_envelope(client: TestClient) -> None:
    token = _token(client, "parse-blank@example.com")
    resume = _create(client, token)

    response = _parse(client, token, resume["id"], "   ")

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_resume"


def test_malformed_parsed_payload_is_rejected(client: TestClient) -> None:
    token = _token(client, "parse-malformed@example.com")
    resume = _create(client, token)

    response = client.patch(
        f"/api/resumes/{resume['id']}",
        json={"parsed": {"basics": "not-an-object"}},
        headers=_headers(token),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_resume"
