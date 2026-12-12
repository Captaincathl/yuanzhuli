"""学习计划与每日三题。

四条产品规则落在这一层：

1. **一个人同时只有一份 active 计划。** 窗口过了就收成 `done`，下一次从头排 7 天；
   「今天该练什么」永远只有一个答案。
2. **题从题库来，先避开「已标记会」的题。** 会的不再占今天的三个名额；会的不够用时
   才拿会的题补位——「尽量避开」不是「绝不使用」，空着一天比重复更糟。
3. **今天的任务是计划里的一行，不是现算的。** 8:00 的定时任务把它写进
   `study_plan_days`，写不进去（任务没跑成、题库空）时页面显示「今日暂无任务」，
   而不是每次请求都临时出题——那样「每日三题」就成了每次刷新三题。
4. **一份复盘只加一次。** 「加入 7 天计划」把这场最弱的两个维度对应的题追加到今天这一
   行：复盘刚结束，人就在当下，明天起的七天窗口不动。重复点击不再追加，凭据是
   `study_plan_additions` 的唯一约束，不是比对题号。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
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
    StudyPlanAddition,
    StudyPlanDay,
    User,
    new_id,
)
from . import practice
from . import sessions as session_service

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


class PlanAdditionError(AppError):
    """加入计划没做成，但页面该继续读的地方都还在：409 + 一句人话。"""

    status_code = 409
    code = "plan_addition_error"


class ReportNotGenerated(PlanAdditionError):
    code = "report_not_generated"

    def __init__(self) -> None:
        super().__init__("这场面试还没有复盘报告：先打开复盘页看完结论，再加入计划。")


class NoWeakDimension(PlanAdditionError):
    code = "no_weak_dimension"

    def __init__(self) -> None:
        super().__init__(
            f"这份复盘没有低于 {WEAK_SCORE:g} 分的维度：这一场没有需要补的薄弱题。"
        )


class NoQuestionsToAdd(PlanAdditionError):
    code = "no_questions_to_add"

    def __init__(
        self, message: str = "题库里没有可加的题：先把题库铺起来，再加入计划。"
    ) -> None:
        super().__init__(message)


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


@dataclass(frozen=True)
class Addition:
    """一次「加入计划」的结果。`already` 为真时 `added` 是 0，页面只需换一句话。"""

    day: Day | None
    added: int
    already: bool


# --- 读 -------------------------------------------------------------------


def plan_for(db: Session, user_id: str, *, now: datetime | None = None) -> Plan | None:
    """当前计划与它还没到的那几天（不含今天的任务）。没有就返回 None。"""
    plan = _current_active(db, user_id)
    if plan is None:
        return None
    view = _plan_view(db, user_id, plan, local_today(now or utcnow()))
    return view if view.days else None


def today_task(db: Session, user_id: str, *, now: datetime | None = None) -> Day | None:
    """今天的任务；没生成过就是 None（页面显示「今日暂无任务」）。

    按日期在**这个人所有计划**里找：计划到期轮换后，今天这一行还留在旧计划里，
    它仍然是今天的任务，不该跟着旧计划一起消失。
    """
    found = _find_day(db, user_id, local_today(now or utcnow()))
    if found is None:
        return None
    row, _plan = found
    return _day_views(db, user_id, [row])[0]


# --- 写 -------------------------------------------------------------------


def create_plan(db: Session, user_id: str, *, now: datetime | None = None) -> Plan:
    """生成（或复用）7 天计划：从明天起每天一单。"""
    moment = now or utcnow()
    today = local_today(moment)
    active = _active_plans(db, user_id)
    for plan in active:
        if not _expired(_day_rows(db, plan), today):
            return _plan_view(db, user_id, plan, today)

    for plan in active:
        plan.status = "done"
    db.flush()

    plan = StudyPlan(id=new_id(), user_id=user_id)
    db.add(plan)
    try:
        db.flush()
    except IntegrityError:
        # 另一个请求刚好建好了（双开工作台、8:00 的定时任务撞上手动生成）：
        # 用它的，别留下第二份 active。部分唯一索引在库里兜住了「只有一份」。
        db.rollback()
        existing = _current_active(db, user_id)
        if existing is None:
            raise
        return _plan_view(db, user_id, existing, today)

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
                day_date=_day_text(day),
                question_ids=[question.id for question in picked],
            )
        )
    db.commit()
    return _plan_view(db, user_id, plan, today)


def materialize_today(db: Session, user_id: str, *, now: datetime | None = None) -> Day | None:
    """把今天的三个题写进计划。已经有这一行就原样返回——重跑不会换题、不会多一行。"""
    moment = now or utcnow()
    today = local_today(moment)

    existing = _find_day(db, user_id, today)
    if existing is not None:
        return _day_views(db, user_id, [existing[0]])[0]

    plan = _current_active(db, user_id)
    if plan is None or _expired(_day_rows(db, plan), today):
        # 窗口过完了：旧计划收成 done，新计划从明天起重排（今天的任务还是要给）
        create_plan(db, user_id, now=moment)
        plan = _current_active(db, user_id)
        if plan is None or _expired(_day_rows(db, plan), today):
            return None

    # 今天这 3 道不跟计划里的 21 道撞车：计划负责这一周，今天负责“现在做点什么”
    used = {
        question_id
        for row in _day_rows(db, plan)
        for question_id in row.question_ids or ()
    }
    picked = _pick(db, user_id, DAILY_QUESTIONS, exclude=used, kinds=weak_kinds(db, user_id))
    if not picked:
        return None

    row = _write_day(db, plan.id, today, [question.id for question in picked])
    if row is None:
        return None
    return _day_views(db, user_id, [row])[0]


def _write_day(
    db: Session, plan_id: str, day: date, question_ids: Sequence[str]
) -> StudyPlanDay | None:
    """写一天的任务；同一天已经写过就保留原来那份。

    先写的赢，靠 `UNIQUE(plan_id, day_date)` 兜住并发：两个请求同时看到「今天还没有」时，
    第二个的插入会被忽略，读回来的仍是第一个写下的题。宁可少一件事，不要 500。
    """
    db.execute(
        sqlite_insert(StudyPlanDay)
        .values(
            id=new_id(),
            plan_id=plan_id,
            day_date=_day_text(day),
            question_ids=list(question_ids),
        )
        .on_conflict_do_nothing(index_elements=["plan_id", "day_date"])
    )
    db.commit()
    return db.scalar(
        select(StudyPlanDay).where(
            StudyPlanDay.plan_id == plan_id,
            StudyPlanDay.day_date == _day_text(day),
        )
    )


def add_from_report(
    db: Session, user_id: str, session_id: str, *, now: datetime | None = None
) -> Addition:
    """把一场复盘的薄弱题加进**今天**这一行，同一份复盘只加一次。

    写今天而不是明天：报告页的按钮点下去，人是要当场开练的；写进明天的话，工作台的
    「今日任务」当天看不到任何变化。明天起的七天窗口不动——今天这三道是这场复盘多给的，
    不影响每天三道的节奏。

    幂等靠 `UNIQUE(user_id, session_id)`：查到凭据就直接说「加过了」，插入时被唯一约束
    忽略（两个标签页同时点）也走同一条路。写接口不生成报告——生成报告要先花一次模型
    调用，那是复盘页的事。
    """
    moment = now or utcnow()
    today = local_today(moment)
    session = session_service.session_for(db, user_id, session_id)

    added_before = _addition_of(db, user_id, session.id)
    if added_before is not None:
        return _already(added_before, db, user_id)

    payload = _report_payload(db, user_id, session_id=session.id)
    if not payload:
        raise ReportNotGenerated()
    kinds = weak_kinds_of(payload)
    if not kinds:
        raise NoWeakDimension()
    # 先看题库再看计划：题库空的时候 materialize_today 会顺手建出一份空计划，
    # 「加不成」不该在库里留下东西
    if practice.count_questions(db) == 0:
        raise NoQuestionsToAdd()

    task = materialize_today(db, user_id, now=moment)
    # materialize_today 给的是视图，追加要按行改，所以再取一次行
    found = _find_day(db, user_id, today)
    if task is None or found is None:
        raise NoQuestionsToAdd("今天的任务还没写出来：刷新页面再试一次。")
    row, _plan = found
    existing = [str(question_id) for question_id in row.question_ids or ()]
    # 这个人计划里出现过的题都不再重复。轮换当天今天这一行还留在旧计划里，而明天起的
    # 新一期已经排好——只排除「这一份计划」会漏掉新一期那一批。
    used = _planned_question_ids(db, user_id)
    # 一次也是三道：和「每日三题」同一个名额，不因为一次复盘把今天堆成十道
    picked = _pick(db, user_id, DAILY_QUESTIONS, exclude=used, kinds=kinds)
    fresh = [question.id for question in picked if question.id not in used]
    if not fresh:
        raise NoQuestionsToAdd("题库里没有还没排进计划的题了：这一行已经就是这几道。")

    inserted = db.execute(
        sqlite_insert(StudyPlanAddition)
        .values(
            id=new_id(),
            user_id=user_id,
            session_id=session.id,
            plan_day_id=row.id,
            question_ids=fresh,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "session_id"])
    )
    if inserted.rowcount == 0:
        # 另一个请求刚好先加上了：它的题已经在库里，按「加过了」答复
        db.rollback()
        return _already(_addition_of(db, user_id, session.id), db, user_id)

    row.question_ids = [*existing, *fresh]
    db.commit()
    return Addition(day=_day_views(db, user_id, [row])[0], added=len(fresh), already=False)


def _already(marker: StudyPlanAddition | None, db: Session, user_id: str) -> Addition:
    """「这份复盘加过了」的统一答复：两条路径（先查到 / 并发撞上）说的是同一句话。"""
    return Addition(
        day=_day_of_addition(db, user_id, marker) if marker is not None else None,
        added=0,
        already=True,
    )


def set_day_done(
    db: Session, user_id: str, day: date, done: bool, *, now: datetime | None = None
) -> Day:
    """勾掉 / 取消勾掉计划里的一天。只能动自己的计划。"""
    found = _find_day(db, user_id, day)
    if found is None:
        raise DayNotFound()
    row, _plan = found
    row.done = int(bool(done))
    db.commit()
    return _day_views(db, user_id, [row])[0]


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
    return weak_kinds_of(_report_payload(db, user_id))


def weak_kinds_of(payload: Mapping[str, object]) -> tuple[str, ...]:
    """一份复盘里最弱的两个维度 → 题型：技术弱补八股，项目与表达弱补场景。"""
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


def _plans(db: Session, user_id: str) -> list[StudyPlan]:
    """这个人的全部计划，最近的在前：到期轮换后，旧计划的今天那一行还要能找到。"""
    return list(
        db.execute(
            select(StudyPlan)
            .where(StudyPlan.user_id == user_id)
            .order_by(StudyPlan.created_at.desc(), StudyPlan.id.desc())
        ).scalars()
    )


def _current_active(db: Session, user_id: str) -> StudyPlan | None:
    return next((plan for plan in _plans(db, user_id) if plan.status == "active"), None)


def _active_plans(db: Session, user_id: str) -> list[StudyPlan]:
    return [plan for plan in _plans(db, user_id) if plan.status == "active"]


def _day_rows(db: Session, plan: StudyPlan) -> list[StudyPlanDay]:
    return list(
        db.execute(
            select(StudyPlanDay)
            .where(StudyPlanDay.plan_id == plan.id)
            .order_by(StudyPlanDay.day_date)
        ).scalars()
    )


def _planned_question_ids(db: Session, user_id: str) -> set[str]:
    """这个人所有计划里排过的题号，一次查完。

    含轮换后留在旧计划里的今天这一行：只看当前那份计划会漏掉「明天起的新一期」。
    """
    rows = db.execute(
        select(StudyPlanDay.question_ids)
        .join(StudyPlan, StudyPlan.id == StudyPlanDay.plan_id)
        .where(StudyPlan.user_id == user_id)
    ).scalars()
    return {str(question_id) for ids in rows for question_id in ids or ()}


def _find_day(
    db: Session, user_id: str, day: date
) -> tuple[StudyPlanDay, StudyPlan] | None:
    """按日期找到这一天，连同它所属的计划。计划换了，今天这一行仍能找到。"""
    for plan in _plans(db, user_id):
        row = db.scalar(
            select(StudyPlanDay).where(
                StudyPlanDay.plan_id == plan.id,
                StudyPlanDay.day_date == _day_text(day),
            )
        )
        if row is not None:
            return row, plan
    return None


def _addition_of(db: Session, user_id: str, session_id: str) -> StudyPlanAddition | None:
    """这份复盘的加入凭据；没有就是没加过。"""
    return db.scalar(
        select(StudyPlanAddition).where(
            StudyPlanAddition.user_id == user_id,
            StudyPlanAddition.session_id == session_id,
        )
    )


def _report_payload(
    db: Session, user_id: str, *, session_id: str | None = None
) -> dict[str, object]:
    """这个人某一场复盘（不给 session_id 就是最近一场）的载荷；没有就是空。"""
    statement = (
        select(DebriefReport.payload)
        .join(InterviewSession, InterviewSession.id == DebriefReport.session_id)
        .where(InterviewSession.user_id == user_id)
        .order_by(DebriefReport.generated_at.desc(), DebriefReport.id.desc())
        .limit(1)
    )
    if session_id is not None:
        statement = statement.where(InterviewSession.id == session_id)
    payload = db.scalar(statement)
    return payload if isinstance(payload, dict) else {}


def _day_of_addition(db: Session, user_id: str, marker: StudyPlanAddition) -> Day | None:
    row = db.get(StudyPlanDay, marker.plan_day_id)
    if row is None:
        return None
    return _day_views(db, user_id, [row])[0]


def _expired(rows: Sequence[StudyPlanDay], today: date) -> bool:
    """窗口里已经没有「明天以后」的日子了：这一期排完了，该重排。"""
    return not any(_day_of(row.day_date) > today for row in rows)


def _plan_view(db: Session, user_id: str, plan: StudyPlan, today: date) -> Plan:
    rows = [row for row in _day_rows(db, plan) if _day_of(row.day_date) > today]
    return Plan(id=plan.id, status=plan.status, days=_day_views(db, user_id, rows))


def _day_views(db: Session, user_id: str, rows: Sequence[StudyPlanDay]) -> tuple[Day, ...]:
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
    answered = _answered_by_day(db, user_id, [_day_of(row.day_date) for row in rows])
    days: list[Day] = []
    for row in rows:
        day = _day_of(row.day_date)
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


def _day_text(day: date) -> str:
    return day.isoformat()


def _day_of(text_value: str) -> date:
    return date.fromisoformat(text_value)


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
