"""面试会话的路由：开场、流式续答、提示、跳过、续答入口与收尾。"""

import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_serializer

from ..db import SessionLocal
from ..errors import AppError
from ..models import InterviewSession, Turn
from ..services import interview_engine, quota, study_plan
from ..services import sessions as session_service
from .deps import CurrentUser, DbSession

router = APIRouter(prefix="/sessions", tags=["面试会话"])
logger = logging.getLogger("app.sessions.api")

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


class StartIn(BaseModel):
    job_id: str = Field(min_length=1, max_length=36)
    resume_id: str | None = Field(default=None, max_length=36)
    mode: str = "resume_job"
    strength: str = "standard"


class AnswerIn(BaseModel):
    answer: str = Field(default="", max_length=5000)


class PointOut(BaseModel):
    idx: int
    label: str
    dimension: str
    target_layers: int
    layers_used: int
    evidence_state: str


class TurnOut(BaseModel):
    idx: int
    question: str
    answer: str | None
    quality: str | None
    dimension: str | None
    score: int | None
    structure_score: int | None
    evidence: list[str]
    insufficient: bool
    hint_used: bool
    created_at: datetime

    @field_serializer("created_at")
    def _serialize_created(self, value: datetime) -> str:
        return value.replace(tzinfo=UTC).isoformat()


class SessionOut(BaseModel):
    id: str
    mode: str
    strength: str
    status: str
    rounds_used: int
    round_budget: int
    min_rounds: int
    scoring_version: str
    incomplete: bool
    current_question: str | None
    current_point_idx: int | None
    current_hint: str | None
    hint_used: bool
    started_at: datetime
    last_activity_at: datetime
    ended_at: datetime | None
    expires_at: datetime
    points: list[PointOut]
    turns: list[TurnOut]
    resume: dict[str, object] | None
    job: dict[str, object]
    quota: dict[str, object]

    @field_serializer("started_at", "last_activity_at", "ended_at", "expires_at")
    def _serialize_moment(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC).isoformat()


class AnswerOut(BaseModel):
    session: SessionOut
    turn: TurnOut
    next_question: str | None


class HintOut(BaseModel):
    session: SessionOut
    hint: str


class OverviewOut(BaseModel):
    ongoing: list[SessionOut]
    recent: list[SessionOut]
    quota: dict[str, object]


class ReportEvidenceOut(BaseModel):
    round: int
    quote: str
    question: str


class ReportDimensionOut(BaseModel):
    dimension: str
    label: str
    score: float | None
    turn_count: int
    insufficient: bool
    conclusion: str
    evidence: list[ReportEvidenceOut]


class ReportTotalOut(BaseModel):
    score: float | None
    dimension_count: int
    note: str


class ReportCoverageOut(BaseModel):
    idx: int
    label: str
    dimension: str
    dimension_label: str
    rounds: int
    layers_used: int
    target_layers: int
    resolved: bool


class ReportInsufficientTurnOut(BaseModel):
    round: int
    question: str
    reason: str
    note: str


class ReportTurnOut(BaseModel):
    round: int
    counted: bool
    question: str
    answer: str
    quality: str
    dimension: str | None
    score: int | None
    structure_score: int | None
    evidence: list[str]
    insufficient: bool
    comment: str


class ReportSessionOut(BaseModel):
    id: str
    mode: str
    strength: str
    status: str
    rounds_used: int
    round_budget: int
    min_rounds: int
    scoring_version: str
    incomplete: bool
    started_at: datetime
    ended_at: datetime | None
    resume: dict[str, object] | None
    job: dict[str, object]

    @field_serializer("started_at", "ended_at")
    def _serialize_moment(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC).isoformat()


class ReportOut(BaseModel):
    session: ReportSessionOut
    scoring_version: str
    session_status: str
    incomplete: bool
    narrative_source: str
    generated_at: str
    total: ReportTotalOut
    dimensions: list[ReportDimensionOut]
    coverage: list[ReportCoverageOut]
    insufficient_turns: list[ReportInsufficientTurnOut]
    turns: list[ReportTurnOut]
    actions: list[str]


class PlanAdditionOut(BaseModel):
    """一次「加入 7 天计划」：加了几道、落在哪天，以及是不是本来就加过了。"""

    added: int
    already: bool
    date: str | None = None  # 这批题落在哪一天；「加过了」时是当初那一天


