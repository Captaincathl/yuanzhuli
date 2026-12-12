"""模型网关的缝：出站前脱敏、返回后回填，且只有这一个模块能碰供应商凭据。"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.config import settings
from app.services import llm
from app.services.llm import LLMUnavailable

from .conftest import FakeChatTransport

SAMPLE = """张三
手机：13800138000
邮箱：zhangsan@example.com
公司：北京字节跳动科技有限公司
学校：北京大学
项目：分布式订单系统
"""


def _messages(text: str = SAMPLE) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "你是简历解析器，只输出 JSON。"},
        {"role": "user", "content": text},
    ]


def test_outbound_messages_carry_placeholders_instead_of_real_values(monkeypatch) -> None:
    fake = FakeChatTransport(reply='{"ok": true}')
    monkeypatch.setattr(llm, "_transport", fake)

    llm.complete(purpose="resume_parse", messages=_messages(), json_mode=True)

    sent = fake.calls[0]["messages"]
    assert sent[0]["content"] == "你是简历解析器，只输出 JSON。"
    assert "13800138000" not in sent[1]["content"]
    assert "张三" not in sent[1]["content"]
    assert "[姓名_1]" in sent[1]["content"]
    assert "[公司_1]" in sent[1]["content"]
    assert fake.calls[0]["json_mode"] is True


def test_placeholders_in_the_model_reply_are_restored(monkeypatch) -> None:
    fake = FakeChatTransport(reply='{"name": "[姓名_1]", "phone": "[手机_1]"}')
    monkeypatch.setattr(llm, "_transport", fake)

    reply = llm.complete(purpose="resume_parse", messages=_messages())

    assert reply.text == '{"name": "张三", "phone": "13800138000"}'
    assert "[姓名_1]" in reply.masked_messages[1]["content"]
    assert reply.prompt_tokens == fake.prompt_tokens
    assert reply.completion_tokens == fake.completion_tokens


def test_provider_failure_becomes_a_shared_unavailable_error(monkeypatch) -> None:
    fake = FakeChatTransport(error=TimeoutError("upstream timed out"))
    monkeypatch.setattr(llm, "_transport", fake)

    with pytest.raises(LLMUnavailable) as excinfo:
        llm.complete(purpose="resume_parse", messages=_messages())

    assert excinfo.value.code == "llm_unavailable"
    assert excinfo.value.status_code == 503
    # 供应商的异常文本可能带请求细节，不能原样透给用户。
    assert "timed out" not in excinfo.value.message


def test_missing_api_key_is_reported_as_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(llm, "_transport", None)
    monkeypatch.setattr(settings, "llm_api_key", "")

    with pytest.raises(LLMUnavailable):
        llm.complete(purpose="resume_parse", messages=_messages())


def test_logs_carry_only_metadata_never_prompt_content(monkeypatch, caplog) -> None:
    fake = FakeChatTransport(reply='{"ok": true}')
    monkeypatch.setattr(llm, "_transport", fake)

    with caplog.at_level(logging.INFO, logger="app.llm"):
        llm.complete(purpose="resume_parse", messages=_messages())

    assert "13800138000" not in caplog.text
    assert "张三" not in caplog.text
    assert "prompt_hash" in caplog.text
    assert "resume_parse" in caplog.text


def test_only_the_gateway_can_reach_the_provider_sdk_or_read_the_key() -> None:
    app_dir = Path(__file__).resolve().parents[1] / "app"
    offenders: list[str] = []
    for path in app_dir.rglob("*.py"):
        if path.name in {"llm.py", "config.py"}:
            continue
        source = path.read_text(encoding="utf-8")
        if "import openai" in source or "from openai" in source:
            offenders.append(f"{path.name}: imports openai")
        if "settings.llm_api_key" in source:
            offenders.append(f"{path.name}: reads llm_api_key")

    assert offenders == []


def test_stream_masks_outbound_and_restores_placeholders_across_chunks(monkeypatch) -> None:
    fake = FakeChatTransport(reply="[姓名_1] 在 [公司_1] 做了什么？")
    monkeypatch.setattr(llm, "_transport", fake)

    chunks = list(llm.stream(purpose="question", messages=_messages()))

    assert "".join(chunks) == "张三 在 北京字节跳动科技有限公司 做了什么？"
    sent = fake.calls[0]["messages"][1]["content"]
    assert "张三" not in sent
    assert "[姓名_1]" in sent


def test_streaming_transport_is_used_and_failures_are_shared_unavailable(monkeypatch) -> None:
    class StreamingTransport:
        def chat(self, **kwargs):
            raise AssertionError("should stream")

        def stream_chat(self, **kwargs):
            yield "第一段"
            yield "第二段"

    monkeypatch.setattr(llm, "_transport", StreamingTransport())
    assert "".join(llm.stream(purpose="question", messages=_messages())) == "第一段第二段"

    class BrokenTransport(StreamingTransport):
        def stream_chat(self, **kwargs):
            yield "第一段"
            raise TimeoutError("upstream timed out")

    monkeypatch.setattr(llm, "_transport", BrokenTransport())
    with pytest.raises(LLMUnavailable):
        list(llm.stream(purpose="question", messages=_messages()))


def test_preview_returns_the_masked_body_without_calling_the_provider(monkeypatch) -> None:
    class ExplodingTransport:
        def chat(self, **_kwargs):
            raise AssertionError("预览不能真的发请求")

    monkeypatch.setattr(llm, "_transport", ExplodingTransport())

    preview = llm.preview(purpose="question", messages=_messages())

    assert preview.purpose == "question"
    assert preview.messages[0]["content"] == "你是简历解析器，只输出 JSON。"
    assert "张三" not in preview.messages[1]["content"]
    assert "[姓名_1]" in preview.messages[1]["content"]
    assert "[公司_1]" in preview.messages[1]["content"]
    assert "[公司_1]" in preview.placeholders


def test_preview_respects_the_company_masking_switch() -> None:
    preview = llm.preview(purpose="question", messages=_messages(), mask_companies=False)

    assert "北京字节跳动科技有限公司" in preview.messages[1]["content"]
    assert "[公司_" not in preview.messages[1]["content"]
    # 姓名和手机不属于可开关项。
    assert "张三" not in preview.messages[1]["content"]
