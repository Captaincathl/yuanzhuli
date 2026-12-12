"""面试会话的路由：开场、续答、收尾。界面在下一张票，这里只交付可测试的接口。"""

from datetime import UTC, datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_serializer

from ..models import Turn
from ..services import interview_engine, quota
from ..services import sessions as session_service
from .deps import CurrentUser, DbSession

router = APIRouter(prefix="/sessions", tags=["面试会话"])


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


def _session_out(db: DbSession, user: CurrentUser, view: session_service.SessionView) -> SessionOut:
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
    )
    return _session_out(db, user, view)


@router.get("/{session_id}", response_model=SessionOut)
def get_session(session_id: str, user: CurrentUser, db: DbSession) -> SessionOut:
    return _session_out(db, user, session_service.get_session(db, user.id, session_id))


@router.post("/{session_id}/answer", response_model=AnswerOut)
def answer_session(
    session_id: str, payload: AnswerIn, user: CurrentUser, db: DbSession
) -> AnswerOut:
    view = session_service.answer_session(db, user.id, session_id, payload.answer)
    return AnswerOut(
        session=_session_out(db, user, session_service.SessionView(
            session=view.session, points=view.points, turns=view.turns
        )),
        turn=_turn_out(view.turn),
        next_question=view.next_question,
    )


@router.post("/{session_id}/end", response_model=SessionOut)
def end_session(session_id: str, user: CurrentUser, db: DbSession) -> SessionOut:
    return _session_out(db, user, session_service.end_session(db, user.id, session_id))
