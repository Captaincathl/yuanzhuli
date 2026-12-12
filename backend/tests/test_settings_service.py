"""设置与隐私的服务层：偏好、外发预览、导出、删号。

这些用例只走服务入口，不关心 HTTP 形状；接口契约在 test_settings_api.py。
"""

from __future__ import annotations

import base64
import json

import pytest
from sqlalchemy import func, select

from app.models import (
    AssessmentPoint,
    DebriefReport,
    DeletedAccount,
    InterviewSession,
    JobProfile,
    PracticeRecord,
    QuotaDay,
    RefreshToken,
    ResumeProfile,
    StudyPlan,
    StudyPlanAddition,
    StudyPlanDay,
    Turn,
    User,
    new_id,
    utcnow,
)
from app.security import crypto
from app.services import auth, export, llm, practice, rubric
from app.services import sessions as session_service
from app.services import settings as settings_service
from app.services.interview_llm import InterviewLLMPort
from app.services.jobs import create_job
from app.services.resumes import create_resume

from .conftest import TEST_TMP_DIR, FakeChatTransport, RecordingSender

COMPANY = "北京字节跳动科技有限公司"
NAME = "张三"


@pytest.fixture(autouse=True)
def _seed_rubric(db) -> None:
    rubric.ensure_bundled(db)


def _user(db, email: str = "privacy@example.com") -> User:
    user = User(
        id=new_id(),
        email=email,
        email_verified_at=utcnow(),
        created_at=utcnow(),
    )
    db.add(user)
    db.commit()
    return user


def _resume(db, user: User, *, name: str = NAME):
    return create_resume(
        db,
        user.id,
        name="后端版",
        direction="后端",
        parsed={
            "basics": {"name": name, "phone": "13800138000", "title": "后端工程师"},
            "skills": ["Go", "MySQL"],
            "projects": [{"name": "订单系统", "summary": "把下单链路改成事件驱动"}],
            "experience": [{"company": COMPANY, "title": "后端工程师"}],
        },
    )


def _job(db, user: User):
    return create_job(
        db,
        user.id,
        company=COMPANY,
        title="后端工程师",
        jd_text="公司：北京字节跳动科技有限公司\n负责交易链路。",
        jd_parsed={"responsibilities": ["负责交易链路"], "keywords": ["Go"]},
    )


def _session(db, user: User, job: JobProfile, resume: ResumeProfile) -> InterviewSession:
    rubric.ensure_bundled(db)
    moment = utcnow()
    session = InterviewSession(
        id=new_id(),
        user_id=user.id,
        resume_snapshot={
            "id": resume.id,
            "name": resume.name,
            "direction": resume.direction,
            "parsed": resume.parsed,
        },
        job_snapshot={
            "id": job.id,
            "company_enc": base64.b64encode(job.company_enc).decode("ascii"),
            "title": job.title,
            "jd_parsed": job.jd_parsed,
        },
        mode="resume_job",
        status="finished",
        round_budget=12,
        min_rounds=8,
        rounds_used=8,
        scoring_version="v1",
        quota_charged=1,
        incomplete=0,
        started_at=moment,
        last_activity_at=moment,
        expires_at=moment,
        ended_at=moment,
    )
    db.add(session)
    db.flush()  # 子表有外键，先落会话行
    point = AssessmentPoint(
        id=new_id(),
        session_id=session.id,
        idx=0,
        label="订单系统的取舍",
        dimension="project_depth",
        target_layers=3,
        layers_used=3,
        evidence_state="resolved",
    )
    turn = Turn(
        id=new_id(),
        session_id=session.id,
        point_id=point.id,
        idx=0,
        question="讲讲订单系统。",
        answer="我们改成事件驱动。",
        quality="answered",
        dimension="project_depth",
        score=4,
        structure_score=3,
        evidence=["我们改成事件驱动"],
        insufficient=0,
        hint_used=0,
        created_at=moment,
    )
    db.add_all([point, turn])
    db.commit()
    return session


