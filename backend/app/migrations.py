"""唯一的建表入口：进程启动与测试都走 Alembic，不用 create_all 走捷径。"""

from pathlib import Path

from alembic import command
from alembic.config import Config

from .config import settings

BACKEND_DIR = Path(__file__).resolve().parent.parent


def alembic_config(database_url: str | None = None) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url or settings.database_url)
    return config


def upgrade_head(database_url: str | None = None) -> None:
    """可重复执行：Alembic 用 alembic_version 记录进度，已到 head 就是空操作。"""
    command.upgrade(alembic_config(database_url), "head")
