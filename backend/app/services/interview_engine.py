"""面试引擎：一个纯函数状态机。

输入是会话状态与一条回答，输出这一轮的判定、评分、下一步状态；所有模型调用通过
`InterviewPort` 注入。这里没有数据库、没有网络、没有时间读取——测试用假端口就能把
轮次上限、跳点、取证、信息不足、收尾条件全部跑一遍。

三条硬规则（ADR-0002/0003/0004）：

- 有分必有证据：模型给了分但没有原话引用，就降级为「信息不足」，不拿中间分充数。
- 4 个考核点、单点最多 3 层；取到证据就跳点，取不到就继续下一层，层数用完换点。
- 回答少于 10 字不计轮，也**不记信息不足**，停在原题等用户补两句；不到下限的结束被拒绝。
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Protocol

from ..errors import AppError
from .rubric import DIMENSIONS, Rubric

STANDARD_BUDGET = 12
STANDARD_MIN = 8
QUICK_BUDGET = 6
QUICK_MIN = 6
STANDARD_LAYERS = 3
QUICK_LAYERS = 1
MIN_ANSWER_CHARS = 10
IDLE_TIMEOUT = timedelta(minutes=10)
SESSION_TTL = timedelta(days=7)

STRENGTHS = ("quick", "standard")
MODES = ("resume_job", "job_only")
QUALITIES = ("answered", "too_short", "unknown", "off_topic", "skipped")
POINT_COUNT = 4


class InterviewRuleError(AppError):
    status_code = 409
    code = "interview_rule_violation"


class SessionNotOngoing(InterviewRuleError):
    code = "session_not_ongoing"

    def __init__(self) -> None:
        super().__init__("这场面试已经结束或已放弃，不能再回答")


class RoundsBelowMinimum(InterviewRuleError):
    status_code = 422
    code = "rounds_below_minimum"

    def __init__(self, rounds_used: int, min_rounds: int) -> None:
        super().__init__(
            f"还没答满 {min_rounds} 轮，还差 {min_rounds - rounds_used} 轮才能结束",
            extra={"remaining_rounds": max(min_rounds - rounds_used, 0)},
        )


class InvalidPlan(InterviewRuleError):
    status_code = 422
    code = "invalid_interview_plan"


@dataclass(frozen=True)
class PointPlan:
    label: str
    dimension: str
    target_layers: int = STANDARD_LAYERS


@dataclass(frozen=True)
class PointState:
    idx: int
    label: str
    dimension: str
    target_layers: int
    layers_used: int = 0
    evidence_state: str = "pending"

    @property
    def resolved(self) -> bool:
        return self.evidence_state == "resolved"


@dataclass(frozen=True)
class TurnState:
    idx: int
    point_idx: int | None
    question: str
    answer: str
    quality: str
    dimension: str | None = None
    score: int | None = None
    structure_score: int | None = None
    evidence: tuple[str, ...] = ()
    insufficient: bool = False


@dataclass(frozen=True)
class SessionState:
    mode: str
    strength: str
    round_budget: int
    min_rounds: int
    rounds_used: int
    status: str
    points: tuple[PointState, ...]
    turns: tuple[TurnState, ...]
    current_point_idx: int | None
    current_question: str | None
    scoring_version: str = "v1"
    incomplete: bool = False


@dataclass(frozen=True)
class TurnEvaluation:
    quality: str = "answered"
    score: int | None = None
    structure_score: int | None = None
    evidence: tuple[str, ...] = ()
    insufficient: bool = False


@dataclass(frozen=True)
class StartResult:
    state: SessionState
    question: str


@dataclass(frozen=True)
class TurnResult:
    turn: TurnState
    state: SessionState
    next_question: str | None


class InterviewPort(Protocol):
    """模型侧端口：出题、判质评分。测试注入确定性假实现，生产实现走 llm.complete。"""

    def plan(
        self,
        *,
        mode: str,
        strength: str,
        resume: dict[str, object] | None,
        job: dict[str, object],
        rubric: Rubric,
    ) -> tuple[PointPlan, ...]: ...

    def ask(
        self,
        *,
        point: PointState | None,
        layer: int,
        history: tuple[TurnState, ...],
        state: SessionState,
    ) -> str: ...

    def evaluate(
        self,
        *,
        point: PointState,
        question: str,
        answer: str,
        rubric: Rubric,
    ) -> TurnEvaluation: ...

    def evaluate_closing(
        self,
        *,
        question: str,
        answer: str,
        rubric: Rubric,
    ) -> TurnEvaluation: ...

    def hint(
        self,
        *,
        point: PointState | None,
        question: str,
        layer: int,
    ) -> str: ...


def rules_for(strength: str) -> tuple[int, int]:
    if strength == "quick":
        return QUICK_BUDGET, QUICK_MIN
    if strength == "standard":
        return STANDARD_BUDGET, STANDARD_MIN
    raise InterviewRuleError(f"未知强度 {strength}；只能是 quick / standard")


def strength_for_budget(round_budget: int) -> str:
    return "quick" if round_budget == QUICK_BUDGET else "standard"


def start(
    *,
    mode: str,
    strength: str,
    port: InterviewPort,
    resume: dict[str, object] | None,
    job: dict[str, object],
    rubric: Rubric,
    defer_question: bool = False,
) -> StartResult:
    if mode not in MODES:
        raise InterviewRuleError(f"未知模式 {mode}；只能是 resume_job / job_only")
    if mode == "resume_job" and resume is None:
        raise InterviewRuleError("简历+岗位模式必须选一份简历")

    budget, minimum = rules_for(strength)
    plans = port.plan(mode=mode, strength=strength, resume=resume, job=job, rubric=rubric)
    points = _points_from_plans(plans, strength)
    state = SessionState(
        mode=mode,
        strength=strength,
        round_budget=budget,
        min_rounds=minimum,
        rounds_used=0,
        status="ongoing",
        points=points,
        turns=(),
        current_point_idx=0,
        current_question=None,
        scoring_version=rubric.version,
    )
    if defer_question:
        # 开场只定考核点；第一题交给 SSE 流，首字更快出现。
        return StartResult(state=state, question="")
    question = _ask(port, state, points[0], layer=1)
    state = replace(state, current_question=question)
    return StartResult(state=state, question=question)


def respond(
    state: SessionState,
    answer: str,
    *,
    port: InterviewPort,
    rubric: Rubric,
    skip: bool = False,
    defer_question: bool = False,
) -> TurnResult:
    """处理一条回答或一次跳过。

    `defer_question=True` 时只落这一轮的判定，不生成下一题——SSE 接口要先把 turn 与
    状态落库，再用流式方式逐字出题；生成失败时客户端可以只重试出题，不重复计轮。
    """
    if state.status != "ongoing":
        raise SessionNotOngoing()
    if not state.current_question:
        raise InterviewRuleError("当前没有待回答的问题")

    text = "" if skip else (answer or "").strip()
    point = _current_point(state)
    idx = len(state.turns)

    if skip:
        # 跳过记「信息不足」，不记 0 分，也不调用模型评分；但算一轮，避免无限跳过。
        rounds_used = state.rounds_used + 1
        next_idx: int | None
        if point is not None:
            updated_point = replace(
                point,
                layers_used=min(point.layers_used + 1, point.target_layers),
            )
            points = state.points[: point.idx] + (updated_point,) + state.points[point.idx + 1 :]
            next_idx = _next_point_idx(points, current=point.idx)
        else:
            points = state.points
            next_idx = None
        turn = TurnState(
            idx=idx,
            point_idx=point.idx if point is not None else None,
            question=state.current_question,
            answer="",
            quality="skipped",
            dimension=point.dimension if point is not None else None,
            insufficient=True,
        )
        draft = replace(
            state,
            points=points,
            turns=state.turns + (turn,),
            rounds_used=rounds_used,
            current_point_idx=next_idx,
            current_question=None,
        )
        return _settle(draft, turn, port=port, defer_question=defer_question)

    if len(text) < MIN_ANSWER_CHARS:
        turn = TurnState(
            idx=idx,
            point_idx=state.current_point_idx,
            question=state.current_question,
            answer=text,
            quality="too_short",
        )
        # 原地提示：不推进考核点、不换题、也不计轮，用户可以在同一个问题上重答。
        return TurnResult(
            turn=turn,
            state=replace(state, turns=state.turns + (turn,)),
            next_question=state.current_question,
        )

    rounds_used = state.rounds_used + 1
    points = state.points
    next_idx: int | None

    if point is None:
        # 收尾轮：不评维度分，但仍评表达结构；不计入任何考核点。
        closing = port.evaluate_closing(
            question=state.current_question, answer=text, rubric=rubric
        )
        turn = TurnState(
            idx=idx,
            point_idx=None,
            question=state.current_question,
            answer=text,
            quality="answered",
            structure_score=_structure_score(closing.structure_score),
            evidence=tuple(item.strip() for item in closing.evidence if item and item.strip()),
        )
        next_idx = None
    else:
        evaluation = _normalize_evaluation(point, port.evaluate(
            point=point, question=state.current_question, answer=text, rubric=rubric
        ))
        layers = point.layers_used + 1
        updated_point = replace(
            point,
            layers_used=layers,
            evidence_state="resolved" if evaluation.score is not None else "pending",
        )
        points = state.points[: point.idx] + (updated_point,) + state.points[point.idx + 1 :]
        turn = TurnState(
            idx=idx,
            point_idx=point.idx,
            question=state.current_question,
            answer=text,
            quality=evaluation.quality,
            dimension=point.dimension,
            score=evaluation.score,
            structure_score=evaluation.structure_score,
            evidence=evaluation.evidence,
            insufficient=evaluation.insufficient,
        )
        unusable = evaluation.quality in ("unknown", "off_topic")
        if updated_point.resolved or layers >= point.target_layers or unusable:
            next_idx = _next_point_idx(points, current=point.idx)
        else:
            next_idx = point.idx

    draft = replace(
        state,
        points=points,
        turns=state.turns + (turn,),
        rounds_used=rounds_used,
        current_point_idx=next_idx,
        current_question=None,
    )
    return _settle(draft, turn, port=port, defer_question=defer_question)


def _settle(
    draft: SessionState,
    turn: TurnState,
    *,
    port: InterviewPort,
    defer_question: bool,
) -> TurnResult:
    if _should_finish(draft):
        return TurnResult(turn=turn, state=_finished(draft), next_question=None)
    if defer_question:
        return TurnResult(turn=turn, state=draft, next_question=None)
    question = _ask_for(draft, port)
    return TurnResult(
        turn=turn,
        state=replace(draft, current_question=question),
        next_question=question,
    )


def question_cursor(state: SessionState) -> tuple[PointState | None, int]:
    """下一题落在哪个考核点、第几层；流式出题与恢复出题都从这里读。"""
    point = _current_point(state)
    if point is None:
        return None, 0
    return point, point.layers_used + 1


def ask_next(state: SessionState, *, port: InterviewPort) -> str:
    if state.status != "ongoing":
        raise SessionNotOngoing()
    return _ask_for(state, port)


def ask_stream(state: SessionState, *, port: InterviewPort) -> Iterator[str]:
    """优先用端口的流式出题；假端口没有实现时退回一次性生成，接口形状不变。"""
    if state.status != "ongoing":
        raise SessionNotOngoing()
    point, layer = question_cursor(state)
    streamer = getattr(port, "ask_stream", None)
    if streamer is not None:
        yielded = False
        for chunk in streamer(
            point=point, layer=layer, history=state.turns, state=state
        ):
            if chunk:
                yielded = True
                yield chunk
        if yielded:
            return
    yield _ask_for(state, port)


def hint(state: SessionState, *, port: InterviewPort) -> str:
    """给方向不给答案；提示不改变轮次与考核点状态。"""
    if state.status != "ongoing":
        raise SessionNotOngoing()
    if not state.current_question:
        raise InterviewRuleError("当前没有待回答的问题")
    point, layer = question_cursor(state)
    text = port.hint(
        point=point, question=state.current_question, layer=layer
    ).strip()
    if not text:
        raise InterviewRuleError("面试官没有给出提示")
    return text


def finish(state: SessionState, *, incomplete: bool = False) -> SessionState:
    if state.status != "ongoing":
        raise SessionNotOngoing()
    if state.rounds_used < state.min_rounds:
        raise RoundsBelowMinimum(state.rounds_used, state.min_rounds)
    return replace(
        state,
        status="finished",
        incomplete=incomplete,
        current_point_idx=None,
        current_question=None,
    )


def apply_idle_timeout(state: SessionState, *, idle: timedelta) -> SessionState:
    """静默 10 分钟：已达下限就收尾并标未完成；未达下限只是暂停，等 7 天过期。"""
    if state.status != "ongoing" or idle < IDLE_TIMEOUT:
        return state
    if state.rounds_used >= state.min_rounds:
        return finish(state, incomplete=True)
    return state


def _finished(state: SessionState) -> SessionState:
    return replace(
        state,
        status="finished",
        current_point_idx=None,
        current_question=None,
    )


def _should_finish(state: SessionState) -> bool:
    if state.rounds_used < state.min_rounds:
        return False
    all_resolved = all(point.resolved for point in state.points)
    return all_resolved or state.rounds_used >= state.round_budget


def _ask_for(state: SessionState, port: InterviewPort) -> str:
    point = _current_point(state)
    if point is None:
        return _ask(port, state, None, layer=0)
    return _ask(port, state, point, layer=point.layers_used + 1)


def _ask(port: InterviewPort, state: SessionState, point: PointState | None, *, layer: int) -> str:
    question = port.ask(point=point, layer=layer, history=state.turns, state=state).strip()
    if not question:
        raise InterviewRuleError("面试官没有生成问题")
    return question


def _current_point(state: SessionState) -> PointState | None:
    if state.current_point_idx is None:
        return None
    if not 0 <= state.current_point_idx < len(state.points):
        raise InterviewRuleError("当前考核点不存在")
    return state.points[state.current_point_idx]


def _next_point_idx(points: tuple[PointState, ...], *, current: int | None) -> int | None:
    start = 0 if current is None else current + 1
    for point in points[start:]:
        if not point.resolved and point.layers_used < point.target_layers:
            return point.idx
    for point in points[:start]:
        if not point.resolved and point.layers_used < point.target_layers:
            return point.idx
    return None


def _points_from_plans(plans: tuple[PointPlan, ...], strength: str) -> tuple[PointState, ...]:
    if len(plans) != POINT_COUNT:
        raise InvalidPlan(f"需要 {POINT_COUNT} 个考核点，模型给了 {len(plans)} 个")
    points: list[PointState] = []
    seen: set[str] = set()
    target_cap = QUICK_LAYERS if strength == "quick" else STANDARD_LAYERS
    for index, plan in enumerate(plans):
        label = plan.label.strip()
        if not label:
            raise InvalidPlan("考核点标题不能为空")
        if label in seen:
            raise InvalidPlan(f"考核点重复：{label}")
        if plan.dimension not in DIMENSIONS:
            raise InvalidPlan(f"未知维度 {plan.dimension}")
        target = max(1, min(int(plan.target_layers), target_cap))
        seen.add(label)
        points.append(
            PointState(
                idx=index,
                label=label,
                dimension=plan.dimension,
                target_layers=target,
            )
        )
    return tuple(points)


def _normalize_evaluation(point: PointState, raw: TurnEvaluation) -> TurnEvaluation:
    quality = raw.quality if raw.quality in QUALITIES else "unknown"
    if quality == "too_short":
        quality = "unknown"
    score = raw.score if isinstance(raw.score, int) and 1 <= raw.score <= 5 else None
    structure = (
        raw.structure_score
        if isinstance(raw.structure_score, int) and 1 <= raw.structure_score <= 5
        else None
    )
    evidence = tuple(item.strip() for item in raw.evidence if item and item.strip())
    if raw.insufficient:
        # 「信息不足」和分数互斥；即使模型同时给了，也以信息不足为准。
        score = None
    insufficient = bool(raw.insufficient) or score is None
    if score is not None and not evidence:
        # 有分必有据：没有原话就退回信息不足，不拿中间分充数。
        score = None
        insufficient = True
    if quality != "answered":
        score = None
        structure = None
        insufficient = True
    return TurnEvaluation(
        quality=quality,
        score=score,
        structure_score=structure,
        evidence=evidence,
        insufficient=insufficient,
    )


def _structure_score(value: int | None) -> int | None:
    return value if isinstance(value, int) and 1 <= value <= 5 else None
