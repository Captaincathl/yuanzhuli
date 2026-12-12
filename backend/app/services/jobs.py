"""岗位档案：建档、状态流转、软删除。

和简历共用同一套上限机制（`active_count_subquery` 嵌进 INSERT），不做第二套写法。
公司名与 JD 原文落库前加密；`jd_parsed` 只放职责/要求/关键词，正文里出现公司名时
替换成 `[公司]`，避免公司名从 JSON 里漏成明文。
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    LargeBinary,
    String,
    Text,
    insert,
    literal,
    select,
)
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError
from ..models import JobProfile, new_id, utcnow
from ..security import crypto
from .archives import active_count_subquery

logger = logging.getLogger("app.jobs")

COMPANY_MAX = 80
TITLE_MAX = 80
JD_TEXT_MAX = 20_000
JD_ITEM_MAX = 300
JD_ITEM_COUNT = 20
KEYWORD_MAX = 30
KEYWORD_COUNT = 20
STATUSES = ("todo", "applied", "interviewing")
SOURCES = ("text", "image")
_COMPANY_SCRUBBED = "[公司]"

_COLUMNS = (
    "id",
    "user_id",
    "company_enc",
    "title",
    "source",
    "status",
    "jd_text_enc",
    "jd_parsed",
    "created_at",
    "updated_at",
)


class JobError(AppError):
    status_code = 400
    code = "job_error"


class JobNotFound(JobError):
    status_code = 404
    code = "job_not_found"

    def __init__(self) -> None:
        super().__init__("岗位档案不存在，可能已被删除")


class JobLimitExceeded(JobError):
    status_code = 409
    code = "limit_exceeded"

    def __init__(self, limit: int) -> None:
        super().__init__(
            f"岗位档案最多 {limit} 个，请先删除一个",
            extra={"limit": limit},
        )


class JobInvalid(AppError):
    status_code = 422
    code = "invalid_job"


def list_jobs(db: Session, user_id: str) -> list[JobProfile]:
    rows = db.scalars(
        select(JobProfile)
        .where(JobProfile.user_id == user_id, JobProfile.deleted_at.is_(None))
        .order_by(JobProfile.updated_at.desc(), JobProfile.created_at.desc())
    ).all()
    return list(rows)


def get_job(db: Session, user_id: str, job_id: str) -> JobProfile:
    row = db.scalar(
        select(JobProfile).where(
            JobProfile.id == job_id,
            JobProfile.user_id == user_id,
            JobProfile.deleted_at.is_(None),
        )
    )
    if row is None:
        raise JobNotFound()
    return row


def create_job(
    db: Session,
    user_id: str,
    *,
    company: str,
    title: str,
    source: str = "text",
    status: str = "todo",
    jd_text: str | None = None,
    jd_parsed: Any = None,
    now: datetime | None = None,
) -> JobProfile:
    cleaned_company = _text(company, COMPANY_MAX, "公司", required=True)
    cleaned_title = _text(title, TITLE_MAX, "岗位名", required=True)
    cleaned_source = _normalize_source(source)
    cleaned_status = _normalize_status(status)
    cleaned_text = _clean_jd_text(jd_text)
    parsed = _scrub_company(normalize_jd_parsed(jd_parsed), cleaned_company)

    moment = now or utcnow()
    job_id = new_id()
    count = active_count_subquery(JobProfile, user_id)

    statement = insert(JobProfile).from_select(
        list(_COLUMNS),
        select(
            literal(job_id, String(36)),
            literal(user_id, String(36)),
            literal(crypto.encrypt_text(cleaned_company), LargeBinary),
            literal(cleaned_title, Text),
            literal(cleaned_source, Text),
            literal(cleaned_status, Text),
            literal(crypto.encrypt_text(cleaned_text) if cleaned_text else None, LargeBinary),
            literal(parsed, JSON),
            literal(moment, DateTime),
            literal(moment, DateTime),
        ).where(count < settings.job_limit),
    )
    result = db.execute(statement)
    if result.rowcount == 0:
        db.rollback()
        raise JobLimitExceeded(settings.job_limit)
    db.commit()
    return get_job(db, user_id, job_id)


_UNSET = object()


def update_job(
    db: Session,
    user_id: str,
    job_id: str,
    *,
    company: object = _UNSET,
    title: object = _UNSET,
    source: object = _UNSET,
    status: object = _UNSET,
    jd_text: object = _UNSET,
    jd_parsed: object = _UNSET,
    now: datetime | None = None,
) -> JobProfile:
    row = get_job(db, user_id, job_id)
    moment = now or utcnow()
    changed = False

    old_company = company_of(row)
    new_company = old_company

    if company is not _UNSET:
        new_company = _text(company, COMPANY_MAX, "公司", required=True)
        row.company_enc = crypto.encrypt_text(new_company)
        changed = True

    if title is not _UNSET:
        row.title = _text(title, TITLE_MAX, "岗位名", required=True)
        changed = True

    if source is not _UNSET:
        row.source = _normalize_source(source)
        changed = True

    if status is not _UNSET:
        row.status = _normalize_status(status)
        changed = True

    if jd_text is not _UNSET:
        cleaned_text = _clean_jd_text(jd_text)
        row.jd_text_enc = crypto.encrypt_text(cleaned_text) if cleaned_text else None
        changed = True

    if jd_parsed is not _UNSET:
        row.jd_parsed = _scrub_company(normalize_jd_parsed(jd_parsed), new_company)
        changed = True
    elif company is not _UNSET:
        # 公司改名后，旧正文里的旧公司名与正文里的新公司名都不能以明文留在 JSON 里。
        scrubbed = _scrub_company(_as_parsed(row.jd_parsed), old_company)
        row.jd_parsed = _scrub_company(scrubbed, new_company)

    if changed:
        row.updated_at = moment
    db.commit()
    return row


def delete_job(
    db: Session, user_id: str, job_id: str, *, now: datetime | None = None
) -> None:
    row = get_job(db, user_id, job_id)
    row.deleted_at = now or utcnow()
    db.commit()


def company_of(row: JobProfile) -> str:
    return _decrypt(row.company_enc, "公司名") or ""


def jd_text_of(row: JobProfile) -> str | None:
    return _decrypt(row.jd_text_enc, "JD 原文")


def jd_parsed_of(row: JobProfile) -> dict[str, Any]:
    return _as_parsed(row.jd_parsed)


def normalize_jd_parsed(payload: Any) -> dict[str, Any]:
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise JobInvalid("JD 解析内容必须是对象")
    return {
        "responsibilities": _text_list(
            payload.get("responsibilities"), "职责", JD_ITEM_COUNT, JD_ITEM_MAX
        ),
        "requirements": _text_list(
            payload.get("requirements"), "要求", JD_ITEM_COUNT, JD_ITEM_MAX
        ),
        "keywords": _text_list(
            payload.get("keywords"), "关键词", KEYWORD_COUNT, KEYWORD_MAX, dedupe=True
        ),
    }


def _as_parsed(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return normalize_jd_parsed({})
    try:
        return normalize_jd_parsed(payload)
    except JobInvalid:
        return normalize_jd_parsed({})


def _scrub_company(parsed: dict[str, Any], company: str) -> dict[str, Any]:
    variants = _company_variants(company)
    if not variants:
        return parsed
    for key in ("responsibilities", "requirements", "keywords"):
        scrubbed: list[str] = []
        for item in parsed.get(key, []):
            for variant in variants:
                item = item.replace(variant, _COMPANY_SCRUBBED)
            scrubbed.append(item)
        parsed[key] = scrubbed
    return parsed


_CITY_PREFIXES = (
    "北京",
    "上海",
    "深圳",
    "杭州",
    "广州",
    "成都",
    "南京",
    "武汉",
    "西安",
    "苏州",
    "厦门",
    "长沙",
    "重庆",
    "天津",
)
_COMPANY_SUFFIXES = (
    "股份有限公司",
    "有限责任公司",
    "集团有限公司",
    "有限公司",
    "集团",
    "科技",
    "网络",
    "信息技术",
    "公司",
)


def _company_variants(company: str) -> list[str]:
    """公司名可能被模型写短：把城市前缀、公司后缀剥掉，连同全名一起替换。"""
    if not company:
        return []
    variants: set[str] = {company}
    core = company
    for prefix in _CITY_PREFIXES:
        if core.startswith(prefix) and len(core) - len(prefix) >= 2:
            core = core[len(prefix) :]
            variants.add(core)
            break
    for suffix in _COMPANY_SUFFIXES:
        if core.endswith(suffix) and len(core) - len(suffix) >= 2:
            core = core[: -len(suffix)]
            variants.add(core)
    for suffix in _COMPANY_SUFFIXES:
        if company.endswith(suffix) and len(company) - len(suffix) >= 2:
            variants.add(company[: -len(suffix)])
    return sorted((item for item in variants if len(item) >= 2), key=len, reverse=True)


def _decrypt(blob: bytes | None, label: str) -> str | None:
    if not blob:
        return None
    try:
        return crypto.decrypt_text(blob)
    except crypto.DecryptionError as exc:
        # 密钥换了或密文坏了：读出来只能是空值；主密钥缺失仍按 503 暴露，不静默降级。
        logger.warning("%s 无法解密，按空值返回: %s", label, type(exc).__name__)
        return None


def _normalize_status(value: Any) -> str:
    status = str(value).strip()
    if status not in STATUSES:
        raise JobInvalid("状态只能是待投 / 已投 / 面试中")
    return status


def _normalize_source(value: Any) -> str:
    source = str(value).strip()
    if source not in SOURCES:
        raise JobInvalid("来源只能是文本或截图")
    return source


def _clean_jd_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > JD_TEXT_MAX:
        raise JobInvalid(f"JD 文本最多 {JD_TEXT_MAX} 字")
    return text


def _text(value: Any, limit: int, label: str, *, required: bool = False) -> str:
    if value is None:
        text = ""
    elif isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise JobInvalid(f"{label}格式不对")
    else:
        text = str(value).strip()
    if required and not text:
        raise JobInvalid(f"{label}不能为空")
    if len(text) > limit:
        raise JobInvalid(f"{label}最多 {limit} 个字")
    return text


def _text_list(
    value: Any,
    label: str,
    count_limit: int,
    item_limit: int,
    *,
    dedupe: bool = False,
) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise JobInvalid(f"{label}必须是数组")
    items: list[str] = []
    for entry in value:
        item = _text(entry, item_limit, label)
        if item and (not dedupe or item not in items):
            items.append(item)
    if len(items) > count_limit:
        raise JobInvalid(f"{label}最多 {count_limit} 条")
    return items
