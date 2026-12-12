from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
DATA_DIR = BASE_DIR.parent / "data"  # 仓库根 data/：数据库、上传件、备份都在这里
UPLOAD_DIR = DATA_DIR / "uploads"
BACKUP_DIR = DATA_DIR / "backups"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "猿助力"
    debug: bool = True
    api_prefix: str = "/api"

    database_url: str = f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"

    # --- 安全 --- 主密钥：base64 编码的 32 字节，仅从环境变量读取
    master_key: str = ""
    jwt_secret: str = "dev-only-secret-change-me-32-bytes!!"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    # --- 邮箱验证码登录 ---
    login_code_ttl_minutes: int = 5
    login_code_max_attempts: int = 5
    login_code_resend_seconds: int = 60
    # log：只写服务端日志（开发）；smtp：留给生产适配器，本阶段未实现
    email_backend: str = "log"

    # --- 建档上限（PRD v1.1，改动只改这里）---
    resume_limit: int = 3
    job_limit: int = 10
    interview_history_limit: int = 100

    # --- 免费额度 ---
    free_daily_interviews: int = 2
    free_daily_questions: int = 20

    # --- 刷题 ---
    # 今日目标：PRD 的「每天 3 题」。它是展示用目标，不是罚站用的硬上限。
    practice_daily_target: int = 3
    practice_history_limit: int = 100

    # --- 时区 --- 今日进度、每日出题都按这个时区切天（库里的时间一律是朴素 UTC）
    app_timezone: str = "Asia/Shanghai"

    # --- 每日任务 --- 进程内 APScheduler；只有单 worker 部署才成立（AGENTS 铁律 1）
    scheduler_enabled: bool = True
    daily_task_hour: int = 8

    # --- 大模型：OpenAI 兼容协议 ---
    llm_provider: str = "deepseek"
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"
    llm_vision_model: str = ""  # 仅用于 JD 截图识别，留空则禁用图片解析
    llm_timeout_seconds: float = 30.0

    # --- 前端 ---
    cors_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
