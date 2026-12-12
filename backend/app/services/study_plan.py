"""学习计划与每日三题。

三条产品规则落在这一层：

1. **一个人同时只有一份 active 计划。** 窗口过了就收成 `done`，下一次从头排 7 天；
   「今天该练什么」永远只有一个答案。
2. **题从题库来，先避开「已标记会」的题。** 会的不再占今天的三个名额；会的不够用时
   才拿会的题补位——「尽量避开」不是「绝不使用」，空着一天比重复更糟。
3. **今天的任务是计划里的一行，不是现算的。** 8:00 的定时任务把它写进
   `study_plan_days`，写不进去（任务没跑成、题库空）时页面显示「今日暂无任务」，
   而不是每次请求都临时出题——那样「每日三题」就成了每次刷新三题。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import local_day_bounds_of, local_today, utcnow, zone
from ..config import settings
from ..errors import AppError
from ..models import (
    DebriefReport,
    InterviewSession,
    PracticeRecord,
    Question,
    StudyPlan,
    StudyPlanDay,
    User,
    new_id,
)
from . import practice

logger = logging.getLogger("app.study_plan")

PLAN_DAYS = 7
DAILY_QUESTIONS = settings.practice_daily_target
WEAK_SCORE = 4.0
WEAK_DIMENSIONS = 2

# 薄弱维度在题库里落到哪种题：技术深度靠八股，项目与表达靠场景题
DIMENSION_KINDS: dict[str, str] = {
    "technical": "bagu",
    "project_depth": "scenario",
    "communication": "scenario",
}


class StudyPlanError(AppError):
    status_code = 400
    code = "study_plan_error"


class DayNotFound(StudyPlanError):
    status_code = 404
    code = "plan_day_not_found"

    def __init__(self) -> None:
        super().__init__("计划里没有这一天")


@dataclass(frozen=True)
class Day:
    date: date
    questions: tuple[Question, ...]
    done: bool
    answered: int


@dataclass(frozen=True)
class Plan:
    id: str
    status: str
    days: tuple[Day, ...]


# --- 读 -------------------------------------------------------------------


def plan_for(db: Session, user_id: str, *, now: datetime | None = None) -> Plan | None:
    """当前计划与它还没到的那几天（不含今天的任务）。没有就返回 None。"""
    plan = _current_active(db, user_id)
    if plan is None:
        return None
    today = local_today(now or utcnow())
    upcoming = [row for row in _rows(db, plan) if date.fromisoformat(row.day_date) > today]
    if not upcoming:
        return None
    return Plan(id=plan.id, status=plan.status, days=_days(db, user_id, upcoming))


def today_task(db: Session, user_id: str, *, now: datetime | None = None) -> Day | None:
    """今天的任务；没生成过就是 None（页面显示「今日暂无任务」）。"""
    plan = _current_active(db, user_id)
    if plan is None:
        return None
    day = local_today(now or utcnow())
    row = db.scalar(
        select(StudyPlanDay).where(
            StudyPlanDay.plan_id == plan.id,
            StudyPlanDay.day_date == day.isoformat(),
        )
    )
    if row is None:
        return None
    return _days(db, user_id, [row])[0]


# --- 写 -------------------------------------------------------------------


def create_plan(db: Session, user_id: str, *, now: datetime | None = None) -> Plan:
    """生成（或复用）7 天计划：从明天起每天一单。"""
    moment = now or utcnow()
    today = local_today(moment)
    active = _active_plans(db, user_id)
    for plan in active:
        if not _expired(_rows(db, plan), today):
            return _plan_of(db, user_id, plan, today)

    for plan in active:
        plan.status = "done"
    db.flush()

    plan = StudyPlan(id=new_id(), user_id=user_id)
    db.add(plan)
    db.flush()

    kinds = weak_kinds(db, user_id)
    used: set[str] = set()
    for offset in range(1, PLAN_DAYS + 1):
        day = today + timedelta(days=offset)
        picked = _pick(db, user_id, DAILY_QUESTIONS, exclude=used, kinds=kinds)
        used |= {question.id for question in picked}
        db.add(
            StudyPlanDay(
                id=new_id(),
                plan_id=plan.id,
                day_date=day.isoformat(),
                question_ids=[question.id for question in picked],
            )
        )
    db.commit()
    return _plan_of(db, user_id, plan, today)


def materialize_today(db: Session, user_id: str, *, now: datetime | None = None) -> Day | None:
    """把今天的三个题写进计划。已经有这一行就原样返回——重跑不会换题、不会多一行。"""
    moment = now or utcnow()
    today = local_today(moment)
    plan = _current_active(db, user_id)
    if plan is None:
        create_plan(db, user_id, now=moment)
        plan = _current_active(db, user_id)
        if plan is None:
            return None

    rows = _rows(db, plan)
    existing = next((row for row in rows if row.day_date == today.isoformat()), None)
    if existing is not None:
        return _days(db, user_id, [existing])[0]

    # 今天这 3 道不跟计划里的 21 道撞车：计划负责这一周，今天负责“现在做点什么”
    used = {question_id for row in rows for question_id in row.question_ids}
    picked = _pick(db, user_id, DAILY_QUESTIONS, exclude=used, kinds=weak_kinds(db, user_id))
    if not picked:
        return None

    row = StudyPlanDay(
        id=new_id(),
        plan_id=plan.id,
        day_date=today.isoformat(),
        question_ids=[question.id for question in picked],
    )
    db.add(row)
    db.commit()
    return _days(db, user_id, [row])[0]


def set_day_done(
    db: Session, user_id: str, day: date, done: bool, *, now: datetime | None = None
) -> Day:
    """勾掉 / 取消勾掉计划里的一天。只能动自己的计划。"""
    plan = _current_active(db, user_id)
    if plan is None:
        raise DayNotFound()
    row = db.scalar(
        select(StudyPlanDay).where(
            StudyPlanDay.plan_id == plan.id,
            StudyPlanDay.day_date == day.isoformat(),
        )
    )
    if row is None:
        raise DayNotFound()
    row.done = int(bool(done))
    db.commit()
    return _days(db, user_id, [row])[0]


def run_daily(db: Session, *, now: datetime | None = None) -> int:
    """定时任务的主体：给每个人补出今天的三个题。

    一个人失败不能连累其他人；失败的人今天就没有任务，页面显示「今日暂无任务」。
    返回真正拿到任务的人数，方便日志里对账。
    """
    moment = now or utcnow()
    touched = 0
    for user_id in db.execute(select(User.id).order_by(User.id)).scalars():
        try:
            if materialize_today(db, user_id, now=moment) is not None:
                touched += 1
        except Exception:  # 定时任务不抛：抛出去整个批就停了
            db.rollback()
            logger.exception("今日任务生成失败 user=%s", user_id)
    return touched


# --- 选题 -----------------------------------------------------------------


def known_question_ids(db: Session, user_id: str) -> set[str]:
    """「会」的题：按每题最近一条记录算，先标不会、后标会的才算会。"""
    rows = db.execute(
        select(PracticeRecord.question_id, PracticeRecord.result)
        .where(PracticeRecord.user_id == user_id)
        .order_by(PracticeRecord.created_at.desc(), PracticeRecord.id.desc())
    ).all()
    latest: dict[str, str] = {}
    for question_id, result in rows:
        latest.setdefault(question_id, result)
    return {question_id for question_id, result in latest.items() if result == "known"}


def weak_kinds(db: Session, user_id: str) -> tuple[str, ...]:
    """最近一份复盘报告里最弱的两个维度，翻译成题库里的题型。没有报告就是空。"""
    payload = _latest_report_payload(db, user_id)
    if not payload:
        return ()
    scored: list[tuple[str, float | None]] = []
    for item in payload.get("dimensions") or ():
        if not isinstance(item, dict):
            continue
        dimension = item.get("dimension")
        if dimension not in DIMENSION_KINDS:
            continue
        score = item.get("score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            scored.append((dimension, None))  # 信息不足也算弱项
        elif float(score) < WEAK_SCORE:
            scored.append((dimension, float(score)))

    # 信息不足排最前，其次分低的
    scored.sort(key=lambda pair: (pair[1] is not None, pair[1] or 0.0))
    kinds: list[str] = []
    for dimension, _ in scored[:WEAK_DIMENSIONS]:
        kind = DIMENSION_KINDS[dimension]
        if kind not in kinds:
            kinds.append(kind)
    return tuple(kinds)


def _pick(
    db: Session, user_id: str, count: int, *, exclude: set[str], kinds: Sequence[str] = ()
) -> list[Question]:
    if count <= 0:
        return []
    unknown, known = _split_pool(db, user_id, exclude)
    if not unknown and not known:
        # 全用完了就允许重复：宁可这周再练一遍，也不要空着一天
        unknown, known = _split_pool(db, user_id, set())
    ranked = _by_kind(unknown, kinds) + _by_kind(known, kinds)
    return ranked[:count]


def _split_pool(
    db: Session, user_id: str, exclude: set[str]
) -> tuple[list[Question], list[Question]]:
    known = known_question_ids(db, user_id)
    unknown: list[Question] = []
    known_rows: list[Question] = []
    for question in practice.list_questions(db):
        if question.id in exclude:
            continue
        (known_rows if question.id in known else unknown).append(question)
    return unknown, known_rows


def _by_kind(pool: Sequence[Question], kinds: Sequence[str]) -> list[Question]:
    weak = [question for question in pool if question.kind in kinds]
    rest = [question for question in pool if question.kind not in kinds]
    return weak + rest


# --- 组装 -----------------------------------------------------------------


def _current_active(db: Session, user_id: str) -> StudyPlan | None:
    statement = (
        select(StudyPlan)
        .where(StudyPlan.user_id == user_id, StudyPlan.status == "active")
        .order_by(StudyPlan.created_at.desc(), StudyPlan.id.desc())
        .limit(1)
    )
    return db.scalar(statement)


def _active_plans(db: Session, user_id: str) -> list[StudyPlan]:
    return list(
        db.execute(
            select(StudyPlan)
            .where(StudyPlan.user_id == user_id, StudyPlan.status == "active")
            .order_by(StudyPlan.created_at.desc(), StudyPlan.id.desc())
        ).scalars()
    )


def _rows(db: Session, plan: StudyPlan) -> list[StudyPlanDay]:
    return list(
        db.execute(
            select(StudyPlanDay)
            .where(StudyPlanDay.plan_id == plan.id)
            .order_by(StudyPlanDay.day_date)
        ).scalars()
    )


def _expired(rows: Sequence[StudyPlanDay], today: date) -> bool:
    if not rows:
        return True
    return date.fromisoformat(rows[-1].day_date) < today


def _plan_of(db: Session, user_id: str, plan: StudyPlan, today: date) -> Plan:
    rows = [row for row in _rows(db, plan) if date.fromisoformat(row.day_date) > today]
    return Plan(id=plan.id, status=plan.status, days=_days(db, user_id, rows))


def _days(db: Session, user_id: str, rows: Sequence[StudyPlanDay]) -> tuple[Day, ...]:
    if not rows:
        return ()
    wanted = {question_id for row in rows for question_id in row.question_ids or ()}
    questions = (
        {
            row.id: row
            for row in db.execute(select(Question).where(Question.id.in_(wanted))).scalars()
        }
        if wanted
        else {}
    )
    answered = _answered_by_day(db, user_id, [date.fromisoformat(row.day_date) for row in rows])
    days: list[Day] = []
    for row in rows:
        day = date.fromisoformat(row.day_date)
        ids = [str(question_id) for question_id in row.question_ids or ()]
        picked = tuple(questions[question_id] for question_id in ids if question_id in questions)
        days.append(
            Day(
                date=day,
                questions=picked,
                done=bool(row.done),
                answered=len(answered.get(day, set()) & set(ids)),
            )
        )
    return tuple(days)


def _answered_by_day(
    db: Session, user_id: str, days: Sequence[date]
) -> dict[date, set[str]]:
    """每天练过哪些题。一次查完窗口，切天仍用 `clock` 的时区。"""
    if not days:
        return {}
    ordered = sorted(set(days))
    start, _ = local_day_bounds_of(ordered[0])
    _, end = local_day_bounds_of(ordered[-1])
    rows = db.execute(
        select(PracticeRecord.question_id, PracticeRecord.created_at).where(
            PracticeRecord.user_id == user_id,
            PracticeRecord.created_at >= start,
            PracticeRecord.created_at < end,
        )
    ).all()
    buckets: dict[date, set[str]] = {}
    for question_id, created_at in rows:
        local = created_at.replace(tzinfo=UTC).astimezone(zone()).date()
        buckets.setdefault(local, set()).add(question_id)
    return buckets


def _latest_report_payload(db: Session, user_id: str) -> dict[str, object]:
    payload = db.execute(
        select(DebriefReport.payload)
        .join(InterviewSession, InterviewSession.id == DebriefReport.session_id)
        .where(InterviewSession.user_id == user_id)
        .order_by(DebriefReport.generated_at.desc(), DebriefReport.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return payload if isinstance(payload, dict) else {}