def _seed_account(db) -> tuple[User, ResumeProfile, JobProfile, InterviewSession]:
    user = _user(db)
    resume = _resume(db, user)
    job = _job(db, user)
    session = _session(db, user, job, resume)
    return user, resume, job, session


def test_company_masking_is_on_by_default_and_can_be_switched_off(db) -> None:
    user = _user(db)

    assert settings_service.company_masking_enabled(db, user.id) is True

    settings_service.update_preferences(db, user.id, mask_company_names=False)
    assert settings_service.company_masking_enabled(db, user.id) is False

    settings_service.update_preferences(db, user.id, mask_company_names=True)
    assert settings_service.company_masking_enabled(db, user.id) is True


def test_outbound_preview_is_the_masked_request_body(db) -> None:
    user = _user(db)
    _resume(db, user)
    _job(db, user)

    preview = settings_service.outbound_preview(db, user.id)

    assert preview.messages[0]["role"] == "system"
    user_content = "\n".join(
        message["content"] for message in preview.messages if message["role"] == "user"
    )
    assert NAME not in user_content
    assert COMPANY not in user_content
    assert "13800138000" not in user_content
    assert "[姓名_1]" in user_content
    assert "[公司_1]" in user_content
    assert preview.placeholders


def test_turning_masking_off_changes_what_would_be_sent(db) -> None:
    user = _user(db)
    _resume(db, user)
    _job(db, user)

    settings_service.update_preferences(db, user.id, mask_company_names=False)
    preview = settings_service.outbound_preview(db, user.id)
    user_content = "\n".join(
        message["content"] for message in preview.messages if message["role"] == "user"
    )

    assert COMPANY in user_content
    assert "[公司_" not in user_content
    # 姓名/手机与开关无关，仍然脱敏。
    assert NAME not in user_content


def test_outbound_preview_needs_a_job_archive(db) -> None:
    user = _user(db)
    _resume(db, user)

    with pytest.raises(settings_service.PreviewUnavailable):
        settings_service.outbound_preview(db, user.id)


def test_export_bundle_carries_every_archive_and_session_in_one_document(db) -> None:
    user, resume, job, session = _seed_account(db)
    raw_text = f"{NAME}\n手机：13800138000"
    resume.raw_text_enc = crypto.encrypt_text(raw_text)
    db.add(QuotaDay(user_id=user.id, day_date="2026-12-12", interviews_used=1))
    db.commit()

    bundle = export.build_export(db, user.id)

    assert bundle["account"]["email"] == user.email
    assert bundle["preferences"]["mask_company_names"] is True
    assert len(bundle["resumes"]) == 1
    exported_resume = bundle["resumes"][0]
    # 导出的必须是用户自己的明文，不是占位符；原文也要能带走。
    assert exported_resume["raw_text"] == raw_text
    assert exported_resume["parsed"]["basics"]["name"] == NAME
    assert exported_resume["parsed"]["basics"]["phone"] == "13800138000"
    assert len(bundle["jobs"]) == 1
    assert bundle["jobs"][0]["company"] == COMPANY
    assert bundle["jobs"][0]["jd_text"].startswith("公司：")
    assert len(bundle["sessions"]) == 1
    assert bundle["sessions"][0]["id"] == session.id
    assert bundle["sessions"][0]["job"]["company"] == COMPANY
    assert bundle["sessions"][0]["points"][0]["label"] == "订单系统的取舍"
    assert bundle["sessions"][0]["turns"][0]["answer"] == "我们改成事件驱动。"
    assert bundle["quota"][0]["interviews_used"] == 1
    # 这个人还没有报告、练习记录与计划：字段先占位，形状不再变。
    assert bundle["reports"] == []
    assert bundle["practice_records"] == []
    assert bundle["study_plans"] == []