def _turn_out(turn: Turn) -> TurnOut:
    return TurnOut(
        idx=turn.idx,
        question=turn.question,
        answer=turn.answer,
        quality=turn.quality,
        dimension=turn.dimension,
        score=turn.score,
        structure_score=turn.structure_score,
        evidence=list(turn.evidence or []),
        insufficient=bool(turn.insufficient),
        hint_used=bool(turn.hint_used),
        created_at=turn.created_at,
    )


def _session_out(db: DbSession, user_id: str, view: session_service.SessionView) -> SessionOut:
    session = view.session
    return SessionOut(
        id=session.id,
        mode=session.mode,
        strength=interview_engine.strength_for_budget(session.round_budget),
        status=session.status,
        rounds_used=session.rounds_used,
        round_budget=session.round_budget,
        min_rounds=session.min_rounds,
        scoring_version=session.scoring_version,
        incomplete=bool(session.incomplete),
        current_question=session.current_question,
        current_point_idx=session.current_point_idx,
        current_hint=session.current_hint,
        hint_used=bool(session.hint_used),
        started_at=session.started_at,
        last_activity_at=session.last_activity_at,
        ended_at=session.ended_at,
        expires_at=session.expires_at,
        points=[
            PointOut(
                idx=point.idx,
                label=point.label,
                dimension=point.dimension,
                target_layers=point.target_layers,
                layers_used=point.layers_used,
                evidence_state=point.evidence_state,
            )
            for point in view.points
        ],
        turns=[_turn_out(turn) for turn in view.turns],
        resume=session_service.resume_snapshot_view(session.resume_snapshot),
        job=session_service.job_snapshot_view(session.job_snapshot),
        quota=quota.quota_snapshot(db, user_id),
    )


def _report_session_out(session: InterviewSession) -> ReportSessionOut:
    return ReportSessionOut(
        id=session.id,
        mode=session.mode,
        strength=interview_engine.strength_for_budget(session.round_budget),
        status=session.status,
        rounds_used=session.rounds_used,
        round_budget=session.round_budget,
        min_rounds=session.min_rounds,
        scoring_version=session.scoring_version,
        incomplete=bool(session.incomplete),
        started_at=session.started_at,
        ended_at=session.ended_at,
        resume=session_service.resume_snapshot_view(session.resume_snapshot),
        job=session_service.job_snapshot_view(session.job_snapshot),
    )


def _report_out(view: session_service.ReportView) -> ReportOut:
    return ReportOut(session=_report_session_out(view.session), **view.payload)


def _event(name: str, payload: dict[str, object]) -> str:
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _error_event(exc: AppError) -> str:
    payload: dict[str, object] = {
        "code": exc.code,
        "message": exc.message,
        "retryable": True,
    }
    payload.update(exc.extra)
    return _event("error", payload)


def _question_events(user_id: str, session_id: str) -> Iterator[str]:
    # 流可能比请求依赖活得更久：这里自己开一个 Session，不依赖 yield 依赖的生命周期。
    try:
        with SessionLocal() as stream_db:
            for kind, payload in session_service.stream_next_question(
                stream_db, user_id, session_id
            ):
                if kind == "delta":
                    yield _event("question.delta", {"text": str(payload)})
                    continue
                if not isinstance(payload, session_service.SessionView):
                    raise RuntimeError("出题流出去了未预期的载荷")
                session = _session_out(stream_db, user_id, payload)
                yield _event(
                    "question.done",
                    {
                        "question": session.current_question,
                        "session": session.model_dump(mode="json"),
                    },
                )
    except AppError as exc:
        yield _error_event(exc)
    except Exception:
        logger.exception("面试出题流中断 session=%s", session_id)
        yield _event(
            "error",
            {
                "code": "llm_unavailable",
                "message": "模型服务暂时不可用，请稍后重试",
                "retryable": True,
            },
        )


def _answer_events(
    user_id: str,
    session_id: str,
    session: SessionOut,
    turn: TurnOut,
    *,
    skip: bool,
) -> Iterator[str]:
    # 这一轮与状态已经在返回响应前落库并序列化；流只负责「下一题」，断线不丢已答内容。
    yield _event(
        "turn.accepted",
        {
            "turn": turn.model_dump(mode="json"),
            "session": session.model_dump(mode="json"),
        },
    )
    # 过短回答没有评分环节，不该发一个永远不会兑现的 score.pending。
    if not skip and turn.quality != "too_short":
        yield _event("score.pending", {"turn_idx": turn.idx})
    if session.status != "ongoing":
        yield _event("session.finished", {"session": session.model_dump(mode="json")})
        return
    yield from _question_events(user_id, session_id)


