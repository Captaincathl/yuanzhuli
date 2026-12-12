"""JD 文本解析：走同一个模型网关，脱敏 → 解析 → 回填。

解析结果只是草稿，用户确认并保存后才成为岗位档案。模型不可用时返回空白草稿，
用户可以手填公司/岗位/职责/要求/关键词，不阻塞建档。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from . import llm, masking
from .jobs import (
    COMPANY_MAX,
    JD_TEXT_MAX,
    TITLE_MAX,
    JobInvalid,
    normalize_jd_parsed,
)
from .llm_json import load_json_object

logger = logging.getLogger("app.job_parse")

_SYSTEM_PROMPT = """你是招聘 JD 结构化解析器。用户会给你一段经过脱敏的 JD 文本，其中
[公司_1]、[薪资_1] 这类方括号是占位符，不是错误。

规则：
1. 只输出一个 JSON 对象，不要 Markdown 代码块，不要解释。
2. 占位符必须原样复制到对应字段；不要猜测、补全或翻译真实值。
3. 不编造 JD 里没有的信息；缺失字段用空字符串或空数组。
4. 输出结构必须严格如下：
{"company":"","title":"","responsibilities":[],"requirements":[],"keywords":[]}
5. responsibilities / requirements 每条一句话，最多各 20 条；
   keywords 只放技术或能力名词，最多 20 个。
6. 公司名只放在 company 字段，不要在职责/要求里重复公司名。"""


@dataclass(frozen=True)
class JdDraft:
    company: str
    title: str
    responsibilities: list[str]
    requirements: list[str]
    keywords: list[str]
    masked_text: str
    degraded: bool
    error: str | None


def parse_jd_text(user_id: str, text: str, *, mask_companies: bool = True) -> JdDraft:
    cleaned = (text or "").strip()
    if not cleaned:
        raise JobInvalid("先粘贴一段 JD 文本")
    if len(cleaned) > JD_TEXT_MAX:
        raise JobInvalid(f"JD 文本最多 {JD_TEXT_MAX} 字")

    try:
        reply = llm.complete(
            purpose="jd_parse",
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": cleaned},
            ],
            json_mode=True,
            temperature=0.1,
            mask_companies=mask_companies,
            user_id=user_id,
        )
    except llm.LLMUnavailable as exc:
        masked = masking.mask_text(cleaned, mask_companies=mask_companies)
        return _blank(masked.text, exc.message)

    masked_text = reply.masked_input or cleaned
    try:
        payload = load_json_object(reply.text)
        draft = _draft_from_payload(payload, masked_text)
    except (ValueError, JobInvalid) as exc:
        logger.warning("jd parse returned unusable output: %s", type(exc).__name__)
        return _blank(masked_text, "模型返回的内容无法识别，已换成空白草稿，可以先手动填写")

    if not _has_content(draft):
        return _blank(masked_text, "没有从这段 JD 里识别出结构化内容，可以先手动填写")
    return draft


def _draft_from_payload(payload: dict[str, Any], masked_text: str) -> JdDraft:
    parsed = normalize_jd_parsed(payload)
    return JdDraft(
        company=_text(payload.get("company"), COMPANY_MAX, "公司"),
        title=_text(payload.get("title"), TITLE_MAX, "岗位名"),
        responsibilities=parsed["responsibilities"],
        requirements=parsed["requirements"],
        keywords=parsed["keywords"],
        masked_text=masked_text,
        degraded=False,
        error=None,
    )


def _has_content(draft: JdDraft) -> bool:
    return bool(
        draft.company
        or draft.title
        or draft.responsibilities
        or draft.requirements
        or draft.keywords
    )


def _blank(masked_text: str, message: str) -> JdDraft:
    return JdDraft(
        company="",
        title="",
        responsibilities=[],
        requirements=[],
        keywords=[],
        masked_text=masked_text,
        degraded=True,
        error=message,
    )


def _text(value: Any, limit: int, label: str) -> str:
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise JobInvalid(f"{label}格式不对")
    text = str(value).strip()
    if len(text) > limit:
        raise JobInvalid(f"{label}最多 {limit} 个字")
    return text
