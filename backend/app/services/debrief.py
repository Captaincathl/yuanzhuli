"""复盘报告：把一轮面试的评分、证据、覆盖情况收成一张可回看的结论页。

这里是纯函数：输入会话、考核点、轮次与评分口径，输出三个维度均分、每条结论引用的
原话、4 个考核点的覆盖表、信息不足清单与 3 条改进动作。模型只负责把这些事实写成
人话（`Narrative`），不负责算分；模型不可用时，基础结论仍然完整可读（ADR-0002/0003）。

三条硬规则：

- 维度分只算有分的轮，信息不足的轮不参与均分，另列清单并写明「没有得分，也没有扣分」。
- 「表达结构」取每轮单独的结构分列，不拿该维度考核点的分数凑。
- 每条维度结论至少挂一条候选人原话，并带轮次编号；取不到原话的维度显示信息不足。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Protocol

from .rubric import DIMENSION_LABELS, DIMENSIONS

if TYPE_CHECKING:
    from ..models import AssessmentPoint, InterviewSession, Turn

INSUFFICIENT_NOTE = "这一轮没有得分，也没有扣分。"
MAX_EVIDENCE_PER_DIMENSION = 2
ACTION_COUNT = 3


@dataclass(frozen=True)
class EvidenceRef:
    turn_idx: int
    quote: str
    question: str


@dataclass(frozen=True)
class DimensionResult:
    dimension: str
    label: str
    score: float | None
    turn_count: int
    insufficient: bool
    conclusion: str
    evidence: tuple[EvidenceRef, ...]


@dataclass(frozen=True)
class TotalResult:
    score: float | None
    dimension_count: int


@dataclass(frozen=True)
class CoverageRow:
    idx: int
    label: str
    dimension: str
    rounds: int
    layers_used: int
    target_layers: int
    resolved: bool


@dataclass(frozen=True)
class InsufficientTurn:
    turn_idx: int
    question: str
    reason: str
    note: str = INSUFFICIENT_NOTE


@dataclass(frozen=True)
class TurnReview:
    idx: int
    question: str
    answer: str
    quality: str
    dimension: str | None
    score: int | None
    structure_score: int | None
    evidence: tuple[str, ...]
    insufficient: bool
    comment: str


@dataclass(frozen=True)
class Report:
    scoring_version: str
    session_status: str
    incomplete: bool
    total: TotalResult
    dimensions: tuple[DimensionResult, ...]
    coverage: tuple[CoverageRow, ...]
    insufficient_turns: tuple[InsufficientTurn, ...]
    turns: tuple[TurnReview, ...]
    actions: tuple[str, ...]
    generated_at: datetime
    narrative_source: str = "basic"


@dataclass(frozen=True)
class Narrative:
    """模型写的人话：维度结论、逐题点评、改进动作；事实与证据仍由本模块提供。"""

    conclusions: Mapping[str, str]
    comments: Mapping[int, str]
    actions: tuple[str, ...]


class Narrator(Protocol):
    """复盘叙述端口；测试注入确定性假实现，生产实现走 llm.complete。"""

    def narrate(
        self, *, report: Report, job_title: str
    ) -> Narrative: ...


def build_report(
    *,
    session: InterviewSession,
    points: Sequence[AssessmentPoint],
    turns: Sequence[Turn],
    generated_at: datetime,
    incomplete: bool | None = None,
) -> Report:
    ordered_points = sorted(points, key=lambda point: point.idx)
    ordered_turns = sorted(turns, key=lambda turn: turn.idx)
    dimensions = tuple(
        _dimension_result(dimension, ordered_turns) for dimension in DIMENSIONS
    )
    used = tuple(item for item in dimensions if item.score is not None)
    # I5：总分只在三个维度都有分时按三维等权平均；缺一个维度就留空，不拿有分维度凑总分。
    total = TotalResult(
        score=(
            round(sum(item.score or 0 for item in used) / len(DIMENSIONS), 1)
            if len(used) == len(DIMENSIONS)
            else None
        ),
        dimension_count=len(used),
    )
    weak = _weak_dimensions(dimensions)
    return Report(
        scoring_version=session.scoring_version,
        session_status=session.status,
        incomplete=bool(session.incomplete) if incomplete is None else incomplete,
        total=total,
        dimensions=dimensions,
        coverage=_coverage(ordered_points, ordered_turns),
        insufficient_turns=_insufficient_turns(ordered_turns),
        turns=tuple(_turn_review(turn) for turn in ordered_turns),
        actions=tuple(_basic_actions(weak, ordered_turns)),
        generated_at=generated_at,
    )


def apply_narrative(report: Report, narrative: Narrative) -> Report:
    """用模型文本替换结论与点评，但证据、分数与覆盖表保持我们的口径。"""
    conclusions = {
        key: text.strip()
        for key, text in narrative.conclusions.items()
        if key in DIMENSIONS and isinstance(text, str) and text.strip()
    }
    comments = {
        key: text.strip()
        for key, text in narrative.comments.items()
        if isinstance(key, int)
        and isinstance(text, str)
        and text.strip()
        and key in _turn_idxs(report)
    }
    dimensions = tuple(
        _with_model_conclusion(item, conclusions[item.dimension])
        if item.score is not None and item.dimension in conclusions
        else item
        for item in report.dimensions
    )
    turns = tuple(
        replace(turn, comment=comments.get(turn.idx, turn.comment))
        if turn.quality == "answered" and not turn.insufficient
        else turn
        for turn in report.turns
    )
    actions = _merge_actions(narrative.actions, report.actions)
    return replace(
        report,
        dimensions=dimensions,
        turns=turns,
        actions=actions,
        narrative_source="model",
    )


def to_payload(report: Report) -> dict[str, object]:
    """落库与 HTTP 共用的一种形状；前端只读这个结构。"""
    available = report.total.dimension_count
    if available == 0:
        note = "本场没有取到可计分的证据，总分留空，三个维度分别说明信息不足。"
    elif available == len(DIMENSIONS):
        note = "三个维度等权平均，总分只作辅助展示。"
    else:
        note = "有维度信息不足，总分不计算；维度分照常展示，信息不足的维度不计分。"
    rounds = _round_numbers(report.turns)
    return {
        "scoring_version": report.scoring_version,
        "session_status": report.session_status,
        "incomplete": report.incomplete,
        "narrative_source": report.narrative_source,
        "generated_at": report.generated_at.isoformat(),
        "total": {
            "score": report.total.score,
            "dimension_count": available,
            "note": note,
        },
        "dimensions": [
            {
                "dimension": item.dimension,
                "label": item.label,
                "score": item.score,
                "turn_count": item.turn_count,
                "insufficient": item.insufficient,
                "conclusion": item.conclusion,
                "evidence": [
                    {
                        "round": rounds[ref.turn_idx],
                        "quote": ref.quote,
                        "question": ref.question,
                    }
                    for ref in item.evidence
                ],
            }
            for item in report.dimensions
        ],
        "coverage": [
            {
                "idx": row.idx,
                "label": row.label,
                "dimension": row.dimension,
                "dimension_label": DIMENSION_LABELS[row.dimension],
                "rounds": row.rounds,
                "layers_used": row.layers_used,
                "target_layers": row.target_layers,
                "resolved": row.resolved,
            }
            for row in report.coverage
        ],
        "insufficient_turns": [
            {
                "round": rounds[item.turn_idx],
                "question": item.question,
                "reason": item.reason,
                "note": item.note,
            }
            for item in report.insufficient_turns
        ],
        "turns": [
            {
                "round": rounds[turn.idx],
                "counted": turn.quality != "too_short",
                "question": turn.question,
                "answer": turn.answer,
                "quality": turn.quality,
                "dimension": turn.dimension,
                "score": turn.score,
                "structure_score": turn.structure_score,
                "evidence": list(turn.evidence),
                "insufficient": turn.insufficient,
                "comment": turn.comment,
            }
            for turn in report.turns
        ],
        "actions": list(report.actions),
    }


def _dimension_result(dimension: str, turns: Sequence[Turn]) -> DimensionResult:
    label = DIMENSION_LABELS[dimension]
    scored = [turn for turn in turns if _turn_score(turn, dimension) is not None]
    values = [_turn_score(turn, dimension) for turn in scored]
    values = [value for value in values if value is not None]
    score = round(sum(values) / len(values), 1) if values else None
    evidence = _evidence_refs(dimension, scored)
    if score is not None and not evidence:
        # 报告层面的「有分必有据」：连一条原话都挂不上，就不拿分数糊弄人。
        score = None
    if score is None:
        conclusion = "信息不足：这一维度没有取到可引用的原话，本场不计分。"
    else:
        band, sentence = _band_description(score)
        conclusion = f"{label} {score:.1f} 分（{band}）：{sentence}"
    return DimensionResult(
        dimension=dimension,
        label=label,
        score=score,
        turn_count=len(values),
        insufficient=score is None,
        conclusion=conclusion,
        evidence=evidence,
    )


def _turn_score(turn: Turn, dimension: str) -> int | None:
    if turn.quality not in (None, "answered") or turn.insufficient:
        # 信息不足的轮不参与任何维度均分，表达结构也一样。
        return None
    if dimension == "communication":
        # 表达结构取单独的结构分列，不拿该维度考核点的分数凑。
        return turn.structure_score
    if turn.dimension != dimension:
        return None
    return turn.score


def _evidence_refs(dimension: str, scored: Sequence[Turn]) -> tuple[EvidenceRef, ...]:
    ranked = sorted(
        (turn for turn in scored if _quote(turn)),
        key=lambda turn: (-(_turn_score(turn, dimension) or 0), turn.idx),
    )
    return tuple(
        EvidenceRef(turn_idx=turn.idx, quote=_quote(turn), question=turn.question)
        for turn in ranked[:MAX_EVIDENCE_PER_DIMENSION]
    )


def _quote(turn: Turn) -> str:
    for item in turn.evidence or ():
        text = (item or "").strip()
        if text:
            return text
    return ""


def _coverage(points: Sequence[AssessmentPoint], turns: Sequence[Turn]) -> tuple[CoverageRow, ...]:
    rows: list[CoverageRow] = []
    for point in points:
        rounds = sum(
            1
            for turn in turns
            if turn.point_id == point.id and turn.quality != "too_short"
        )
        rows.append(
            CoverageRow(
                idx=point.idx,
                label=point.label,
                dimension=point.dimension,
                rounds=rounds,
                layers_used=point.layers_used,
                target_layers=point.target_layers,
                resolved=point.evidence_state == "resolved",
            )
        )
    return tuple(rows)


def _insufficient_turns(turns: Sequence[Turn]) -> tuple[InsufficientTurn, ...]:
    return tuple(
        InsufficientTurn(
            turn_idx=turn.idx,
            question=turn.question,
            reason=(
                "insufficient"
                if turn.quality in (None, "answered")
                else turn.quality
            ),
        )
        for turn in turns
        if turn.insufficient and turn.quality != "too_short"
    )


def _turn_review(turn: Turn) -> TurnReview:
    return TurnReview(
        idx=turn.idx,
        question=turn.question,
        answer=turn.answer or "",
        quality=turn.quality or "unknown",
        dimension=turn.dimension,
        score=turn.score,
        structure_score=turn.structure_score,
        evidence=tuple(item for item in (turn.evidence or ()) if item),
        insufficient=bool(turn.insufficient),
        comment=_basic_comment(turn),
    )


def _basic_comment(turn: Turn) -> str:
    quote = _quote(turn)
    if turn.quality == "too_short":
        return "回答过短，这一轮未计入轮次，也没有扣分。"
    if turn.quality == "skipped":
        return "这一轮选择跳过，记为信息不足，没有得分，也没有扣分。"
    if turn.insufficient:
        return "没有取到可引用的原话，这一轮记为信息不足，不计分。"
    if turn.score is not None and turn.dimension:
        label = DIMENSION_LABELS[turn.dimension]
        reference = f"依据是回答里的「{quote}」" if quote else "但这一轮没有留下原话"
        return f"{label} {turn.score} 分，{reference}。"
    if turn.structure_score is not None:
        reference = f"依据是回答里的「{quote}」" if quote else "但这一轮没有留下原话"
        return f"表达结构 {turn.structure_score} 分，{reference}。"
    return "这一轮已作答。"


def _weak_dimensions(dimensions: Sequence[DimensionResult]) -> tuple[str, ...]:
    scored = sorted(
        (item for item in dimensions if item.score is not None),
        key=lambda item: item.score or 0,
    )
    insufficient = [item for item in dimensions if item.score is None]
    ordered: list[str] = [item.dimension for item in scored if (item.score or 0) < 4.0]
    ordered.extend(item.dimension for item in insufficient)
    ordered.extend(item.dimension for item in scored if item.dimension not in ordered)
    return tuple(dict.fromkeys(ordered))[:2]


def _basic_actions(weak: Sequence[str], turns: Sequence[Turn]) -> list[str]:
    labels = [DIMENSION_LABELS[item] for item in weak] or [
        DIMENSION_LABELS["project_depth"],
        DIMENSION_LABELS["communication"],
    ]
    weakest = labels[0]
    insufficient = sum(
        1 for turn in turns if turn.insufficient and turn.quality != "too_short"
    )
    second = (
        f"把本场标为「信息不足」的 {insufficient} 轮问题重答一遍，每轮至少给一个能核对的事实。"
        if insufficient
        else "把本场 4 个考核点各写一条 30 秒口述稿，先结论、再依据。"
    )
    third = "下一场开始前，用 3 分钟复述最强的一个项目：问题、方案、验证结果。"
    return [
        f"用 STAR 重写一个「{weakest}」项目片段：背景一句、取舍两句、结果带指标。",
        second,
        third,
    ]


def _merge_actions(narrative: Sequence[str], fallback: Sequence[str]) -> tuple[str, ...]:
    actions: list[str] = []
    for item in narrative:
        text = (item or "").strip()
        if text and text not in actions:
            actions.append(text)
        if len(actions) == ACTION_COUNT:
            break
    for item in fallback:
        if len(actions) == ACTION_COUNT:
            break
        if item not in actions:
            actions.append(item)
    return tuple(actions[:ACTION_COUNT])


def _turn_idxs(report: Report) -> set[int]:
    return {turn.idx for turn in report.turns}


def _with_model_conclusion(item: DimensionResult, text: str) -> DimensionResult:
    """模型只加一句人话；分数与档位由我们写在前面，避免模型把分数说反。"""
    band, _ = _band_description(item.score or 0)
    return replace(
        item,
        conclusion=f"{item.label} {item.score:.1f} 分（{band}）：{text}",
    )


def _round_numbers(turns: Sequence[TurnReview]) -> dict[int, int]:
    """轮次按「计入的轮」编号；过短回答是同一轮的补答，不占新轮次。"""
    mapping: dict[int, int] = {}
    counted = 0
    for turn in turns:
        if turn.quality == "too_short":
            mapping[turn.idx] = counted + 1
        else:
            counted += 1
            mapping[turn.idx] = counted
    return mapping


def _band_description(score: float) -> tuple[str, str]:
    band = int(score + 0.5)
    return {
        5: ("证据充分", "能拿出具体做法和结果，追问下也守得住细节。"),
        4: ("较扎实", "关键取舍讲得清楚，个别数字还能再落到口径。"),
        3: ("基本达标", "方向说得出来，但证据集中在过程，结果与复盘偏薄。"),
        2: ("偏弱", "更多是在描述职责，缺少可核对的取舍与结果。"),
        1: ("明显不足", "目前只有结论性表述，还没有能支撑结论的细节。"),
    }.get(band, ("基本达标", "方向说得出来，但证据还可以更具体。"))
