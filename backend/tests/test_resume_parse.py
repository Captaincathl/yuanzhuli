"""简历解析的服务缝：先脱敏再外发、失败降级、同一档案不重复调用。"""

import json
from datetime import datetime

import pytest

from app.models import ResumeProfile, User, new_id, utcnow
from app.security import crypto
from app.services import llm, resume_content
from app.services.resume_parse import RAW_TEXT_MAX, parse_resume_text
from app.services.resumes import ResumeNotFound, create_resume, update_resume

from .conftest import FakeChatTransport

NOW = datetime(2026, 12, 11, 12, 0, 0)

SAMPLE = """张三
手机：13800138000
邮箱：zhangsan@example.com
公司：北京字节跳动科技有限公司
学校：北京大学
技能：Python、Go、Kubernetes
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


def _make_user(db, email: str = "parse@example.com") -> User:
    user = User(id=new_id(), email=email, email_verified_at=utcnow(), last_login_at=utcnow())
    db.add(user)
    db.commit()
    return user


def _make_resume(db, user: User) -> ResumeProfile:
    return create_resume(db, user.id, name="后端版", now=NOW)


def test_parse_masks_the_outbound_text_and_returns_real_values(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    fake = FakeChatTransport(reply=_draft_reply())
    monkeypatch.setattr(llm, "_transport", fake)

    draft = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    sent = fake.calls[0]["messages"][-1]["content"]
    assert "13800138000" not in sent
    assert "张三" not in sent
    assert "字节跳动" not in sent
    assert "[手机_1]" in sent
    assert draft.masked_text == sent
    assert "13800138000" not in draft.masked_text

    assert draft.parsed["basics"]["name"] == "张三"
    assert draft.parsed["basics"]["phone"] == "13800138000"
    assert draft.parsed["experience"][0]["company"] == "北京字节跳动科技有限公司"
    assert draft.cached is False
    assert draft.degraded is False

    # 解析成功先落一份草稿：用来命中缓存、也避免用户重开编辑时再发一次原文。
    db.refresh(resume)
    assert resume.parsed["basics"]["name"] == "[姓名_1]"
    assert resume.secrets_enc is not None


def test_raw_text_is_encrypted_at_rest_before_the_model_call(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))

    parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    db.refresh(resume)
    assert resume.raw_text_enc is not None
    assert SAMPLE.encode("utf-8") not in resume.raw_text_enc
    assert crypto.decrypt_text(resume.raw_text_enc) == SAMPLE.strip()
    assert resume.updated_at == NOW


def test_repeating_the_same_archive_and_text_does_not_call_the_model_again(
    db, monkeypatch
) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    fake = FakeChatTransport(reply=_draft_reply())
    monkeypatch.setattr(llm, "_transport", fake)

    first = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)
    second = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    assert len(fake.calls) == 1
    assert second.cached is True
    assert second.parsed == first.parsed


def test_changing_the_raw_text_triggers_a_fresh_parse(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    fake = FakeChatTransport(reply=_draft_reply())
    monkeypatch.setattr(llm, "_transport", fake)

    parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)
    parse_resume_text(db, user.id, resume.id, SAMPLE + "\n补充一行", now=NOW)

    assert len(fake.calls) == 2


def test_a_failed_reparse_does_not_serve_the_old_draft_as_cached(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))
    parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    failing = FakeChatTransport(error=TimeoutError("timeout"))
    monkeypatch.setattr(llm, "_transport", failing)
    changed = SAMPLE + "\n新增一段经历"
    degraded = parse_resume_text(db, user.id, resume.id, changed, now=NOW)
    assert degraded.degraded is True
    assert degraded.parsed == resume_content.empty_draft()

    # 新原文解析失败时，用户已经保存过的旧内容原样保留，不被静默抹掉。
    db.refresh(resume)
    assert resume.parsed["basics"]["name"] == "[姓名_1]"

    # 但旧草稿的原文指纹对不上新原文，下一次必须重新调用，不能冒充缓存。
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))
    retried = parse_resume_text(db, user.id, resume.id, changed, now=NOW)
    assert retried.cached is False


def test_model_timeout_returns_a_blank_draft_and_keeps_the_text(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(
        llm, "_transport", FakeChatTransport(error=TimeoutError("upstream timed out"))
    )

    draft = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    assert draft.degraded is True
    assert draft.error
    assert draft.parsed == resume_content.empty_draft()
    assert draft.cached is False
    db.refresh(resume)
    assert resume.raw_text_enc is not None
    assert crypto.decrypt_text(resume.raw_text_enc) == SAMPLE.strip()


def test_unusable_model_output_degrades_to_a_blank_draft(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply="这不是 JSON"))

    draft = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    assert draft.degraded is True
    assert draft.parsed == resume_content.empty_draft()


def test_model_output_without_any_content_degrades(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply='{"basics": {}}'))

    draft = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    assert draft.degraded is True
    assert draft.parsed == resume_content.empty_draft()


def test_saving_the_draft_seals_sensitive_values_at_rest(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))
    draft = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    update_resume(db, user.id, resume.id, parsed=draft.parsed, now=NOW)

    db.refresh(resume)
    assert resume.parsed_text_hash is None  # 手改后不再对应原文，下一次解析要重新生成
    serialized = json.dumps(resume.parsed, ensure_ascii=False)
    for raw in ("张三", "13800138000", "zhangsan@example.com", "字节跳动", "北京大学"):
        assert raw not in serialized
    assert resume.parsed["basics"]["name"] == "[姓名_1]"
    assert resume.secrets_enc is not None

    restored = resume_content.open_parsed(resume.parsed, resume.secrets_enc)
    assert restored["basics"]["name"] == "张三"
    assert restored["experience"][0]["company"] == "北京字节跳动科技有限公司"


def test_a_manual_draft_can_be_saved_after_a_model_failure(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(error=TimeoutError("timeout")))
    draft = parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)
    assert draft.degraded is True

    manual = resume_content.empty_draft()
    manual["basics"].update({"name": "李四", "title": "后端工程师"})
    manual["skills"] = ["Python"]
    update_resume(db, user.id, resume.id, parsed=manual, now=NOW)

    db.refresh(resume)
    assert resume.parsed["skills"] == ["Python"]
    assert resume.parsed["basics"]["name"] == "[姓名_1]"
    assert resume_content.open_parsed(resume.parsed, resume.secrets_enc)["basics"]["name"] == "李四"


def test_blank_and_oversized_text_are_rejected(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))

    with pytest.raises(resume_content.ResumeInvalid):
        parse_resume_text(db, user.id, resume.id, "   ", now=NOW)
    with pytest.raises(resume_content.ResumeInvalid):
        parse_resume_text(db, user.id, resume.id, "字" * (RAW_TEXT_MAX + 1), now=NOW)


def test_another_user_cannot_parse_the_archive(db, monkeypatch) -> None:
    owner = _make_user(db, "owner@example.com")
    stranger = _make_user(db, "stranger@example.com")
    resume = _make_resume(db, owner)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))

    with pytest.raises(ResumeNotFound):
        parse_resume_text(db, stranger.id, resume.id, SAMPLE, now=NOW)


def test_the_request_mapping_is_never_written_to_the_database(db, monkeypatch) -> None:
    user = _make_user(db)
    resume = _make_resume(db, user)
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_draft_reply()))

    parse_resume_text(db, user.id, resume.id, SAMPLE, now=NOW)

    db.refresh(resume)
    # 请求级映射（占位符 -> 真实值）不在库里：parsed 只有占位符，真实值在加密的 secrets_enc。
    serialized = json.dumps(resume.parsed, ensure_ascii=False)
    assert "13800138000" not in serialized
    assert "张三" not in serialized
    assert resume.secrets_enc is not None
    assert b"13800138000" not in resume.secrets_enc