@router.get("/overview", response_model=OverviewOut)
def overview(user: CurrentUser, db: DbSession) -> OverviewOut:
    return OverviewOut(
        ongoing=[
            _session_out(db, user.id, view)
            for view in session_service.ongoing_sessions(db, user.id)
        ],
        recent=[
            _session_out(db, user.id, view)
            for view in session_service.recent_sessions(db, user.id)
        ],
        quota=quota.quota_snapshot(db, user.id),
    )


@router.post("", response_model=SessionOut, status_code=201)
def start_session(payload: StartIn, user: CurrentUser, db: DbSession) -> SessionOut:
    view = session_service.create_session(
        db,
        user.id,
        job_id=payload.job_id,
        resume_id=payload.resume_id,
        mode=payload.mode,
        strength=payload.strength,
        # 第一题留给面试间的 SSE：开场响应只带考核点，首字更快。
        defer_question=True,
    )
    return _session_out(db, user.id, view)


@router.get("/{session_id}", response_model=SessionOut)
def get_session(session_id: str, user: CurrentUser, db: DbSession) -> SessionOut:
    return _session_out(db, user.id, session_service.get_session(db, user.id, session_id))


@router.get("/{session_id}/report", response_model=ReportOut)
def get_report(session_id: str, user: CurrentUser, db: DbSession) -> ReportOut:
    """复盘报告：第一次请求生成并落库，之后回看直接读缓存。"""
    return _report_out(session_service.report_session(db, user.id, session_id))


@router.post("/{session_id}/report/plan", response_model=PlanAdditionOut)
def add_report_to_plan(session_id: str, user: CurrentUser, db: DbSession) -> PlanAdditionOut:
    """把这场复盘的薄弱题加进今天的任务：一份复盘只加一次，重复点击不会加第二批。"""
    addition = study_plan.add_from_report(db, user.id, session_id)
    return PlanAdditionOut(
        added=addition.added,
        already=addition.already,
        date=addition.day.date.isoformat() if addition.day is not None else None,
    )


@router.post("/{session_id}/answer")
def answer_session(
    session_id: str, payload: AnswerIn, user: CurrentUser, db: DbSession
) -> StreamingResponse:
    # 先同步落这一轮：归属/状态错误要返回真正的 404/409，而不是流里一句报错。
    view = session_service.answer_session(
        db, user.id, session_id, payload.answer, defer_question=True
    )
    session = _session_out(
        db,
        user.id,
        session_service.SessionView(
            session=view.session, points=view.points, turns=view.turns
        ),
    )
    return StreamingResponse(
        _answer_events(
            user.id, session_id, session, _turn_out(view.turn), skip=False
        ),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


@router.post("/{session_id}/skip")
def skip_question(session_id: str, user: CurrentUser, db: DbSession) -> StreamingResponse:
    view = session_service.answer_session(
        db, user.id, session_id, "", skip=True, defer_question=True
    )
    session = _session_out(
        db,
        user.id,
        session_service.SessionView(
            session=view.session, points=view.points, turns=view.turns
        ),
    )
    return StreamingResponse(
        _answer_events(user.id, session_id, session, _turn_out(view.turn), skip=True),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


@router.post("/{session_id}/question")
def regenerate_question(session_id: str, user: CurrentUser, db: DbSession) -> StreamingResponse:
    """断线或模型超时后的重试入口：只补当前这一题，不重复计轮、不再扣额度。"""
    view = session_service.get_session(db, user.id, session_id)
    if view.session.status != "ongoing":
        raise interview_engine.SessionNotOngoing()
    return StreamingResponse(
        _question_events(user.id, session_id),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


@router.post("/{session_id}/hint", response_model=HintOut)
def request_hint(session_id: str, user: CurrentUser, db: DbSession) -> HintOut:
    view = session_service.hint_session(db, user.id, session_id)
    return HintOut(
        session=_session_out(
            db,
            user.id,
            session_service.SessionView(
                session=view.session, points=view.points, turns=view.turns
            ),
        ),
        hint=view.hint,
    )


@router.post("/{session_id}/end", response_model=SessionOut)
def end_session(session_id: str, user: CurrentUser, db: DbSession) -> SessionOut:
    return _session_out(db, user.id, session_service.end_session(db, user.id, session_id))
