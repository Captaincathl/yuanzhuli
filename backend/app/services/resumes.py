"""简历档案：建档、改名/编辑、复制、设默认、软删除。

两条硬约束落在数据库而不是「记得检查」：

- **上限**：INSERT 时用 `INSERT … SELECT … WHERE count < limit`，单条语句在 SQLite 的
  写锁里完成判定，并发两个请求不可能同时看到「还差一个名额」。裸 SQL 也绕不过去。
- **至多一份默认**：部分唯一索引 `ux_resume_default`，切换默认先清旧再置新，同一事务内完成。

软删除只是 `deleted_at` 置值：不再计入上限、不出现在列表，但旧会话的快照与档案无关，
删了也不影响已经生成的报告。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Integer,
    LargeBinary,
    String,
    Text,
    case,
    insert,
    literal,
    select,
    update,
)
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError
from ..models import ResumeProfile, new_id, utcnow
from . import resume_content
from .archives import active_count_subquery
from .resume_content import ResumeInvalid

NAME_MAX = 40
DIRECTION_MAX = 40
COPY_SUFFIX = " 副本"
_COLUMNS = (
    "id",
    "user_id",
    "name",
    "direction",
    "is_default",
    "raw_text_enc",
    "parsed",
    "secrets_enc",
    "parsed_text_hash",
    "created_at",
    "updated_at",
)


class ResumeError(AppError):
    status_code = 400
    code = "resume_error"


class ResumeNotFound(ResumeError):
    status_code = 404
    code = "resume_not_found"

    def __init__(self) -> None:
        super().__init__("简历档案不存在，可能已被删除")


class ResumeLimitExceeded(ResumeError):
    status_code = 409
    code = "limit_exceeded"

    def __init__(self, limit: int) -> None:
        super().__init__(
            f"简历档案最多 {limit} 份，请先删除或替换一份",
            extra={"limit": limit},
        )


def list_resumes(db: Session, user_id: str) -> list[ResumeProfile]:
    """更新时间倒序；软删除的不出现。"""
    rows = db.scalars(
        select(ResumeProfile)
        .where(
            ResumeProfile.user_id == user_id,
            ResumeProfile.deleted_at.is_(None),
        )
        .order_by(*_recent_first())
    ).all()
    return list(rows)


def get_resume(db: Session, user_id: str, resume_id: str) -> ResumeProfile:
    row = db.scalar(
        select(ResumeProfile).where(
            ResumeProfile.id == resume_id,
            ResumeProfile.user_id == user_id,
            ResumeProfile.deleted_at.is_(None),
        )
    )
    if row is None:
        raise ResumeNotFound()
    return row


def create_resume(
    db: Session,
    user_id: str,
    *,
    name: str,
    direction: str | None = None,
    parsed: dict[str, object] | None = None,
    now: datetime | None = None,
) -> ResumeProfile:
    cleaned_name = _clean_name(name)
    cleaned_direction = _clean_direction(direction)
    payload = parsed if parsed is not None else {}
    stored_parsed, secrets_blob = resume_content.seal_parsed(payload)
    moment = now or utcnow()
    resume_id = new_id()
    count = active_count_subquery(ResumeProfile, user_id)

    statement = insert(ResumeProfile).from_select(
        list(_COLUMNS),
        select(
            literal(resume_id, String(36)),
            literal(user_id, String(36)),
            literal(cleaned_name, Text),
            literal(cleaned_direction, Text),
            # 第一份自动成为默认；之后的默认由用户显式切换
            case((count == 0, literal(1)), else_=0),
            literal(None, LargeBinary),
            literal(stored_parsed, JSON),
            literal(secrets_blob, LargeBinary),
            literal(None, String(64)),
            literal(moment, DateTime),
            literal(moment, DateTime),
        ).where(count < settings.resume_limit),
    )
    result = db.execute(statement)
    if result.rowcount == 0:
        db.rollback()
        raise ResumeLimitExceeded(settings.resume_limit)
    db.commit()
    return get_resume(db, user_id, resume_id)


def copy_resume(
    db: Session,
    user_id: str,
    source_id: str,
    *,
    now: datetime | None = None,
) -> ResumeProfile:
    """独立副本：名称带「副本」，内容深拷贝（JSON 列是独立行），默认标记不继承。"""
    source = get_resume(db, user_id, source_id)
    moment = now or utcnow()
    copy_id = new_id()
    count = active_count_subquery(ResumeProfile, user_id)

    statement = insert(ResumeProfile).from_select(
        list(_COLUMNS),
        select(
            literal(copy_id, String(36)),
            ResumeProfile.user_id,
            literal(_copy_name(source.name), Text),
            ResumeProfile.direction,
            literal(0, Integer),
            ResumeProfile.raw_text_enc,
            ResumeProfile.parsed,
            ResumeProfile.secrets_enc,
            ResumeProfile.parsed_text_hash,
            literal(moment, DateTime),
            literal(moment, DateTime),
        ).where(
            ResumeProfile.id == source.id,
            ResumeProfile.user_id == user_id,
            ResumeProfile.deleted_at.is_(None),
            count < settings.resume_limit,
        ),
    )
    result = db.execute(statement)
    if result.rowcount == 0:
        db.rollback()
        # 名额不够，还是源档案刚好被删了？两者给不同的可操作提示。
        if _exists(db, user_id, source_id):
            raise ResumeLimitExceeded(settings.resume_limit)
        raise ResumeNotFound()
    db.commit()
    return get_resume(db, user_id, copy_id)


_UNSET = object()


def update_resume(
    db: Session,
    user_id: str,
    resume_id: str,
    *,
    name: object = _UNSET,
    direction: object = _UNSET,
    parsed: object = _UNSET,
    is_default: object = _UNSET,
    now: datetime | None = None,
) -> ResumeProfile:
    row = get_resume(db, user_id, resume_id)
    moment = now or utcnow()
    content_changed = False

    if name is not _UNSET:
        row.name = _clean_name(name)  # type: ignore[arg-type]
        content_changed = True
    if direction is not _UNSET:
        row.direction = _clean_direction(direction)  # type: ignore[arg-type]
        content_changed = True
    if parsed is not _UNSET:
        if not isinstance(parsed, dict):
            raise ResumeInvalid("parsed 必须是对象")
        row.parsed, row.secrets_enc = resume_content.seal_parsed(parsed)
        # 手工改过的内容不再对应原来的原文；再次解析同一段原文时应该重新生成。
        row.parsed_text_hash = None
        content_changed = True
    if is_default is not _UNSET:
        if is_default and not row.is_default:
            _clear_defaults(db, user_id, keep=row.id)
            row.is_default = 1
        elif not is_default and row.is_default:
            # 默认是一个“角色”，切换方式是把另一份设为默认；置空会让列表失去预选项。
            raise ResumeInvalid("默认简历不能置空；把另一份设为默认即可")

    # 设默认只改角色，不改内容，所以不动 updated_at：列表的“更新时间”仍指内容修改。
    if content_changed:
        row.updated_at = moment
    db.commit()
    return row


def delete_resume(
    db: Session,
    user_id: str,
    resume_id: str,
    *,
    now: datetime | None = None,
) -> None:
    """软删除：不再占名额；删掉默认那本时，把最近更新的另一本顶上来。"""
    row = get_resume(db, user_id, resume_id)
    moment = now or utcnow()
    was_default = bool(row.is_default)

    # 先落删除与清默认：部分唯一索引不允许「旧默认还在、新默认已置」的中间态。
    db.execute(
        update(ResumeProfile)
        .where(
            ResumeProfile.id == row.id,
            ResumeProfile.user_id == user_id,
            ResumeProfile.deleted_at.is_(None),
        )
        .values(deleted_at=moment, is_default=0)
    )
    if was_default:
        replacement = db.scalar(
            select(ResumeProfile)
            .where(
                ResumeProfile.user_id == user_id,
                ResumeProfile.deleted_at.is_(None),
                ResumeProfile.id != row.id,
            )
            .order_by(*_recent_first())
            .limit(1)
        )
        if replacement is not None:
            replacement.is_default = 1
    db.commit()


def _recent_first():
    return (ResumeProfile.updated_at.desc(), ResumeProfile.created_at.desc())


def _clear_defaults(db: Session, user_id: str, *, keep: str) -> None:
    db.execute(
        update(ResumeProfile)
        .where(
            ResumeProfile.user_id == user_id,
            ResumeProfile.deleted_at.is_(None),
            ResumeProfile.id != keep,
            ResumeProfile.is_default == 1,
        )
        .values(is_default=0)
    )


def _exists(db: Session, user_id: str, resume_id: str) -> bool:
    return (
        db.scalar(
            select(ResumeProfile.id).where(
                ResumeProfile.id == resume_id,
                ResumeProfile.user_id == user_id,
                ResumeProfile.deleted_at.is_(None),
            )
        )
        is not None
    )


def _clean_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        raise ResumeInvalid("简历档案需要一个名字")
    if len(cleaned) > NAME_MAX:
        raise ResumeInvalid(f"名字最多 {NAME_MAX} 个字")
    return cleaned


def _clean_direction(direction: str | None) -> str | None:
    if direction is None:
        return None
    cleaned = direction.strip()
    if not cleaned:
        return None
    if len(cleaned) > DIRECTION_MAX:
        raise ResumeInvalid(f"方向最多 {DIRECTION_MAX} 个字")
    return cleaned


def _copy_name(name: str) -> str:
    room = NAME_MAX - len(COPY_SUFFIX)
    return f"{name[:room]}{COPY_SUFFIX}"