def test_export_bundle_carries_practice_records_and_the_study_plan(db) -> None:
    user, *_ = _seed_account(db)
    practice.ensure_bundled(db)
    question = practice.list_questions(db)[0]
    db.add(
        PracticeRecord(
            id=new_id(),
            user_id=user.id,
            question_id=question.id,
            result="unknown",
            created_at=utcnow(),
        )
    )
    plan = StudyPlan(id=new_id(), user_id=user.id, status="active")
    db.add(plan)
    db.flush()
    db.add(
        StudyPlanDay(
            id=new_id(),
            plan_id=plan.id,
            day_date="2026-12-13",
            question_ids=[question.id],
            done=0,
        )
    )
    db.commit()

    bundle = export.build_export(db, user.id)

    assert len(bundle["practice_records"]) == 1
    assert bundle["practice_records"][0]["question_id"] == question.id
    assert bundle["practice_records"][0]["stem"] == question.stem
    assert bundle["practice_records"][0]["result"] == "unknown"
    assert len(bundle["study_plans"]) == 1
    exported_plan = bundle["study_plans"][0]
    assert exported_plan["status"] == "active"
    assert exported_plan["days"][0]["date"] == "2026-12-13"
    assert exported_plan["days"][0]["questions"][0]["id"] == question.id
    assert exported_plan["days"][0]["questions"][0]["stem"] == question.stem


def test_export_never_leaks_another_users_archives(db) -> None:
    user, *_ = _seed_account(db)
    other = _user(db, "other@example.com")
    _resume(db, other, name="李四")

    bundle = export.build_export(db, user.id)

    assert len(bundle["resumes"]) == 1
    assert "李四" not in str(bundle)


def test_export_bundle_includes_the_debrief_report(db) -> None:
    user, _resume_row, _job_row, session = _seed_account(db)
    db.add(
        DebriefReport(
            id=new_id(),
            session_id=session.id,
            scoring_version="v1",
            status="basic",
            payload={"dimensions": [], "actions": []},
            generated_at=utcnow(),
        )
    )
    db.commit()

    bundle = export.build_export(db, user.id)

    assert len(bundle["reports"]) == 1
    report = bundle["reports"][0]
    assert report["session_id"] == session.id
    assert report["scoring_version"] == "v1"
    assert report["payload"]["dimensions"] == []


def test_delete_account_hard_deletes_every_row_and_keeps_only_a_fingerprint(
    db, monkeypatch
) -> None:
    user, _resume_row, _job_row, session = _seed_account(db)
    db.add(
        DebriefReport(
            id=new_id(),
            session_id=session.id,
            scoring_version="v1",
            status="basic",
            payload={},
            generated_at=utcnow(),
        )
    )
    db.add(
        RefreshToken(
            id=new_id(),
            user_id=user.id,
            token_hash=new_id(),
            family_id=new_id(),
            expires_at=utcnow(),
            created_at=utcnow(),
        )
    )
    db.add(QuotaDay(user_id=user.id, day_date="2026-12-12", interviews_used=1))
    practice.ensure_bundled(db)
    question = practice.list_questions(db)[0]
    db.add(
        PracticeRecord(
            id=new_id(),
            user_id=user.id,
            question_id=question.id,
            result="known",
            created_at=utcnow(),
        )
    )
    plan = StudyPlan(id=new_id(), user_id=user.id, status="active")
    db.add(plan)
    db.flush()
    plan_day = StudyPlanDay(
        id=new_id(),
        plan_id=plan.id,
        day_date="2026-12-13",
        question_ids=[question.id],
        done=0,
    )
    db.add(plan_day)
    db.flush()
    db.add(
        StudyPlanAddition(
            id=new_id(),
            user_id=user.id,
            session_id=session.id,
            plan_day_id=plan_day.id,
            question_ids=[question.id],
        )
    )
    db.commit()

    # 上传目录指到测试临时区，不碰仓库里的 data/uploads（conftest 的约定）。
    upload_root = TEST_TMP_DIR / f"uploads-{user.id}"
    monkeypatch.setattr(settings_service, "UPLOAD_DIR", upload_root)
    upload_dir = upload_root / user.id
    upload_dir.mkdir(parents=True)
    (upload_dir / "resume.pdf").write_bytes(b"%PDF-1.4 fake")

    email = user.email
    try:
        settings_service.delete_account(db, user.id)
    finally:
        if upload_root.exists():
            for child in upload_root.rglob("*"):
                if child.is_file():
                    child.unlink()
            for child in sorted(upload_root.rglob("*"), reverse=True):
                if child.is_dir():
                    child.rmdir()
            upload_root.rmdir()

    assert db.get(User, user.id) is None
    # 逐表确认是硬删除，不是打标记：会话关联的子表也要一起消失。
    for model in (
        ResumeProfile,
        JobProfile,
        InterviewSession,
        AssessmentPoint,
        Turn,
        DebriefReport,
        PracticeRecord,
        StudyPlan,
        StudyPlanAddition,
        StudyPlanDay,
        QuotaDay,
        RefreshToken,
    ):
        assert db.scalar(select(func.count()).select_from(model)) == 0, model.__name__

    assert not upload_dir.exists()
    tombstone = db.scalar(select(DeletedAccount))
    assert tombstone is not None
    assert tombstone.email_hash == auth.email_fingerprint(email)
    assert email not in tombstone.email_hash


