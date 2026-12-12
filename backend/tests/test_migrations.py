"""迁移是唯一建表入口：`upgrade head` 之后认证、简历、岗位表就位，且可重复执行。"""

from alembic import command
from sqlalchemy import create_engine, inspect

from app.migrations import alembic_config

from .conftest import temp_database_url

AUTH_TABLES = {
    "users",
    "login_codes",
    "refresh_tokens",
    "identities",
    "deleted_accounts",
    "resume_profiles",
    "job_profiles",
    "rubric_versions",
    "rubric_anchors",
    "interview_sessions",
    "assessment_points",
    "turns",
    "quota_days",
    "questions",
    "practice_records",
    "study_plans",
    "study_plan_days",
    "study_plan_additions",
}


def _tables(database_url: str) -> set[str]:
    return set(inspect(create_engine(database_url)).get_table_names())


def test_upgrade_head_creates_auth_tables() -> None:
    database_url = temp_database_url("migrate")

    command.upgrade(alembic_config(database_url), "head")

    assert _tables(database_url) >= AUTH_TABLES


def test_resume_profiles_has_the_secrets_column() -> None:
    database_url = temp_database_url("columns")

    command.upgrade(alembic_config(database_url), "head")

    columns = {
        column["name"]
        for column in inspect(create_engine(database_url)).get_columns("resume_profiles")
    }
    assert {"parsed", "raw_text_enc", "secrets_enc", "parsed_text_hash"} <= columns


def test_job_profiles_has_the_edit_and_encrypted_columns() -> None:
    database_url = temp_database_url("job-columns")

    command.upgrade(alembic_config(database_url), "head")

    columns = {
        column["name"]
        for column in inspect(create_engine(database_url)).get_columns("job_profiles")
    }
    assert {"company_enc", "jd_text_enc", "jd_parsed", "status", "updated_at"} <= columns


def test_interview_tables_have_the_engine_columns() -> None:
    database_url = temp_database_url("interview-columns")

    command.upgrade(alembic_config(database_url), "head")

    inspector = inspect(create_engine(database_url))
    session_columns = {column["name"] for column in inspector.get_columns("interview_sessions")}
    point_columns = {column["name"] for column in inspector.get_columns("assessment_points")}
    turn_columns = {column["name"] for column in inspector.get_columns("turns")}
    assert {
        "current_question",
        "current_point_idx",
        "last_activity_at",
        "incomplete",
    } <= session_columns
    assert {"layers_used", "evidence_state", "target_layers"} <= point_columns
    assert {"score", "structure_score", "evidence", "insufficient", "quality"} <= turn_columns


def test_debrief_reports_table_caches_the_report_payload() -> None:
    database_url = temp_database_url("report-columns")

    command.upgrade(alembic_config(database_url), "head")

    columns = {
        column["name"]
        for column in inspect(create_engine(database_url)).get_columns("debrief_reports")
    }
    assert {"session_id", "scoring_version", "status", "payload", "generated_at"} <= columns


def test_users_carry_the_company_masking_switch() -> None:
    database_url = temp_database_url("settings-columns")

    command.upgrade(alembic_config(database_url), "head")

    columns = {
        column["name"]
        for column in inspect(create_engine(database_url)).get_columns("users")
    }
    assert "mask_company_names" in columns


def test_study_plan_tables_carry_the_schedule_columns() -> None:
    database_url = temp_database_url("study-plan-columns")

    command.upgrade(alembic_config(database_url), "head")

    inspector = inspect(create_engine(database_url))
    day_columns = {column["name"] for column in inspector.get_columns("study_plan_days")}
    assert {"plan_id", "day_date", "question_ids", "done"} <= day_columns
    # I22：同一个人同时只能有一份 active 计划，靠部分唯一索引在库里兜住
    indexes = {index["name"]: index for index in inspector.get_indexes("study_plans")}
    assert indexes["ux_study_plan_active"]["unique"]


def test_a_report_can_only_be_added_to_the_plan_once() -> None:
    """I24：同一份复盘的加入凭据唯一，重复点击在库层就被挡住。"""
    database_url = temp_database_url("plan-additions")

    command.upgrade(alembic_config(database_url), "head")

    inspector = inspect(create_engine(database_url))
    columns = {column["name"] for column in inspector.get_columns("study_plan_additions")}
    assert {"user_id", "session_id", "plan_day_id", "question_ids"} <= columns
    constraints = {
        constraint["name"]: constraint
        for constraint in inspector.get_unique_constraints("study_plan_additions")
    }
    assert constraints["ux_plan_addition_report"]["column_names"] == ["user_id", "session_id"]


def test_upgrade_head_is_repeatable() -> None:
    database_url = temp_database_url("repeat")
    config = alembic_config(database_url)

    command.upgrade(config, "head")
    command.upgrade(config, "head")

    assert _tables(database_url) >= AUTH_TABLES
