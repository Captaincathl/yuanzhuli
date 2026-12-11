from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import models  # noqa: F401  建表前先把所有模型注册进 metadata
from .config import settings
from .db import Base, SessionLocal, engine
from .services import rubric


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # 开发期直接建表；进入 Phase 1 后改用 alembic upgrade head。
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        rubric.ensure_bundled(db)  # 内置口径就位；幂等，已有的版本不重写
    yield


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


@app.get(f"{settings.api_prefix}/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, "version": app.version}


# 生产形态：FastAPI 直接托管前端构建产物，省掉一个 Nginx。
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.is_dir():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="web")
