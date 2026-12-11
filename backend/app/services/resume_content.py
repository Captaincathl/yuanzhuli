"""简历结构化内容 v1：规范化、敏感值加密落库、读出时回填。

**存储不变量：** `resume_profiles.parsed` 只放占位符（`[姓名_1]`、`[公司_2]`），真实值
进 `secrets_enc`（AES-256-GCM）。这一条与 `docs/DOMAIN-MODEL.md` §7 一致：JSON 一旦
序列化就没法按字段解密，所以敏感值不能塞在 JSON 里；`secrets_enc` 是内容保险柜，
不是出站请求的脱敏映射表（后者只在 `llm.complete()` 的调用栈里存活）。

v1 的字段形状就是合同：基本信息 / 摘要 / 技能 / 项目 / 工作经历 / 教育。未知字段丢弃，
越界或类型不对直接 422——解析草稿和用户手填走同一条校验，不搞两套。
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from ..errors import AppError
from ..security import crypto
from . import masking

logger = logging.getLogger("app.resume_content")

SUMMARY_MAX = 2000
PROJECT_SUMMARY_MAX = 1000
EXPERIENCE_SUMMARY_MAX = 1000
PROJECT_COUNT = 20
EXPERIENCE_COUNT = 20
EDUCATION_COUNT = 10
SKILL_COUNT = 60
SKILL_MAX = 40
HIGHLIGHT_COUNT = 10
HIGHLIGHT_MAX = 200

_TEXT_LIMITS = {
    "name": 40,
    "title": 80,
    "location": 40,
    "phone": 40,
    "email": 120,
    "school": 80,
    "major": 40,
    "degree": 20,
    "period": 40,
    "role": 40,
    "company": 80,
    "summary": SUMMARY_MAX,
}

# 落库前必须加密的字段：姓名/手机/邮箱在 basics，公司名在每段工作经历里。
_SECRET_KINDS = {
    "name": "姓名",
    "phone": "手机",
    "email": "邮箱",
}


class ResumeInvalid(AppError):
    status_code = 422
    code = "invalid_resume"


def empty_draft() -> dict[str, Any]:
    return {
        "basics": {
            "name": "",
            "title": "",
            "years": None,
            "location": "",
            "phone": "",
            "email": "",
        },
        "summary": "",
        "skills": [],
        "projects": [],
        "experience": [],
        "education": [],
    }


def has_content(parsed: dict[str, Any] | None) -> bool:
    if not parsed:
        return False
    basics = parsed.get("basics") or {}
    if any(basics.get(key) for key in ("name", "title", "years", "location", "phone", "email")):
        return True
    if parsed.get("summary"):
        return True
    return any(parsed.get(key) for key in ("skills", "projects", "experience", "education"))


def normalize_parsed(payload: Any) -> dict[str, Any]:
    """把任意来源（模型、用户）的结构化内容收成 v1 形状；空对象保持为空对象。"""
    if not isinstance(payload, dict):
        raise ResumeInvalid("解析内容必须是对象")
    if not payload:
        return {}

    basics_payload = payload.get("basics") or {}
    if not isinstance(basics_payload, dict):
        raise ResumeInvalid("basics 必须是对象")

    basics = {
        "name": _text(basics_payload.get("name"), _TEXT_LIMITS["name"], "姓名"),
        "title": _text(basics_payload.get("title"), _TEXT_LIMITS["title"], "职位"),
        "years": _years(basics_payload.get("years")),
        "location": _text(basics_payload.get("location"), _TEXT_LIMITS["location"], "城市"),
        "phone": _text(basics_payload.get("phone"), _TEXT_LIMITS["phone"], "手机"),
        "email": _text(basics_payload.get("email"), _TEXT_LIMITS["email"], "邮箱"),
    }

    summary = _text(payload.get("summary"), SUMMARY_MAX, "自我介绍")

    skills: list[str] = []
    raw_skills = payload.get("skills") or []
    if not isinstance(raw_skills, list):
        raise ResumeInvalid("skills 必须是数组")
    for item in raw_skills:
        skill = _text(item, SKILL_MAX, "技能")
        if skill and skill not in skills:
            skills.append(skill)
    if len(skills) > SKILL_COUNT:
        raise ResumeInvalid(f"技能最多 {SKILL_COUNT} 项")

    projects = [
        _project(item) for item in _items(payload.get("projects"), "projects", PROJECT_COUNT)
    ]
    experience = [
        _experience(item)
        for item in _items(payload.get("experience"), "experience", EXPERIENCE_COUNT)
    ]
    education = [
        _education(item) for item in _items(payload.get("education"), "education", EDUCATION_COUNT)
    ]

    return {
        "basics": basics,
        "summary": summary,
        "skills": skills,
        "projects": [item for item in projects if _project_has_content(item)],
        "experience": [item for item in experience if _experience_has_content(item)],
        "education": [item for item in education if _education_has_content(item)],
    }


def seal_parsed(payload: Any) -> tuple[dict[str, Any], bytes | None]:
    """规范化 + 把敏感值换成占位符，返回 (可写库的 parsed, 加密后的 secrets)。"""
    stored = normalize_parsed(payload)
    if not stored:
        return {}, None
    stored, secrets = _extract_secrets(stored)
    if not secrets:
        return stored, None
    blob = crypto.encrypt_text(json.dumps(secrets, ensure_ascii=False))
    return stored, blob


def open_parsed(stored: dict[str, Any] | None, secrets_enc: bytes | None) -> dict[str, Any]:
    if not isinstance(stored, dict) or not stored:
        return {}
    secrets = decode_secrets(secrets_enc)
    return masking.restore_value(stored, secrets)


def decode_secrets(blob: bytes | None) -> dict[str, str]:
    if not blob:
        return {}
    try:
        data = json.loads(crypto.decrypt_text(blob))
    except (crypto.DecryptionError, json.JSONDecodeError) as exc:
        # 主密钥换了或密文坏了：宁可让用户看到占位符，也不要 500 打不开档案。
        logger.warning("secrets_enc 无法解密，按占位符返回: %s", type(exc).__name__)
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(key): str(value) for key, value in data.items() if isinstance(value, str)}


def _extract_secrets(stored: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    secrets: dict[str, str] = {}
    counters: dict[str, int] = {}
    assigned: dict[tuple[str, str], str] = {}

    def placeholder(kind: str, value: str) -> str:
        if not value or masking.is_placeholder(value):
            return value
        key = (kind, value)
        existing = assigned.get(key)
        if existing is not None:
            return existing
        index = counters.get(kind, 0) + 1
        counters[kind] = index
        result = f"[{kind}_{index}]"
        assigned[key] = result
        secrets[result] = value
        return result

    basics = stored["basics"]
    for field, kind in _SECRET_KINDS.items():
        basics[field] = placeholder(kind, basics.get(field, ""))
    for item in stored["experience"]:
        item["company"] = placeholder("公司", item.get("company", ""))
    return stored, secrets


def _items(value: Any, field: str, limit: int) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ResumeInvalid(f"{field} 必须是数组")
    if len(value) > limit:
        raise ResumeInvalid(f"{field} 最多 {limit} 项")
    return value


def _project(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ResumeInvalid("projects 的每一项必须是对象")
    highlights_payload = payload.get("highlights") or []
    if not isinstance(highlights_payload, list):
        raise ResumeInvalid("projects.highlights 必须是数组")
    highlights = [
        _text(item, HIGHLIGHT_MAX, "项目亮点") for item in highlights_payload[:HIGHLIGHT_COUNT]
    ]
    return {
        "name": _text(payload.get("name"), _TEXT_LIMITS["name"], "项目名"),
        "role": _text(payload.get("role"), _TEXT_LIMITS["role"], "项目角色"),
        "period": _text(payload.get("period"), _TEXT_LIMITS["period"], "项目时间"),
        "summary": _text(payload.get("summary"), PROJECT_SUMMARY_MAX, "项目描述"),
        "highlights": [item for item in highlights if item],
    }


def _experience(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ResumeInvalid("experience 的每一项必须是对象")
    return {
        "company": _text(payload.get("company"), _TEXT_LIMITS["company"], "公司"),
        "title": _text(payload.get("title"), _TEXT_LIMITS["title"], "职位"),
        "period": _text(payload.get("period"), _TEXT_LIMITS["period"], "工作时间"),
        "summary": _text(payload.get("summary"), EXPERIENCE_SUMMARY_MAX, "工作描述"),
    }


def _education(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ResumeInvalid("education 的每一项必须是对象")
    return {
        "school": _text(payload.get("school"), _TEXT_LIMITS["school"], "学校"),
        "major": _text(payload.get("major"), _TEXT_LIMITS["major"], "专业"),
        "degree": _text(payload.get("degree"), _TEXT_LIMITS["degree"], "学历"),
        "period": _text(payload.get("period"), _TEXT_LIMITS["period"], "在校时间"),
    }


def _project_has_content(item: dict[str, Any]) -> bool:
    return bool(item["name"] or item["role"] or item["summary"] or item["highlights"])


def _experience_has_content(item: dict[str, Any]) -> bool:
    return bool(item["company"] or item["title"] or item["summary"])


def _education_has_content(item: dict[str, Any]) -> bool:
    return bool(item["school"] or item["major"] or item["degree"])


def _text(value: Any, limit: int, label: str) -> str:
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ResumeInvalid(f"{label}格式不对")
    text = str(value).strip()
    if len(text) > limit:
        raise ResumeInvalid(f"{label}最多 {limit} 个字")
    return text


_YEARS = re.compile(r"(\d{1,2})")


def _years(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        years = int(value)
    elif isinstance(value, str):
        match = _YEARS.search(value)
        if match is None:
            return None
        years = int(match.group(1))
    else:
        return None
    if 0 <= years <= 60:
        return years
    return None
