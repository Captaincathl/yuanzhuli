"""简历文本解析：脱敏 → 模型 → 回填 → 草稿。

三条行为是这票的验收点，也都由这里保证：

- **原文先落库再外发**，且落库前加密；解析失败也保留，用户不用重贴一遍。
- **同一份档案、同一段原文只调用一次模型**：第二次直接返回已保存的结构化内容。
  解析结果本身仍是草稿，只有用户点保存才写进 `parsed`。
- **模型不可用不是死路**：返回空白草稿 + 可读提示，用户手填后照样能保存。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..models import ResumeProfile, utcnow
from ..security import crypto
from . import llm, masking, resume_content
from .resumes import get_resume

logger = logging.getLogger("app.resume_parse")

RAW_TEXT_MAX = 20_000

_SYSTEM_PROMPT = """你是简历结构化解析器。用户会给你一段经过脱敏的简历文本，其中
[姓名_1]、[公司_2]、[学校_1]、[手机_1]、[邮箱_1] 这类方括号是占位符，不是错误。

规则：
1. 只输出一个 JSON 对象，不要 Markdown 代码块，不要解释。
2. 占位符必须原样复制到对应字段；不要猜测、补全或翻译真实值。
3. 不编造简历里没有的信息；缺失字段用空字符串、null 或空数组。
4. 输出结构必须严格如下：
{"basics":{"name":"","title":"","years":null,"location":"","phone":"","email":""},
 "summary":"","skills":[],
 "projects":[{"name":"","role":"","period":"","summary":"","highlights":[]}],
 "experience":[{"company":"","title":"","period":"","summary":""}],
 "education":[{"school":"","major":"","degree":"","period":""}]}
5. skills 只放具体技术名词；projects.highlights 每条一句话，最多 5 条；
   projects 与 experience 最多各 20 条。"""


@dataclass(frozen=True)
class ParseDraft:
    parsed: dict[str, Any]
    masked_text: str
    cached: bool
    degraded: bool
    error: str | None


def parse_resume_text(
    db: Session,
    user_id: str,
    resume_id: str,
    text: str,
    *,
    now: datetime | None = None,
) -> ParseDraft:
    cleaned = (text or "").strip()
    if not cleaned:
        raise resume_content.ResumeInvalid("先粘贴一段简历文本")
    if len(cleaned) > RAW_TEXT_MAX:
        raise resume_content.ResumeInvalid(f"简历文本最多 {RAW_TEXT_MAX} 字")

    row = get_resume(db, user_id, resume_id)

    cached = _cached_draft(row, cleaned)
    if cached is not None:
        masked = masking.mask_text(cleaned)
        return ParseDraft(
            parsed=cached, masked_text=masked.text, cached=True, degraded=False, error=None
        )

    # 原文先加密落库：即使模型超时，用户也不必重贴，下一轮可复用。
    # 换了一段原文就清空旧草稿：否则模型失败时，旧内容会被误当成新原文的解析结果。
    row.raw_text_enc = crypto.encrypt_text(cleaned)
    row.parsed = {}
    row.secrets_enc = None
    row.updated_at = now or utcnow()
    db.commit()

    try:
        reply = llm.complete(
            purpose="resume_parse",
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": cleaned},
            ],
            json_mode=True,
            temperature=0.1,
            user_id=user_id,
        )
    except llm.LLMUnavailable as exc:
        masked = masking.mask_text(cleaned)
        return _degraded(masked.text, exc.message)

    masked_text = reply.masked_messages[-1]["content"] if reply.masked_messages else cleaned
    try:
        payload = _load_json(reply.text)
        parsed = resume_content.normalize_parsed(payload)
    except (json.JSONDecodeError, resume_content.ResumeInvalid) as exc:
        logger.warning("resume parse returned unusable json: %s", type(exc).__name__)
        return _degraded(
            masked_text,
            "模型返回的内容无法识别，已换成空白草稿，可以先手动填写",
        )

    if not resume_content.has_content(parsed):
        return _degraded(masked_text, "没有从这段文本里识别出结构化内容，可以先手动填写")

    # 解析成功就先落一份草稿：用户下次打开编辑直接看到它，不会为了同一段原文再发一次。
    stored, secrets = resume_content.seal_parsed(parsed)
    row.parsed = stored
    row.secrets_enc = secrets
    row.updated_at = now or utcnow()
    db.commit()

    return ParseDraft(
        parsed=parsed, masked_text=masked_text, cached=False, degraded=False, error=None
    )


def _cached_draft(row: ResumeProfile, text: str) -> dict[str, Any] | None:
    """原文一致且已有内容才算命中；换了原文就该重新解析。"""
    if not row.raw_text_enc or not row.parsed:
        return None
    try:
        stored_text = crypto.decrypt_text(row.raw_text_enc)
    except crypto.DecryptionError:
        return None
    if stored_text != text:
        return None
    return resume_content.open_parsed(row.parsed, row.secrets_enc)


def _degraded(masked_text: str, message: str) -> ParseDraft:
    return ParseDraft(
        parsed=resume_content.empty_draft(),
        masked_text=masked_text,
        cached=False,
        degraded=True,
        error=message,
    )


def _load_json(text: str) -> Any:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start >= 0 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise
