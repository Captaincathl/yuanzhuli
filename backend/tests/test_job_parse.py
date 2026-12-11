"""JD 文本解析的缝：先脱敏再外发、公司名回填、失败降级。"""

import json

import pytest

from app.services import llm
from app.services.job_parse import JD_TEXT_MAX, parse_jd_text
from app.services.jobs import JobInvalid

from .conftest import FakeChatTransport

SAMPLE = """公司：北京字节跳动科技有限公司
岗位：后端工程师
职责：
1. 负责交易链路的稳定性；
2. 参与订单系统重构。
要求：
1. 熟悉 Go、MySQL；
2. 有高并发经验。
联系方式：13800138000
"""


def _reply() -> str:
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


def test_parse_masks_the_outbound_jd_and_restores_the_company(monkeypatch) -> None:
    fake = FakeChatTransport(reply=_reply())
    monkeypatch.setattr(llm, "_transport", fake)

    draft = parse_jd_text("user-1", SAMPLE)

    sent = fake.calls[0]["messages"][-1]["content"]
    assert "字节跳动" not in sent
    assert "13800138000" not in sent
    assert "[公司_1]" in sent
    assert draft.masked_text == sent
    assert draft.company == "北京字节跳动科技有限公司"
    assert draft.title == "后端工程师"
    assert draft.keywords == ["Go", "MySQL", "高并发"]
    assert draft.degraded is False


def test_model_timeout_returns_a_blank_draft(monkeypatch) -> None:
    monkeypatch.setattr(
        llm, "_transport", FakeChatTransport(error=TimeoutError("upstream timed out"))
    )

    draft = parse_jd_text("user-1", SAMPLE)

    assert draft.degraded is True
    assert draft.error
    assert draft.company == ""
    assert draft.responsibilities == []
    assert draft.keywords == []


def test_unusable_model_output_returns_a_blank_draft(monkeypatch) -> None:
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply="不是 JSON"))

    draft = parse_jd_text("user-1", SAMPLE)

    assert draft.degraded is True
    assert draft.company == ""


def test_blank_and_oversized_jd_text_are_rejected(monkeypatch) -> None:
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply=_reply()))

    with pytest.raises(JobInvalid):
        parse_jd_text("user-1", "   ")
    with pytest.raises(JobInvalid):
        parse_jd_text("user-1", "字" * (JD_TEXT_MAX + 1))
