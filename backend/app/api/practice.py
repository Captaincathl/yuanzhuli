"""刷题的路由：题目列表、要点单独取、记会/不会、回看、今日进度、学习计划。

列表与要点分开是有意的：`GET /practice/questions` 的响应里没有 `reference_points`，
要点只能从 `/{id}/points` 拿。这样「先答后看」不依赖前端是否老实。计划里的题单同样
不带要点——它只是一份「今天做哪几道」的清单。

`GET /practice/plan` 永远返回 200：没有计划、定时任务没跑成、题库空，都是「今日暂无
任务」这个空状态，而不是把工作台变成错误页。
"""

from datetime import UTC, date, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_serializer

from ..config import settings
from ..services import practice, study_plan
from ..services.practice import Progress, Question, RecordedAnswer
from ..services.study_plan import Day, Plan
from .deps import CurrentUser, DbSession

router = APIRouter(prefix="/practice", tags=["刷题"])


class QuestionOut(BaseModel):
    """题目本身。刻意不含 reference_points——要点是另一次请求。"""

    id: str
    direction: str
    kind: str
    difficulty: int
    stem: str


class QuestionListOut(BaseModel):
    items: list[QuestionOut]
    count: int
    total: int  # 上架题目总数：为 0 说明题库没铺满，不是筛不到


class PointsOut(BaseModel):
    id: str
    points: list[str]


class RecordIn(BaseModel):
    question_id: str = Field(min_length=1, max_length=36)
    result: str = Field(pattern="^(known|unknown)$")


class RecordOut(BaseModel):
    id: str
    question_id: str
    result: str
    created_at: datetime

    @field_serializer("created_at")
    def _serialize_moment(self, value: datetime) -> str:
        return value.replace(tzinfo=UTC).isoformat()


class RecordedItemOut(RecordOut):
    stem: str
    direction: str
    kind: str


class RecordListOut(BaseModel):
    items: list[RecordedItemOut]


class ProgressOut(BaseModel):
    date: str
    done: int
    target: int
    remaining: int
    reached: bool


class PlanQuestionOut(BaseModel):
    """计划里的题：只有题面，没有要点。想做的话去刷题页。"""

    id: str
    direction: str
    kind: str
    difficulty: int
    stem: str


class PlanDayOut(BaseModel):
    date: str
    done: bool
    answered: int
    questions: list[PlanQuestionOut]


class PlanOut(BaseModel):
    id: str
    status: str
    days: list[PlanDayOut]


class PlanSnapshotOut(BaseModel):
    plan: PlanOut | None
    today: PlanDayOut | None
    progress: ProgressOut


class DayDoneIn(BaseModel):
    done: bool


def _question_out(row: Question) -> QuestionOut:
    return QuestionOut(
        id=row.id,
        direction=row.direction,
        kind=row.kind,
        difficulty=row.difficulty,
        stem=row.stem,
    )


def _progress_out(progress: Progress) -> ProgressOut:
    return ProgressOut(
        date=progress.date.isoformat(),
        done=progress.done,
        target=progress.target,
        remaining=progress.remaining,
        reached=progress.reached,
    )


@router.get("/questions", response_model=QuestionListOut)
def list_questions(
    user: CurrentUser,
    db: DbSession,
    direction: str | None = None,
    kind: str | None = None,
    difficulty: int | None = None,
) -> QuestionListOut:
    rows = practice.list_questions(db, direction=direction, kind=kind, difficulty=difficulty)
    return QuestionListOut(
        items=[_question_out(row) for row in rows],
        count=len(rows),
        total=practice.count_questions(db),
    )


@router.get("/questions/{question_id}/points", response_model=PointsOut)
def question_points(question_id: str, user: CurrentUser, db: DbSession) -> PointsOut:
    row = practice.get_question(db, question_id)
    return PointsOut(id=row.id, points=practice.reference_points_of(row))


@router.post("/records", response_model=RecordOut, status_code=201)
def create_record(payload: RecordIn, user: CurrentUser, db: DbSession) -> RecordOut:
    record = practice.record_result(db, user.id, payload.question_id, payload.result)
    return RecordOut(
        id=record.id,
        question_id=record.question_id,
        result=record.result,
        created_at=record.created_at,
    )


@router.get("/records", response_model=RecordListOut)
def list_records(user: CurrentUser, db: DbSession, limit: int = 20) -> RecordListOut:
    capped = max(1, min(limit, settings.practice_history_limit))
    return RecordListOut(
        items=[_recorded_out(item) for item in practice.recent_records(db, user.id, limit=capped)]
    )


@router.get("/progress", response_model=ProgressOut)
def today_progress(user: CurrentUser, db: DbSession) -> ProgressOut:
    return _progress_out(practice.progress_today(db, user.id))


def _recorded_out(item: RecordedAnswer) -> RecordedItemOut:
    return RecordedItemOut(
        id=item.record.id,
        question_id=item.record.question_id,
        result=item.record.result,
        created_at=item.record.created_at,
        stem=item.question.stem,
        direction=item.question.direction,
        kind=item.question.kind,
    )


def _plan_question_out(row: Question) -> PlanQuestionOut:
    return PlanQuestionOut(
        id=row.id,
        direction=row.direction,
        kind=row.kind,
        difficulty=row.difficulty,
        stem=row.stem,
    )


def _plan_day_out(day: Day) -> PlanDayOut:
    return PlanDayOut(
        date=day.date.isoformat(),
        done=day.done,
        answered=day.answered,
        questions=[_plan_question_out(question) for question in day.questions],
    )


def _plan_out(plan: Plan) -> PlanOut:
    return PlanOut(
        id=plan.id,
        status=plan.status,
        days=[_plan_day_out(day) for day in plan.days],
    )


def _snapshot_out(db, user_id: str) -> PlanSnapshotOut:
    plan = study_plan.plan_for(db, user_id)
    today = study_plan.today_task(db, user_id)
    return PlanSnapshotOut(
        plan=_plan_out(plan) if plan is not None else None,
        today=_plan_day_out(today) if today is not None else None,
        progress=_progress_out(practice.progress_today(db, user_id)),
    )


@router.get("/plan", response_model=PlanSnapshotOut)
def get_plan(user: CurrentUser, db: DbSession) -> PlanSnapshotOut:
    """计划与今天的任务。没有就返回空——读接口不替用户生成任何东西。"""
    return _snapshot_out(db, user.id)


@router.post("/plan", response_model=PlanSnapshotOut)
def make_plan(user: CurrentUser, db: DbSession) -> PlanSnapshotOut:
    """生成（或复用）7 天计划，并把今天的三个题一并写出来。

    幂等：重复点击不会重排题单，也不会换掉今天已经出的题。
    """
    study_plan.create_plan(db, user.id)
    study_plan.materialize_today(db, user.id)
    return _snapshot_out(db, user.id)


@router.patch("/plan/days/{day_date}", response_model=PlanDayOut)
def tick_day(day_date: date, payload: DayDoneIn, user: CurrentUser, db: DbSession) -> PlanDayOut:
    """勾掉 / 取消勾掉计划里的一天。"""
    return _plan_day_out(study_plan.set_day_done(db, user.id, day_date, payload.done))
