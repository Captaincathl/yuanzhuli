"""设置与隐私：偏好、外发预览、删号。

三条边界都在这个模块里：

- **开关是真实生效的**：公司名脱敏存成 `users.mask_company_names`，默认打开；关掉后
  出站请求（不只是设置页的预览）也使用同一偏好。
- **预览就是真实请求**：复用出题请求的消息形状与网关的脱敏路径，但不发请求、不读 key。
- **删号是硬删除**：逐表清空业务数据、删掉上传目录，只留一个不可逆的邮箱指纹，防止
  同一邮箱重新注册（ADR-0009）。
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..config import UPLOAD_DIR
from ..errors import AppError
from ..models import (
    AssessmentPoint,
    DebriefReport,
    DeletedAccount,
    Identity,
    InterviewSession,
    JobProfile,
    LoginCode,
    PracticeRecord,
    QuotaDay,
    RefreshToken,
    ResumeProfile,
    StudyPlan,
    StudyPlanAddition,
    StudyPlanDay,
    Turn,
    User,
    utcnow,
)
from . import interview_llm, llm
from . import jobs as job_service
from . import resumes as resume_service
from . import rubric as rubric_service
from .auth import email_fingerprint, normalize_email
from .resume_content import open_parsed

logger = logging.getLogger("app.settings")


class SettingsError(AppError):
    status_code = 400
    code = "settings_error"


class PreviewUnavailable(SettingsError):
    status_code = 409
    code = "preview_unavailable"


class AccountNotFound(SettingsError):
    status_code = 404
    code = "account_not_found"


class ConfirmationMismatch(SettingsError):
    status_code = 422
    code = "confirm_email_mismatch"

    def __init__(self) -> None:
        super().__init__("确认邮箱与当前账号不一致")


class UploadsNotRemoved(SettingsError):
    """上传件没删干净就不能删账号：宁可报错让用户重试，也不留一堆无主文件。"""

    status_code = 500
    code = "uploads_not_removed"

    def __init__(self) -> None:
        super().__init__("上传件没能删除干净，账号尚未删除，请稍后重试")


@dataclass(frozen=True)
class OutboundPreview:
    purpose: str
    model: str
    messages: tuple[dict[str, str], ...]
    placeholders: tuple[str, ...]
    note: str


def company_masking_enabled(db: Session, user_id: str) -> bool:
    value = db.scalar(select(User.mask_company_names).where(User.id == user_id))
    # 老库或异常情况下没有这一列的值：按默认打开处理，不能悄悄改成不脱敏。
    return True if value is None else bool(value)


def update_preferences(
    db: Session, user_id: str, *, mask_company_names: bool
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AccountNotFound("账号不存在")
    user.mask_company_names = int(bool(mask_company_names))
    db.commit()
    return user


def outbound_preview(db: Session, user_id: str) -> OutboundPreview:
    """用用户自己的档案拼出真实出题请求，再走网关同一条脱敏路径。"""
    jobs = job_service.list_jobs(db, user_id)
    if not jobs:
        raise PreviewUnavailable("还没有岗位档案：先建一个岗位，才能看到真正会外发的内容")

    resumes = resume_service.list_resumes(db, user_id)
    resume_row = next((row for row in resumes if row.is_default), resumes[0] if resumes else None)
    job_row = jobs[0]

    resume_context: dict[str, object] | None = None
    resume_label = "无简历"
    if resume_row is not None:
        resume_context = {
            "id": resume_row.id,
            "name": resume_row.name,
            "direction": resume_row.direction,
            "parsed": open_parsed(resume_row.parsed, resume_row.secrets_enc),
        }
        resume_label = resume_row.name

    job_context = {
        "id": job_row.id,
        "company": job_service.company_of(job_row),
        "title": job_row.title,
        "jd_parsed": job_service.jd_parsed_of(job_row),
    }
    messages = interview_llm.plan_messages(
        mode="resume_job" if resume_context else "job_only",
        strength="standard",
        resume=resume_context,
        job=job_context,
        rubric=rubric_service.current(db),
    )
    preview = llm.preview(
        purpose="question",
        messages=messages,
        mask_companies=company_masking_enabled(db, user_id),
    )
    return OutboundPreview(
        purpose=preview.purpose,
        model=preview.model,
        messages=preview.messages,
        placeholders=preview.placeholders,
        note=(
            f"以「{resume_label}」和最近更新的岗位「{job_row.title}」为例拼出的出题请求；"
            "这就是真正会发出去的请求体（开关会改变其中的公司名）。"
        ),
    )


def delete_account_confirmed(
    db: Session,
    user_id: str,
    email: str,
    *,
    now: datetime | None = None,
) -> None:
    user = db.get(User, user_id)
    if user is None:
        raise AccountNotFound("账号不存在")
    if normalize_email(email) != normalize_email(user.email):
        raise ConfirmationMismatch()
    delete_account(db, user_id, now=now)


def delete_account(db: Session, user_id: str, *, now: datetime | None = None) -> None:
    """硬删除：业务表逐表清空 + 上传目录删除，只保留不可逆的邮箱指纹。"""
    user = db.get(User, user_id)
    if user is None:
        raise AccountNotFound("账号不存在")
    moment = now or utcnow()
    email = user.email

    # 先删文件再删库：文件删不掉时直接报错，账号与墓碑都不动，
    # 避免「用户行没了、个人文件还在」这种最糟的中间态。
    _remove_uploads(user_id)

    # 先立墓碑：删号后同一邮箱不能再登录，但库里不留邮箱明文。
    db.execute(
        sqlite_insert(DeletedAccount)
        .values(email_hash=email_fingerprint(email), deleted_at=moment)
        .on_conflict_do_nothing()
    )

    # 会话子表没有到 users 的直接外键，必须显式按会话清；不依赖级联。
    session_ids = select(InterviewSession.id).where(InterviewSession.user_id == user_id)
    db.execute(delete(DebriefReport).where(DebriefReport.session_id.in_(session_ids)))
    db.execute(delete(Turn).where(Turn.session_id.in_(session_ids)))
    db.execute(delete(AssessmentPoint).where(AssessmentPoint.session_id.in_(session_ids)))
    db.execute(delete(InterviewSession).where(InterviewSession.user_id == user_id))
    plan_ids = select(StudyPlan.id).where(StudyPlan.user_id == user_id)
    db.execute(delete(StudyPlanAddition).where(StudyPlanAddition.user_id == user_id))
    db.execute(delete(StudyPlanDay).where(StudyPlanDay.plan_id.in_(plan_ids)))
    db.execute(delete(StudyPlan).where(StudyPlan.user_id == user_id))
    db.execute(delete(PracticeRecord).where(PracticeRecord.user_id == user_id))
    db.execute(delete(QuotaDay).where(QuotaDay.user_id == user_id))
    db.execute(delete(JobProfile).where(JobProfile.user_id == user_id))
    db.execute(delete(ResumeProfile).where(ResumeProfile.user_id == user_id))
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user_id))
    db.execute(delete(Identity).where(Identity.user_id == user_id))
    db.execute(delete(LoginCode).where(LoginCode.email == email))
    db.execute(delete(User).where(User.id == user_id))
    db.commit()


def _remove_uploads(user_id: str) -> None:
    """上传件按用户目录归档；目录不存在（当前简历只收文本）也要走通这条路径。

    失败必须显性报错：吞掉异常会让「硬删除」变成「删了账号但文件还在」。
    """
    target = UPLOAD_DIR / user_id
    try:
        if target.is_dir():
            shutil.rmtree(target)
        if UPLOAD_DIR.is_dir():
            for path in UPLOAD_DIR.iterdir():
                if path.is_file() and path.name.startswith(user_id):
                    path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("删号时上传件清理失败 user=%s error=%s", user_id, type(exc).__name__)
        raise UploadsNotRemoved() from exc
