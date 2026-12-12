"""模型网关：全系统唯一的模型出口。

业务代码只把**原文**交给 `complete()`，脱敏与回填都在这里完成：

1. 出站前把手机/邮箱/身份证/银行卡整体替换、姓名/公司/学校换成 `[姓名_1]` 这类占位符；
2. 调用供应商（OpenAI 兼容协议），供应商的 key/base_url 只在这个模块里出现；
3. 返回后用**本次请求**的映射表回填，业务代码拿到的就是真实值；
4. 日志只记用途、模型、prompt hash 与 token 数，绝不记内容。

映射表是 `complete()` 函数栈上的局部变量，不落库、不写文件、不跨请求复用。供应商异常
统一收成 `LLMUnavailable`，由调用方决定是降级（解析出空草稿）还是提示重试。
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Protocol

import openai

from ..config import settings
from ..errors import AppError
from . import masking

logger = logging.getLogger("app.llm")


class LLMUnavailable(AppError):
    status_code = 503
    code = "llm_unavailable"

    def __init__(self, message: str = "模型服务暂时不可用，请稍后重试") -> None:
        super().__init__(message)


@dataclass(frozen=True)
class Reply:
    """一次模型调用的结果：text 已回填占位符，masked_messages 是实际出站内容。"""

    text: str
    masked_messages: tuple[dict[str, str], ...]
    model: str
    prompt_hash: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int

    @property
    def masked_input(self) -> str:
        """最后一条非 system 消息，也就是本次任务真正送出去的用户内容。"""
        for message in reversed(self.masked_messages):
            if message.get("role") != "system":
                return message.get("content", "")
        return ""


class ChatTransport(Protocol):
    """供应商适配器的最小接口；测试用 FakeChatTransport 从同一个口子注入。"""

    def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        timeout: float,
        json_mode: bool,
    ) -> tuple[str, int, int]: ...

    def stream_chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        timeout: float,
    ) -> Iterator[str]: ...


@dataclass(frozen=True)
class Preview:
    """一次请求的真实出站形状：已脱敏的 messages + 请求里的占位符清单。

    设置页的「查看我将发送给模型的内容」用它，不发起网络请求，也不会碰到供应商 key。
    """

    purpose: str
    model: str
    messages: tuple[dict[str, str], ...]
    placeholders: tuple[str, ...]


# 进程内单一出口。测试通过 monkeypatch 换成确定性假适配器，不需要网络。
_transport: ChatTransport | None = None


def complete(
    *,
    purpose: str,
    messages: Sequence[Mapping[str, str]],
    json_mode: bool = False,
    temperature: float = 0.2,
    mask_companies: bool = True,
    user_id: str | None = None,
) -> Reply:
    if not messages:
        raise ValueError("messages 不能为空")

    prepared, mapping = _prepare(messages, mask_companies=mask_companies)

    transport = _transport if _transport is not None else OpenAICompatibleTransport()
    started = time.monotonic()
    try:
        raw, prompt_tokens, completion_tokens = transport.chat(
            model=settings.llm_model,
            messages=prepared,
            temperature=temperature,
            timeout=settings.llm_timeout_seconds,
            json_mode=json_mode,
        )
    except LLMUnavailable:
        raise
    except Exception as exc:  # 供应商的异常文本可能含请求细节，不回传、不原样记录
        logger.warning("llm call failed purpose=%s error=%s", purpose, type(exc).__name__)
        raise LLMUnavailable() from exc

    latency_ms = int((time.monotonic() - started) * 1000)
    prompt_hash = _digest(prepared)
    logger.info(
        "llm call purpose=%s model=%s prompt_hash=%s prompt_tokens=%d "
        "completion_tokens=%d latency_ms=%d user=%s",
        purpose,
        settings.llm_model,
        prompt_hash,
        prompt_tokens,
        completion_tokens,
        latency_ms,
        user_id or "-",
    )
    return Reply(
        text=masking.restore_text(raw, mapping),
        masked_messages=tuple(prepared),
        model=settings.llm_model,
        prompt_hash=prompt_hash,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=latency_ms,
    )


def stream(
    *,
    purpose: str,
    messages: Sequence[Mapping[str, str]],
    temperature: float = 0.5,
    mask_companies: bool = True,
    user_id: str | None = None,
) -> Iterator[str]:
    """流式出口：与 `complete()` 共用脱敏与回填，逐段吐出回填后的文本。

    占位符可能被切成两段到达，所以回填前先把末尾可能不完整的 `[...` 留在缓冲里。
    """
    if not messages:
        raise ValueError("messages 不能为空")

    prepared, mapping = _prepare(messages, mask_companies=mask_companies)
    transport = _transport if _transport is not None else OpenAICompatibleTransport()
    started = time.monotonic()
    restorer = _StreamRestorer(mapping)

    def deltas() -> Iterator[str]:
        streamer = getattr(transport, "stream_chat", None)
        if streamer is not None:
            yield from streamer(
                model=settings.llm_model,
                messages=prepared,
                temperature=temperature,
                timeout=settings.llm_timeout_seconds,
            )
            return
        raw, _, _ = transport.chat(
            model=settings.llm_model,
            messages=prepared,
            temperature=temperature,
            timeout=settings.llm_timeout_seconds,
            json_mode=False,
        )
        yield from _chunks(raw)

    try:
        for delta in deltas():
            restored = restorer.feed(delta)
            if restored:
                yield restored
        tail = restorer.flush()
        if tail:
            yield tail
    except LLMUnavailable:
        raise
    except Exception as exc:
        logger.warning("llm stream failed purpose=%s error=%s", purpose, type(exc).__name__)
        raise LLMUnavailable() from exc
    finally:
        usage = getattr(transport, "last_usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        logger.info(
            "llm stream purpose=%s model=%s prompt_hash=%s prompt_tokens=%d "
            "completion_tokens=%d latency_ms=%d user=%s",
            purpose,
            settings.llm_model,
            _digest(prepared),
            prompt_tokens,
            completion_tokens,
            int((time.monotonic() - started) * 1000),
            user_id or "-",
        )


def preview(
    *,
    purpose: str,
    messages: Sequence[Mapping[str, str]],
    mask_companies: bool = True,
) -> Preview:
    """算出一次请求真正会发出去的形状，但不发请求、不读供应商 key。

    走的是和 `complete()` 完全相同的 `_prepare()`，所以设置页看到的不是另一套模拟，
    而是同一段代码产出的脱敏结果；`mask_companies` 由用户的设置页开关决定。
    """
    if not messages:
        raise ValueError("messages 不能为空")
    prepared, mapping = _prepare(messages, mask_companies=mask_companies)
    return Preview(
        purpose=purpose,
        model=settings.llm_model,
        messages=tuple(prepared),
        placeholders=tuple(sorted(mapping)),
    )


def _prepare(
    messages: Sequence[Mapping[str, str]], *, mask_companies: bool
) -> tuple[list[dict[str, str]], dict[str, str]]:
    prepared = [dict(message) for message in messages]
    user_indexes = [i for i, message in enumerate(prepared) if message.get("role") != "system"]
    masked_contents, mapping = masking.mask_texts(
        [prepared[i].get("content", "") for i in user_indexes],
        mask_companies=mask_companies,
    )
    for index, content in zip(user_indexes, masked_contents, strict=True):
        prepared[index]["content"] = content
    return prepared, mapping


class _StreamRestorer:
    """把逐段到达的模型文本回填成真实值，跨段的占位符先扣在缓冲里。"""

    def __init__(self, mapping: dict[str, str]) -> None:
        self._mapping = mapping
        self._buffer = ""

    def feed(self, delta: str) -> str:
        if not self._mapping:
            return delta
        self._buffer += delta
        cut = len(self._buffer)
        opened = self._buffer.rfind("[")
        if opened != -1 and "]" not in self._buffer[opened:]:
            cut = opened
        restored = masking.restore_text(self._buffer[:cut], self._mapping)
        self._buffer = self._buffer[cut:]
        return restored

    def flush(self) -> str:
        if not self._mapping:
            rest, self._buffer = self._buffer, ""
            return rest
        restored = masking.restore_text(self._buffer, self._mapping)
        self._buffer = ""
        return restored


def _chunks(text: str, size: int = 6) -> Iterator[str]:
    for start in range(0, len(text), size):
        yield text[start : start + size]


class OpenAICompatibleTransport:
    """OpenAI 兼容协议适配器（DeepSeek / 通义 / 豆包换 base_url 与 model 即可）。"""

    def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        timeout: float,
        json_mode: bool,
    ) -> tuple[str, int, int]:
        if not settings.llm_api_key:
            # 没配 key 不是错误配置崩溃，而是“这一次模型用不了”，调用方据此降级。
            raise LLMUnavailable("模型服务未配置，可以先手动填写")

        client = _client(settings.llm_api_key, settings.llm_base_url, timeout)
        options: dict[str, object] = {}
        if json_mode:
            options["response_format"] = {"type": "json_object"}
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            timeout=timeout,
            **options,
        )
        content = response.choices[0].message.content or ""
        usage = response.usage
        return (
            content,
            int(usage.prompt_tokens) if usage and usage.prompt_tokens else 0,
            int(usage.completion_tokens) if usage and usage.completion_tokens else 0,
        )

    def stream_chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        timeout: float,
    ) -> Iterator[str]:
        if not settings.llm_api_key:
            raise LLMUnavailable("模型服务未配置，可以先手动填写")

        self.last_usage: object | None = None
        client = _client(settings.llm_api_key, settings.llm_base_url, timeout)
        stream = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            timeout=timeout,
            stream=True,
            stream_options={"include_usage": True},
        )
        for chunk in stream:
            usage = getattr(chunk, "usage", None)
            if usage is not None:
                self.last_usage = usage
            if not chunk.choices:
                continue
            content = chunk.choices[0].delta.content
            if content:
                yield content


@lru_cache(maxsize=4)
def _client(api_key: str, base_url: str, timeout: float) -> openai.OpenAI:
    # max_retries=0：解析失败要尽快降级成可手填的草稿，而不是让用户等三次超时。
    return openai.OpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout,
        max_retries=0,
    )


def _digest(messages: list[dict[str, str]]) -> str:
    payload = json.dumps(messages, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]
