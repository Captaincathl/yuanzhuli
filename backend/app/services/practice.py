"""题库与刷题的服务层。

三条产品规则落在这里，而不是留给前端：
1. 列表只返回题目本身，**不带要点**——「先答后看」是服务端保证。
2. 要点是清单，不是范文：校验每条都短，避免变成一段可背诵的标准答案。
3. 今日进度按应用时区切天，不按 UTC。
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from importlib import resources
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError
from ..models import PracticeRecord, Question

DIRECTIONS: tuple[str, ...] = ("backend", "frontend", "fullstack", "general")
DIRECTION_LABELS = {
    "backend": "后端",
    "frontend": "前端",
    "fullstack": "全栈",
    "general": "通用",
}
KINDS: tuple[str, ...] = ("bagu", "scenario")
KIND_LABELS = {"bagu": "八股", "scenario": "场景"}
RESULTS: tuple[str, ...] = ("known", "unknown")
RESULT_LABELS = {"known": "会", "unknown": "不会"}
DIFFICULTIES: tuple[int, ...] = (1, 2, 3)
DIFFICULTY_LABELS = {1: "基础", 2: "进阶", 3: "深入"}

POINT_MIN_CHARS = 4
POINT_MAX_CHARS = 60
POINTS_MIN = 3
CONTENT_PACKAGE = "app.content"
CONTENT_FILE = "questions-v1.json"


class PracticeError(AppError):
    status_code = 400
    code = "practice_error"


class QuestionNotFound(PracticeError):
    status_code = 404
    code = "question_not_found"

    def __init__(self) -> None:
        super().__init__("这道题不存在或已下架")


class InvalidQuestionContent(PracticeError):
    """内置题库内容不合规：方向/题型越界、要点太少或太长。"""


@dataclass(frozen=True)
class Progress:
    date: date
    done: int
    target: int

    @property
    def remaining(self) -> int:
        return max(self.target - self.done, 0)

    @property
    def reached(self) -> bool:
        return self.done >= self.target


@dataclass(frozen=True)
class RecordedAnswer:
    """一条练习记录连同它对应的题目，供「回看」直接渲染。"""

    record: PracticeRecord
    question: Question


def ensure_bundled(db: Session) -> list[Question]:
    """把内置题库写进库。幂等：按 id 比对，缺的插入、有的更新内容。

    `active` 不跟着覆盖——那是运行期的下架开关，重启不该把下架的题重新上架。
    """
    payload = _load_content()
    existing = {row.id: row for row in db.execute(select(Question)).scalars()}

    for item in payload:
        row = existing.get(item["id"])
        if row is None:
            db.add(
                Question(
                    id=item["id"],
                    direction=item["direction"],
                    kind=item["kind"],
                    difficulty=item["difficulty"],
                    stem=item["stem"],
                    reference_points=item["reference_points"],
                )
            )
            continue
        row.direction = item["direction"]
        row.kind = item["kind"]
        row.difficulty = item["difficulty"]
        row.stem = item["stem"]
        row.reference_points = item["reference_points"]

    db.commit()
    return list_questions(db)


def list_questions(
    db: Session,
    *,
    direction: str | None = None,
    kind: str | None = None,
    difficulty: int | None = None,
) -> list[Question]:
    """上架题目，可按方向 / 题型 / 难度筛。筛不到就是空列表，不回退成全量。"""
    statement = select(Question).where(Question.active == 1)
    if direction is not None:
        statement = statement.where(Question.direction == direction)
    if kind is not None:
        statement = statement.where(Question.kind == kind)
    if difficulty is not None:
        statement = statement.where(Question.difficulty == difficulty)
    return list(db.execute(statement.order_by(Question.id)).scalars())


def count_questions(db: Session) -> int:
    """上架题目总数，用来区分「题库还没铺满」与「筛选没结果」。"""
    return db.execute(
        select(func.count()).select_from(Question).where(Question.active == 1)
    ).scalar_one()


def get_question(db: Session, question_id: str) -> Question:
    row = db.get(Question, question_id)
    if row is None or row.active != 1:
        raise QuestionNotFound()
    return row


def reference_points_of(question: Question) -> list[str]:
    """要点清单的只读视图。列表接口不调它，所以要点不会被顺手带出去。"""
    raw = question.reference_points or []
    return [str(point) for point in raw]


def record_result(
    db: Session,
    user_id: str,
    question_id: str,
    result: str,
    *,
    now: datetime | None = None,
) -> PracticeRecord:
    """记一条「会 / 不会」。同一道题可以反复记——它是练习流水，不是状态。"""
    if result not in RESULTS:
        raise PracticeError(f"结果只能是 {', '.join(RESULTS)}")
    get_question(db, question_id)  # 不存在或已下架都不许记

    record = PracticeRecord(
        user_id=user_id,
        question_id=question_id,
        result=result,
        created_at=now or _utcnow(),
    )
    db.add(record)
    db.commit()
    return record


def recent_records(db: Session, user_id: str, *, limit: int = 20) -> list[RecordedAnswer]:
    rows = db.execute(
        select(PracticeRecord, Question)
        .join(Question, Question.id == PracticeRecord.question_id)
        .where(PracticeRecord.user_id == user_id)
        .order_by(PracticeRecord.created_at.desc(), PracticeRecord.id.desc())
        .limit(limit)
    ).all()
    return [RecordedAnswer(record=record, question=question) for record, question in rows]


def progress_today(db: Session, user_id: str, *, now: datetime | None = None) -> Progress:
    """今天做了几题。跨天自然归零，因为只数落在这个本地日区间里的记录。"""
    moment = now or _utcnow()
    start, end = local_day_bounds(moment)
    done = db.execute(
        select(func.count())
        .select_from(PracticeRecord)
        .where(
            PracticeRecord.user_id == user_id,
            PracticeRecord.created_at >= start,
            PracticeRecord.created_at < end,
        )
    ).scalar_one()
    return Progress(
        date=local_today(moment),
        done=done,
        target=settings.practice_daily_target,
    )


def local_today(now: datetime | None = None) -> date:
    """应用时区下的今天。库里的时间是朴素 UTC，这里换算成用户看到的日期。"""
    moment = (now or _utcnow()).replace(tzinfo=UTC)
    return moment.astimezone(_zone()).date()


def local_day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """某个朴素 UTC 时刻所属本地日的 [起, 止)，仍以朴素 UTC 返回，便于直接比库。"""
    zone = _zone()
    local = now.replace(tzinfo=UTC).astimezone(zone)
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)
    return (
        start_local.astimezone(UTC).replace(tzinfo=None),
        end_local.astimezone(UTC).replace(tzinfo=None),
    )


def _zone() -> ZoneInfo:
    return ZoneInfo(settings.app_timezone)


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _load_content() -> list[dict]:
    raw = resources.files(CONTENT_PACKAGE).joinpath(CONTENT_FILE).read_text(encoding="utf-8")
    payload = json.loads(raw)
    questions: Sequence[dict] = payload["questions"]
    for item in questions:
        _validate_item(item)
    return list(questions)


def _validate_item(item: dict) -> None:
    question_id = item.get("id", "<无 id>")
    if item.get("direction") not in DIRECTIONS:
        raise InvalidQuestionContent(f"{question_id} 的方向 {item.get('direction')} 不认识")
    if item.get("kind") not in KINDS:
        raise InvalidQuestionContent(f"{question_id} 的题型 {item.get('kind')} 不认识")
    difficulty = item.get("difficulty")
    if difficulty not in DIFFICULTIES:
        raise InvalidQuestionContent(f"{question_id} 的难度 {difficulty} 越界")
    if not str(item.get("stem", "")).strip():
        raise InvalidQuestionContent(f"{question_id} 没有题面")

    points = item.get("reference_points") or []
    if len(points) < POINTS_MIN:
        raise InvalidQuestionContent(f"{question_id} 只有 {len(points)} 条要点，至少要 3 条")
    for point in points:
        if not POINT_MIN_CHARS <= len(str(point)) <= POINT_MAX_CHARS:
            raise InvalidQuestionContent(
                f"{question_id} 的要点长度 {len(str(point))} 越界：{point}"
            )
