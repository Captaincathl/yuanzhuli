"""测试统一用临时 SQLite，绝不碰 data/app.db。

必须在任何 `app.*` 导入之前设置 DATABASE_URL：`app.config.settings` 与
`app.db.engine` 都是导入期单例，等到 fixture 里再改就晚了。

临时目录不用 tempfile.mkdtemp：Windows 沙箱给 mkdtemp 出来的目录一只只写
OWNER RIGHTS 的 ACL，SQLite 建库文件会被拒（unable to open database file）。
用 Path.mkdir 继承 .test-tmp/ 的 ACL 就正常。

建表走 Alembic（`_schema`），不建在内存里、也不用 create_all：测试跑的必须是
真实迁移链，否则「迁移写得对不对」永远没人验。
"""

import atexit
import base64
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_TMP_DIR = BACKEND_DIR / ".test-tmp"
TEST_TMP_DIR.mkdir(parents=True, exist_ok=True)

_RUN_DIR = TEST_TMP_DIR / f"run-{os.getpid()}-{uuid4().hex[:8]}"
_RUN_DIR.mkdir()
os.environ["DATABASE_URL"] = f"sqlite:///{(_RUN_DIR / 'test.db').as_posix()}"
# 定时任务默认不在测试里启动：否则每条用例都会多一个后台线程，还可能真去写库
os.environ["SCHEDULER_ENABLED"] = "false"
# 落库加密在导入期不读密钥，但任何用例都可能触发；给测试一把固定的 32 字节钥匙。
os.environ["MASTER_KEY"] = base64.b64encode(b"test-key-test-key-test-key-12345").decode()

atexit.register(shutil.rmtree, _RUN_DIR, ignore_errors=True)

# 每条用例之后清空的业务表。按外键依赖排序：先子表后父表。
_CLEANED_TABLES = (
    "debrief_reports",
    "practice_records",
    "questions",
    "study_plan_additions",
    "study_plan_days",
    "study_plans",
    "turns",
    "assessment_points",
    "interview_sessions",
    "quota_days",
    "job_profiles",
    "resume_profiles",
    "rubric_anchors",
    "rubric_versions",
    "refresh_tokens",
    "login_codes",
    "identities",
    "deleted_accounts",
    "users",
)


def temp_database_url(name: str) -> str:
    """每次调用给一个独立的 SQLite 文件，返回 SQLAlchemy URL。"""
    return f"sqlite:///{(_RUN_DIR / f'{name}.db').as_posix()}"


def clear_login_codes(email: str) -> None:
    """清掉某邮箱的验证码记录，让同一测试里可以立刻再发一次（绕开 60 秒节流）。"""
    from sqlalchemy import text

    from app.db import engine

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM login_codes WHERE email = :email"), {"email": email})


@dataclass
class FakeChatTransport:
    """模型供应商的测试替身：记录实际出站内容，按需返回文本或抛错。"""

    reply: str = "{}"
    error: Exception | None = None
    prompt_tokens: int = 11
    completion_tokens: int = 7
    calls: list[dict[str, object]] = field(default_factory=list)

    def chat(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        temperature: float,
        timeout: float,
        json_mode: bool,
    ) -> tuple[str, int, int]:
        self.calls.append(
            {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "timeout": timeout,
                "json_mode": json_mode,
            }
        )
        if self.error is not None:
            raise self.error
        return self.reply, self.prompt_tokens, self.completion_tokens


@dataclass
class RecordingSender:
    """发信端口的测试替身：真实的 log 适配器只写日志，测试要拿到明文码。"""

    sent: list[tuple[str, str, int]] = field(default_factory=list)

    def send_login_code(self, *, to: str, code: str, ttl_minutes: int) -> None:
        self.sent.append((to, code, ttl_minutes))


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    from app.migrations import upgrade_head

    upgrade_head()


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db():
    from app.db import SessionLocal

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _clean_tables():
    yield
    from app.db import engine

    with engine.begin() as connection:
        for table in _CLEANED_TABLES:
            connection.exec_driver_sql(f"DELETE FROM {table}")


@pytest.fixture
def sender() -> RecordingSender:
    return RecordingSender()
