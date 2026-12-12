"""进程内的定时任务：每天 8:00 给每个人出三题。

只有一个任务，也只该有一个进程跑它：`uvicorn --workers 1` 是前提（AGENTS 铁律 1）。
多进程部署时每个进程都会排一次，靠 `study_plan_days` 的 `UNIQUE(plan_id, day_date)`
兜底——同一天不会多出一行，但「到底谁跑」这件事应该由部署解决，不是靠撞约束解决。

写法上有意让任务本身不抛异常：定时任务挂掉不该让整个服务跟着挂，页面上「今日暂无
任务」比 500 更接近事实。
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .clock import zone
from .config import settings
from .db import SessionLocal
from .services import study_plan

logger = logging.getLogger("app.scheduler")

DAILY_JOB_ID = "daily-study-plan"
MISFIRE_GRACE_SECONDS = 3600


def run_daily_tasks(*, now: datetime | None = None) -> int:
    """任务主体：自己开一个 Session，跑完就关。失败只记日志，返回 0。"""
    try:
        with SessionLocal() as db:
            return study_plan.run_daily(db, now=now)
    except Exception:
        logger.exception("每日任务失败")
        return 0


async def _daily_job() -> None:
    # 同步 SQLAlchemy 会阻塞事件循环：丢到线程里跑，别让 8:00 那几秒卡住整个服务
    touched = await asyncio.to_thread(run_daily_tasks)
    logger.info("每日任务完成：%s 人有今日任务", touched)


def build_scheduler() -> AsyncIOScheduler:
    """装配调度器，但不启动。启动/关闭交给 lifespan，测试只验装配。"""
    scheduler = AsyncIOScheduler(timezone=zone())
    scheduler.add_job(
        _daily_job,
        CronTrigger(hour=settings.daily_task_hour, minute=0, timezone=zone()),
        id=DAILY_JOB_ID,
        replace_existing=True,  # 重复注册只换实现，不会排出第二个 8:00
        coalesce=True,  # 睡眠或重启错过多次，只补一次
        max_instances=1,  # 上一轮没跑完，不叠第二轮
        misfire_grace_time=MISFIRE_GRACE_SECONDS,
    )
    return scheduler