def test_uploads_are_removed_before_the_account_row(db, monkeypatch) -> None:
    user, *_ = _seed_account(db)

    def fail(_user_id: str) -> None:
        raise settings_service.UploadsNotRemoved()

    monkeypatch.setattr(settings_service, "_remove_uploads", fail)

    with pytest.raises(settings_service.UploadsNotRemoved):
        settings_service.delete_account(db, user.id)

    # 文件没删干净就不能留下「账号已删、文件还在」的中间态。
    assert db.get(User, user.id) is not None
    assert db.scalar(select(func.count()).select_from(DeletedAccount)) == 0


def test_company_masking_switch_changes_what_interview_questions_send(db, monkeypatch) -> None:
    user = _user(db)
    resume = _resume(db, user)
    job = _job(db, user)
    plan = json.dumps(
        {
            "points": [
                {"label": f"考核点 {index}", "dimension": "technical", "target_layers": 3}
                for index in range(4)
            ]
        },
        ensure_ascii=False,
    )
    fake = FakeChatTransport(reply=plan)
    monkeypatch.setattr(llm, "_transport", fake)

    def start() -> str:
        before = len(fake.calls)
        session_service.create_session(
            db,
            user.id,
            job_id=job.id,
            resume_id=resume.id,
            port=InterviewLLMPort(
                mask_companies=settings_service.company_masking_enabled(db, user.id)
            ),
        )
        # 出题请求是这次 create_session 的第一条模型调用，不是随后的追问；
        # system prompt 里的 [公司_1] 只是格式示例，不参与断言。
        call = fake.calls[before]
        return "\n".join(
            str(message["content"])
            for message in call["messages"]
            if message.get("role") != "system"
        )

    settings_service.update_preferences(db, user.id, mask_company_names=False)
    sent_off = start()
    assert COMPANY in sent_off
    assert "[公司_" not in sent_off
    assert NAME not in sent_off

    settings_service.update_preferences(db, user.id, mask_company_names=True)
    sent_on = start()
    assert COMPANY not in sent_on
    assert "[公司_1]" in sent_on


def test_deleted_email_cannot_request_a_code_or_verify_again(db) -> None:
    user = _user(db)
    settings_service.delete_account(db, user.id)
    sender = RecordingSender()

    with pytest.raises(auth.AccountDeleted):
        auth.request_login_code(db, user.email, sender)

    assert sender.sent == []

    with pytest.raises(auth.AccountDeleted):
        auth.verify_login_code(db, user.email, "123456")


def test_deleting_a_missing_account_is_a_readable_error(db) -> None:
    with pytest.raises(settings_service.AccountNotFound):
        settings_service.delete_account(db, new_id())
