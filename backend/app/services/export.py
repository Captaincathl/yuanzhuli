"""全量数据导出：一个 JSON 装下账号、档案、会话、报告、练习记录与学习计划。

导出给的是**用户自己的明文**：`parsed` 里的占位符会回填、加密的公司名/原文会解密，
否则「导出」只是一份占位符，没有带走数据的意义。会话里的档案是快照视图，与档案
删除无关；`practice_records` / `study_plans` 由 10 / 11 建表后按同一形状填充。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    AssessmentPoint,
    DebriefReport,
    InterviewSession,
    JobProfile,
    PracticeRecord,
    Question,
    QuotaDay,
    ResumeProfile,
    StudyPlan,
    StudyPlanDay,
    Turn,
    User,
    utcnow,
)
from ..security import crypto
from . import resume_content
from . import sessions as session_service
from .jobs import company_of, jd_parsed_of, jd_text_of
from .settings import AccountNotFound, company_masking_enabled

logger = logging.getLogger("app.export")

SCHEMA_VERSION = 2  # 2：加上 practice_records 与 study_plans（ADR-0009）


def build_export(db: Session, user_id: str) -> dict[str, object]:
    user = db.get(User, user_id)
    if user is None:
        raise AccountNotFound("账号不存在")

    resumes = db.scalars(
        select(ResumeProfile)
        .where(ResumeProfile.user_id == user_id)
        .order_by(ResumeProfile.created_at, ResumeProfile.id)
    ).all()
    jobs = db.scalars(
        select(JobProfile)
        .where(JobProfile.user_id == user_id)
        .order_by(JobProfile.created_at, JobProfile.id)
    ).all()
    sessions = db.scalars(
        select(InterviewSession)
        .where(InterviewSession.user_id == user_id)
        .order_by(InterviewSession.started_at, InterviewSession.id)
    ).all()
    quota_rows = db.scalars(
        select(QuotaDay)
        .where(QuotaDay.user_id == user_id)
        .order_by(QuotaDay.day_date)
    ).all()

    turns_by_session: dict[str, list[Turn]] = {}
    points_by_session: dict[str, list[AssessmentPoint]] = {}
    for session in sessions:
        turns_by_session[session.id] = list(
            db.scalars(select(Turn).where(Turn.session_id == session.id).order_by(Turn.idx))
        )
        points_by_session[session.id] = list(
            db.scalars(
                select(AssessmentPoint)
                .where(AssessmentPoint.session_id == session.id)
                .order_by(AssessmentPoint.idx)
            )
        )
    reports = list(
        db.scalars(
            select(DebriefReport)
            .where(
                DebriefReport.session_id.in_(
                    select(InterviewSession.id).where(InterviewSession.user_id == user_id)
                )
            )
            .order_by(DebriefReport.generated_at, DebriefReport.id)
        )
    )
    practice_rows = db.execute(
        select(PracticeRecord, Question)
        .join(Question, Question.id == PracticeRecord.question_id)
        .where(PracticeRecord.user_id == user_id)
        .order_by(PracticeRecord.created_at, PracticeRecord.id)
    ).all()
    plans = db.scalars(
        select(StudyPlan)
        .where(StudyPlan.user_id == user_id)
        .order_by(StudyPlan.created_at, StudyPlan.id)
    ).all()
    plan_days: dict[str, list[StudyPlanDay]] = {
        plan.id: list(
            db.scalars(
                select(StudyPlanDay)
                .where(StudyPlanDay.plan_id == plan.id)
                .order_by(StudyPlanDay.day_date)
            )
        )
        for plan in plans
    }
    stems = _question_stems(
        db,
        {
            question_id
            for day_rows in plan_days.values()
            for row in day_rows
            for question_id in row.question_ids or ()
        },
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "app": "猿助力",
        "exported_at": _iso(utcnow()),
        "account": {
            "id": user.id,
            "email": user.email,
            "plan": user.plan,
            "status": user.status,
            "email_verified_at": _iso(user.email_verified_at),
            "created_at": _iso(user.created_at),
        },
        "preferences": {
            "mask_company_names": company_masking_enabled(db, user_id),
        },
        "resumes": [_resume_out(row) for row in resumes],
        "jobs": [_job_out(row) for row in jobs],
        "sessions": [
            _session_out(
                row,
                points_by_session.get(row.id, []),
                turns_by_session.get(row.id, []),
            )
            for row in sessions
        ],
        # 08 的报告表、10 的练习记录、11 的计划表都按同一形状导出
        "reports": [_report_out(row) for row in reports],
        "practice_records": [
            {
                "id": record.id,
                "question_id": record.question_id,
                "stem": question.stem,
                "result": record.result,
                "created_at": _iso(record.created_at),
            }
            for record, question in practice_rows
        ],
        "study_plans": [
            {
                "id": plan.id,
                "status": plan.status,
                "created_at": _iso(plan.created_at),
                "days": [
                    {
                        "date": day.day_date,
                        "done": bool(day.done),
                        "questions": [
                            {"id": question_id, "stem": stems.get(question_id)}
                            for question_id in day.question_ids or ()
                        ],
                    }
                    for day in plan_days.get(plan.id, [])
                ],
            }
            for plan in plans
        ],
        "quota": [
            {
                "day_date": row.day_date,
                "interviews_used": row.interviews_used,
                "questions_used": row.questions_used,
            }
            for row in quota_rows
        ],
    }


def _resume_out(row: ResumeProfile) -> dict[str, object]:
    return {
        "id": row.id,
        "name": row.name,
        "direction": row.direction,
        "is_default": bool(row.is_default),
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "deleted": row.deleted_at is not None,
        "parsed": resume_content.open_parsed(row.parsed, row.secrets_enc),
        "raw_text": _decrypt(row.raw_text_enc, "简历原文"),
    }


def _job_out(row: JobProfile) -> dict[str, object]:
    parsed = jd_parsed_of(row)
    return {
        "id": row.id,
        "company": company_of(row),
        "title": row.title,
        "source": row.source,
        "status": row.status,
        "jd_text": jd_text_of(row),
        "jd_parsed": parsed,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "deleted": row.deleted_at is not None,
    }


def _session_out(
    row: InterviewSession,
    points: list[AssessmentPoint],
    turns: list[Turn],
) -> dict[str, object]:
    return {
        "id": row.id,
        "mode": row.mode,
        "status": row.status,
        "resume": session_service.resume_snapshot_view(row.resume_snapshot),
        "job": session_service.job_snapshot_view(row.job_snapshot),
        "rounds_used": row.rounds_used,
        "round_budget": row.round_budget,
        "min_rounds": row.min_rounds,
        "scoring_version": row.scoring_version,
        "incomplete": bool(row.incomplete),
        "started_at": _iso(row.started_at),
        "last_activity_at": _iso(row.last_activity_at),
        "ended_at": _iso(row.ended_at),
        "expires_at": _iso(row.expires_at),
        "points": [
            {
                "idx": point.idx,
                "label": point.label,
                "dimension": point.dimension,
                "target_layers": point.target_layers,
                "layers_used": point.layers_used,
                "evidence_state": point.evidence_state,
            }
            for point in points
        ],
        "turns": [
            {
                "idx": turn.idx,
                "question": turn.question,
                "answer": turn.answer,
                "quality": turn.quality,
                "dimension": turn.dimension,
                "score": turn.score,
                "structure_score": turn.structure_score,
                "evidence": list(turn.evidence or []),
                "insufficient": bool(turn.insufficient),
                "hint_used": bool(turn.hint_used),
                "created_at": _iso(turn.created_at),
            }
            for turn in turns
        ],
    }


def _report_out(row: DebriefReport) -> dict[str, object]:
    return {
        "id": row.id,
        "session_id": row.session_id,
        "scoring_version": row.scoring_version,
        "status": row.status,
        "generated_at": _iso(row.generated_at),
        "payload": row.payload,
    }


def _question_stems(db: Session, question_ids: set[str]) -> dict[str, str]:
    if not question_ids:
        return {}
    return dict(
        db.execute(select(Question.id, Question.stem).where(Question.id.in_(question_ids))).all()
    )


def _iso(moment: datetime | None) -> str | None:
    # 库里是朴素 UTC；导出必须带时区，离开这个库之后仍然可解释。
    if moment is None:
        return None
    return moment.replace(tzinfo=UTC).isoformat()


def _decrypt(blob: bytes | None, label: str) -> str | None:
    if not blob:
        return None
    try:
        return crypto.decrypt_text(blob)
    except crypto.DecryptionError as exc:
        logger.warning("%s 无法解密，导出里按空值处理: %s", label, type(exc).__name__)
        return None
