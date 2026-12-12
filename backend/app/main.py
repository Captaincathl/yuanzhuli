import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.auth import router as auth_router
from .api.errors import app_error_handler, validation_error_handler
from .api.jobs import router as jobs_router
from .api.practice import router as practice_router
from .api.resumes import router as resumes_router
from .api.sessions import router as sessions_router
from .api.settings import router as settings_router
from .config import settings
from .db import SessionLocal
from .errors import AppError
from .migrations import upgrade_head
from .scheduler import build_scheduler
from .services import practice, rubric

logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 建表只走 Alembic：开发库和生产库是同一套迁移，升级路径从第一天就被走过。
    upgrade_head()
    with SessionLocal() as db:
        rubric.ensure_bundled(db)  # 内置评分口径就位；幂等，已有的版本不重写
        practice.ensure_bundled(db)  # 内置题库就位；同样幂等，只补缺的、改文案

    # 每日 8:00 出题。调度器起不来也不挡服务：页面会显示「今日暂无任务」。
    app.state.study_scheduler = None
    if settings.scheduler_enabled:
        try:
            scheduler = build_scheduler()
            scheduler.start()
            app.state.study_scheduler = scheduler
        except Exception:
            logger.exception("定时任务启动失败，今日任务将保持为空")
    yield
    scheduler = getattr(app.state, "study_scheduler", None)
    if scheduler is not None:
        scheduler.shutdown(wait=False)


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(RequestValidationError, validation_error_handler)

app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(resumes_router, prefix=settings.api_prefix)
app.include_router(jobs_router, prefix=settings.api_prefix)
app.include_router(sessions_router, prefix=settings.api_prefix)
app.include_router(settings_router, prefix=settings.api_prefix)
app.include_router(practice_router, prefix=settings.api_prefix)


@app.get(f"{settings.api_prefix}/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, "version": app.version}


# 生产形态：FastAPI 直接托管前端构建产物，省掉一个 Nginx。
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.is_dir():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")
    _dist_root = _dist.resolve()
    _api_prefix = settings.api_prefix.strip("/")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        """history 路由刷新（/login、/）都要回 index.html；API 与静态文件除外。"""
        if full_path.startswith(f"{_api_prefix}/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (_dist_root / full_path).resolve()
        if candidate.is_file() and _dist_root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_dist_root / "index.html")
