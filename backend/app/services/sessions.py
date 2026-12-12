"""面试会话的持久化编排：快照、开场扣额度、逐轮落库、续答与收尾。

状态机本身在 `interview_engine.py`，这里只做四件事：

- 把档案转成**与档案脱钩的只读快照**（公司名/简历敏感值仍是密文）；
- 开场时在同一事务里扣额度、建会话与 4 个考核点；
- 每轮把引擎的判定、评分、证据、考核点进度写进 `turns` / `assessment_points`；
- 处理 7 天过期与 10 分钟静默：到期转「已放弃」，静默按轮数分流。
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import AppError
from ..models import (
    AssessmentPoint,
    DebriefReport,
    InterviewSession,
    JobProfile,
    ResumeProfile,
    Turn,
    new_id,
    utcnow,
)
from ..security import crypto
from . import debrief, quota, resume_content
from . import interview_engine as engine
from . import jobs as job_service
from . import resumes as resume_service
from . import rubric as rubric_service
from .settings import company_masking_enabled

logger = logging.getLogger("app.sessions")

SESSION_TTL = engine.SESSION_TTL



class SessionNotFound(AppError):
    status_code = 404
    code = "session_not_found"

    def __init__(self) -> None:
        super().__init__("面试会话不存在")


class SessionStartInvalid(AppError):
    status_code = 422
    code = "invalid_session_start"


class ReportNotReady(AppError):
    status_code = 409
    code = "report_not_ready"

    def __init__(self, remaining_rounds: int = 0) -> None:
        message = "这场面试还没结束，先答完再来看复盘。"
        if remaining_rounds > 0:
            message = f"这场还没答满，还差 {remaining_rounds} 轮才能结束并生成复盘。"
        super().__init__(message, extra={"remaining_rounds": remaining_rounds})


class ReportUnavailable(AppError):
    status_code = 409
    code = "report_unavailable"

    def __init__(self) -> None:
        super().__init__("这一场没有答过任何一轮，没有可复盘的证据")


@dataclass(frozen=True)
class SessionView:
    session: InterviewSession
    points: list[AssessmentPoint]
    turns: list[Turn]


@dataclass(frozen=True)
class AnswerView:
    session: InterviewSession
    points: list[AssessmentPoint]
    turns: list[Turn]
    turn: Turn
    next_question: str | None


@dataclass(frozen=True)
class HintView:
    session: InterviewSession
    points: list[AssessmentPoint]
    turns: list[Turn]
    hint: str


@dataclass(frozen=True)
class ReportView:
    session: InterviewSession
    payload: dict[str, object]


def default_port(db: Session, user_id: str) -> engine.InterviewPort:
    from .interview_llm import InterviewLLMPort

    # 用户关掉「隐藏公司名」后，出题/评分也应使用同一偏好（ADR-0009）。
    return InterviewLLMPort(mask_companies=company_masking_enabled(db, user_id))


def default_debrief_port(db: Session, user_id: str) -> debrief.Narrator:
    from .debrief_llm import DebriefLLMPort

    # 复盘叙述同样是一次外发请求，跟随同一个公司名脱敏开关。
    return DebriefLLMPort(mask_companies=company_masking_enabled(db, user_id))


def create_session(
    db: Session,
    user_id: str,
    *,
    job_id: str,
    resume_id: str | None = None,
    mode: str = "resume_job",
    strength: str = "standard",
    defer_question: bool = False,
    now: datetime | None = None,
    port: engine.InterviewPort | None = None,
) -> SessionView:
    moment = now or utcnow()
    if mode == "resume_job":
        if not resume_id:
            raise SessionStartInvalid("简历+岗位模式必须选一份简历")
        resume_row = resume_service.get_resume(db, user_id, resume_id)
        resume_snapshot = _resume_snapshot(resume_row)
        resume_context = _resume_context(resume_snapshot)
    elif mode == "job_only":
        if resume_id:
            raise SessionStartInvalid("仅岗位模式不需要简历")
        resume_row = None
        resume_snapshot = None
        resume_context = None
    else:
        raise SessionStartInvalid("模式只能是 resume_job / job_only")

    job_row = job_service.get_job(db, user_id, job_id)
    job_snapshot = _job_snapshot(job_row)
    job_context = _job_context(job_snapshot)

    current_rubric = rubric_service.current(db)
    selected_port = port or default_port(db, user_id)
    # 额度已经用尽就不必再花一次模型调用；真正的扣减仍在出题成功后用 UPSERT 原子完成。
    if quota.remaining_interviews(db, user_id, now=moment) <= 0:
        raise quota.QuotaExhausted(
            settings.free_daily_interviews,
            quota.resets_at(moment),
            quota.seconds_until_reset(moment),
        )
    started = engine.start(
        mode=mode,
        strength=strength,
        port=selected_port,
        resume=resume_context,
        job=job_context,
        rubric=current_rubric,
        defer_question=defer_question,
    )
    # 出题成功后才扣额度：模型不可用不该烧掉用户今天的名额。
    quota.charge_interview(db, user_id, now=moment)

    session = InterviewSession(
        id=new_id(),
        user_id=user_id,
        resume_snapshot=resume_snapshot,
        job_snapshot=job_snapshot,
        mode=mode,
        status=started.state.status,
        round_budget=started.state.round_budget,
        min_rounds=started.state.min_rounds,
        rounds_used=0,
        scoring_version=started.state.scoring_version,
        quota_charged=1,
        current_question=started.state.current_question,
        current_point_idx=started.state.current_point_idx,
        incomplete=0,
        started_at=moment,
        last_activity_at=moment,
        expires_at=moment + SESSION_TTL,
    )
    db.add(session)
    db.flush()
    points = [
        AssessmentPoint(
            id=new_id(),
            session_id=session.id,
            idx=point.idx,
            label=point.label,
            dimension=point.dimension,
            target_layers=point.target_layers,
            layers_used=point.layers_used,
            evidence_state=point.evidence_state,
        )
        for point in started.state.points
    ]
    db.add_all(points)
    db.commit()
    return _view(db, session)


def session_for(db: Session, user_id: str, session_id: str) -> InterviewSession:
    """这一场会话；不是自己的就等于不存在（不泄露「有没有这一场」）。"""
    row = db.scalar(
        select(InterviewSession).where(
            InterviewSession.id == session_id,
            InterviewSession.user_id == user_id,
        )
    )
    if row is None:
        raise SessionNotFound()
    return row


def get_session(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    now: datetime | None = None,
) -> SessionView:
    row = session_for(db, user_id, session_id)
    _settle_time(db, row, now or utcnow())
    return _view(db, row)


def answer_session(
    db: Session,
    user_id: str,
    session_id: str,
    answer: str,
    *,
    skip: bool = False,
    defer_question: bool = False,
    now: datetime | None = None,
    port: engine.InterviewPort | None = None,
) -> AnswerView:
    moment = now or utcnow()
    view = get_session(db, user_id, session_id, now=moment)
    session = view.session
    if session.status != "ongoing":
        raise engine.SessionNotOngoing()

    current_rubric = rubric_service.require_scorable(db, session.scoring_version)
    state = _state(view)
    selected_port = port or default_port(db, user_id)
    result = engine.respond(
        state,
        answer,
        port=selected_port,
        rubric=current_rubric,
        skip=skip,
        defer_question=defer_question,
    )

    point_by_idx = {point.idx: point for point in view.points}
    point_id = (
        point_by_idx[result.turn.point_idx].id
        if result.turn.point_idx is not None
        else None
    )
    turn = Turn(
        id=new_id(),
        session_id=session.id,
        point_id=point_id,
        idx=result.turn.idx,
        question=result.turn.question,
        answer=result.turn.answer,
        quality=result.turn.quality,
        dimension=result.turn.dimension,
        score=result.turn.score,
        structure_score=result.turn.structure_score,
        evidence=list(result.turn.evidence),
        insufficient=int(result.turn.insufficient),
        hint_used=int(session.hint_used),
        created_at=moment,
    )
    db.add(turn)

    for updated in result.state.points:
        row = point_by_idx[updated.idx]
        row.layers_used = updated.layers_used
        row.evidence_state = updated.evidence_state

    session.rounds_used = result.state.rounds_used
    session.status = result.state.status
    session.incomplete = int(result.state.incomplete)
    session.current_question = result.state.current_question
    session.current_point_idx = result.state.current_point_idx
    session.current_hint = None
    session.hint_used = 0
    session.last_activity_at = moment
    if result.state.status == "finished":
        session.ended_at = moment
    db.commit()
    view = _view(db, session)
    return AnswerView(
        session=view.session,
        points=view.points,
        turns=view.turns,
        turn=turn,
        next_question=result.next_question,
    )


def stream_next_question(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    now: datetime | None = None,
    port: engine.InterviewPort | None = None,
) -> Iterator[tuple[str, object]]:
    """为当前会话生成下一题，逐段产出 `delta`，最后产出 `done`。

    已有一题时直接 `done`（续答/重试不重复出题）；生成失败时异常向上抛，题目不落库，
    客户端重试只会重新出题，不会重复计轮。
    """
    moment = now or utcnow()
    view = get_session(db, user_id, session_id, now=moment)
    session = view.session
    if session.status != "ongoing":
        raise engine.SessionNotOngoing()
    if session.current_question:
        yield ("done", view)
        return

    state = _state(view)
    selected_port = port or default_port(db, user_id)
    pieces: list[str] = []
    for delta in engine.ask_stream(state, port=selected_port):
        pieces.append(delta)
        yield ("delta", delta)
    question = "".join(pieces).strip()
    if not question:
        raise engine.InterviewRuleError("面试官没有生成问题")
    session.current_question = question
    session.last_activity_at = moment
    db.commit()
    yield ("done", _view(db, session))


def hint_session(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    now: datetime | None = None,
    port: engine.InterviewPort | None = None,
) -> HintView:
    moment = now or utcnow()
    view = get_session(db, user_id, session_id, now=moment)
    session = view.session
    if session.status != "ongoing":
        raise engine.SessionNotOngoing()
    state = _state(view)
    selected_port = port or default_port(db, user_id)
    text = engine.hint(state, port=selected_port)
    session.current_hint = text
    session.hint_used = 1
    session.last_activity_at = moment
    db.commit()
    return HintView(
        session=session,
        points=view.points,
        turns=view.turns,
        hint=text,
    )


def ongoing_sessions(
    db: Session,
    user_id: str,
    *,
    now: datetime | None = None,
) -> list[SessionView]:
    """工作台续答入口：只给还没结束、也还没过 7 天的场次，最近动过的排前面。"""
    moment = now or utcnow()
    rows = list(
        db.scalars(
            select(InterviewSession)
            .where(
                InterviewSession.user_id == user_id,
                InterviewSession.status == "ongoing",
            )
            .order_by(InterviewSession.last_activity_at.desc())
        )
    )
    views: list[SessionView] = []
    for row in rows:
        # 静默超时或 7 天到期的场次先在读的时候结清，工作台不展示一个点进去就结束的入口。
        _settle_time(db, row, moment)
        if row.status == "ongoing":
            views.append(_view(db, row))
    return views


def end_session(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    now: datetime | None = None,
) -> SessionView:
    moment = now or utcnow()
    view = get_session(db, user_id, session_id, now=moment)
    if view.session.status != "ongoing":
        raise engine.SessionNotOngoing()
    state = engine.finish(_state(view))
    view.session.status = state.status
    view.session.incomplete = int(state.incomplete)
    view.session.current_question = None
    view.session.current_point_idx = None
    view.session.current_hint = None
    view.session.hint_used = 0
    view.session.ended_at = moment
    view.session.last_activity_at = moment
    db.commit()
    return _view(db, view.session)


def recent_sessions(
    db: Session,
    user_id: str,
    *,
    limit: int = 5,
    now: datetime | None = None,
) -> list[SessionView]:
    """工作台的「最近完成」：已结束或已放弃但答过题的场次，报告可回看。"""
    moment = now or utcnow()
    rows = list(
        db.scalars(
            select(InterviewSession)
            .where(
                InterviewSession.user_id == user_id,
                InterviewSession.status.in_(("finished", "abandoned")),
                InterviewSession.rounds_used > 0,
            )
            .order_by(InterviewSession.ended_at.desc())
            .limit(limit)
        )
    )
    views: list[SessionView] = []
    for row in rows:
        _settle_time(db, row, moment)
        if row.status in {"finished", "abandoned"}:
            views.append(_view(db, row))
    return views


def report_session(
    db: Session,
    user_id: str,
    session_id: str,
    *,
    now: datetime | None = None,
    port: debrief.Narrator | None = None,
) -> ReportView:
    """生成或回看一场面试的复盘报告。

    报告只在会话结束后才有；确定性部分（分数、覆盖、证据、信息不足）每次都能重算，
    模型只写人话。已经生成过模型叙述的报告直接复用，不再花模型调用；只有基础结论的
    报告会在下次回看时重试一次叙述，模型恢复后自动升级。
    """
    moment = now or utcnow()
    view = get_session(db, user_id, session_id, now=moment)
    session = view.session
    if session.status == "ongoing":
        raise ReportNotReady(max(session.min_rounds - session.rounds_used, 0))
    if session.status == "abandoned" and not view.turns:
        raise ReportUnavailable()
    report_incomplete = bool(session.incomplete) or session.status == "abandoned"

    row = db.scalar(select(DebriefReport).where(DebriefReport.session_id == session.id))
    if row is not None and row.status == "model":
        return ReportView(session=session, payload=row.payload)

    base = debrief.build_report(
        session=session,
        points=view.points,
        turns=view.turns,
        generated_at=moment,
        incomplete=report_incomplete,
    )
    payload = debrief.to_payload(base)
    selected = port or default_debrief_port(db, user_id)
    try:
        narrative = selected.narrate(
            report=base,
            job_title=str(session.job_snapshot.get("title") or ""),
        )
    except AppError as exc:
        # 模型不可用不挡报告：基础结论照出，下次回看再补人话。
        logger.warning("复盘叙述降级 session=%s code=%s", session.id, exc.code)
    except Exception:
        logger.exception("复盘叙述失败 session=%s", session.id)
    else:
        payload = debrief.to_payload(debrief.apply_narrative(base, narrative))

    source = str(payload["narrative_source"])
    if row is None:
        row = DebriefReport(
            id=new_id(),
            session_id=session.id,
            scoring_version=session.scoring_version,
            status=source,
            payload=payload,
            generated_at=moment,
        )
        db.add(row)
    else:
        row.status = source
        row.payload = payload
        row.generated_at = moment
    db.commit()
    return ReportView(session=session, payload=payload)


def expire_stale_sessions(db: Session, *, now: datetime | None = None) -> int:
    """后台任务入口：7 天到期后按轮数分流，已达下限的收尾标未完成，其余转已放弃。"""
    moment = now or utcnow()
    finished = db.execute(
        update(InterviewSession)
        .where(
            InterviewSession.status == "ongoing",
            InterviewSession.expires_at <= moment,
            InterviewSession.rounds_used >= InterviewSession.min_rounds,
        )
        .values(
            status="finished",
            incomplete=1,
            current_question=None,
            current_point_idx=None,
            current_hint=None,
            hint_used=0,
            ended_at=moment,
        )
    )
    abandoned = db.execute(
        update(InterviewSession)
        .where(
            InterviewSession.status == "ongoing",
            InterviewSession.expires_at <= moment,
            InterviewSession.rounds_used < InterviewSession.min_rounds,
        )
        .values(
            status="abandoned",
            current_question=None,
            current_point_idx=None,
            current_hint=None,
            hint_used=0,
        )
    )
    db.commit()
    return int((finished.rowcount or 0) + (abandoned.rowcount or 0))


def resume_snapshot_view(snapshot: dict[str, object] | None) -> dict[str, object] | None:
    if not snapshot:
        return None
    return {
        "id": snapshot.get("id"),
        "name": snapshot.get("name"),
        "direction": snapshot.get("direction"),
    }


def job_snapshot_view(snapshot: dict[str, object]) -> dict[str, object]:
    return {
        "id": snapshot.get("id"),
        "company": _job_context(snapshot).get("company", ""),
        "title": snapshot.get("title", ""),
    }


def _settle_time(db: Session, session: InterviewSession, moment: datetime) -> None:
    if session.status != "ongoing":
        return
    if session.expires_at <= moment:
        if session.rounds_used >= session.min_rounds:
            # 已经答够下限：7 天内没回来，也要留一份「未完成」的结果，而不是当没发生过。
            session.status = "finished"
            session.incomplete = 1
            session.ended_at = moment
        else:
            session.status = "abandoned"
        session.current_question = None
        session.current_point_idx = None
        db.commit()
        return
    view = _view(db, session)
    state = engine.apply_idle_timeout(_state(view), idle=moment - session.last_activity_at)
    if state.status == "finished":
        session.status = "finished"
        session.incomplete = int(state.incomplete)
        session.current_question = None
        session.current_point_idx = None
        session.ended_at = moment
        db.commit()


def _view(db: Session, session: InterviewSession) -> SessionView:
    points = list(
        db.scalars(
            select(AssessmentPoint)
            .where(AssessmentPoint.session_id == session.id)
            .order_by(AssessmentPoint.idx)
        )
    )
    turns = list(
        db.scalars(
            select(Turn)
            .where(Turn.session_id == session.id)
            .order_by(Turn.idx)
        )
    )
    return SessionView(session=session, points=points, turns=turns)


def _state(view: SessionView) -> engine.SessionState:
    points = tuple(
        engine.PointState(
            idx=point.idx,
            label=point.label,
            dimension=point.dimension,
            target_layers=point.target_layers,
            layers_used=point.layers_used,
            evidence_state=point.evidence_state,
        )
        for point in view.points
    )
    point_idx_by_id = {point.id: point.idx for point in view.points}
    turns = tuple(
        engine.TurnState(
            idx=turn.idx,
            point_idx=point_idx_by_id.get(turn.point_id) if turn.point_id else None,
            question=turn.question,
            answer=turn.answer or "",
            quality=turn.quality or "unknown",
            dimension=turn.dimension,
            score=turn.score,
            structure_score=turn.structure_score,
            evidence=tuple(turn.evidence or ()),
            insufficient=bool(turn.insufficient),
        )
        for turn in view.turns
    )
    session = view.session
    return engine.SessionState(
        mode=session.mode,
        strength=engine.strength_for_budget(session.round_budget),
        round_budget=session.round_budget,
        min_rounds=session.min_rounds,
        rounds_used=session.rounds_used,
        status=session.status,
        points=points,
        turns=turns,
        current_point_idx=session.current_point_idx,
        current_question=session.current_question,
        scoring_version=session.scoring_version,
        incomplete=bool(session.incomplete),
    )


def _resume_snapshot(row: ResumeProfile) -> dict[str, object]:
    # parsed 仍是占位符；secrets_enc 以密文随快照冻结，出题时才能还原公司名并按用户偏好
    # 决定是否发原文（开关关闭时姓名/手机仍由网关脱敏）。档案删除后快照依然自足。
    return {
        "id": row.id,
        "name": row.name,
        "direction": row.direction,
        "parsed": row.parsed,
        "secrets_enc": _b64(row.secrets_enc),
    }


def _job_snapshot(row: JobProfile) -> dict[str, object]:
    return {
        "id": row.id,
        "company_enc": _b64(row.company_enc),
        "title": row.title,
        "jd_parsed": job_service.jd_parsed_of(row),
    }


def _resume_context(snapshot: dict[str, object]) -> dict[str, object]:
    parsed = snapshot.get("parsed")
    secrets = _unb64(snapshot.get("secrets_enc"))
    return {
        "id": snapshot.get("id"),
        "name": snapshot.get("name"),
        "direction": snapshot.get("direction"),
        "parsed": resume_content.open_parsed(parsed if isinstance(parsed, dict) else {}, secrets),
    }


def _job_context(snapshot: dict[str, object]) -> dict[str, object]:
    blob = _unb64(snapshot.get("company_enc"))
    company = ""
    if blob:
        try:
            company = crypto.decrypt_text(blob)
        except crypto.DecryptionError:
            logger.warning("会话快照里的公司名无法解密")
    return {
        "id": snapshot.get("id"),
        "company": company,
        "title": snapshot.get("title", ""),
        "jd_parsed": snapshot.get("jd_parsed", {}),
    }


def _b64(blob: bytes | None) -> str | None:
    return base64.b64encode(blob).decode("ascii") if blob else None


def _unb64(value: object) -> bytes | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return base64.b64decode(value.encode("ascii"))
    except ValueError:
        return None
