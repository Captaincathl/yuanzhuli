"""面试引擎的缝：纯状态机，假端口，无网络、无数据库。"""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.services.interview_engine import (
    MIN_ANSWER_CHARS,
    InterviewRuleError,
    RoundsBelowMinimum,
    SessionNotOngoing,
    TurnEvaluation,
    apply_idle_timeout,
    ask_stream,
    finish,
    hint,
    question_cursor,
    respond,
    start,
)
from app.services.rubric import DIMENSIONS, Rubric


class FakePort:
    def __init__(
        self,
        *,
        plans=None,
        evaluations=None,
        questions=None,
    ) -> None:
        self.plans = plans or [
            ("项目经历", "project_depth", 3),
            ("技术深度", "technical", 3),
            ("协作沟通", "communication", 3),
            ("系统设计", "technical", 3),
        ]
        self.evaluations = list(evaluations or [])
        self.questions = list(questions or [])
        self.ask_calls: list[dict] = []
        self.eval_calls: list[dict] = []
        self.plan_calls: list[dict] = []

    def plan(self, **kwargs):
        from app.services.interview_engine import PointPlan

        self.plan_calls.append(kwargs)
        return tuple(
            PointPlan(label=label, dimension=dimension, target_layers=layers)
            for label, dimension, layers in self.plans
        )

    def ask(self, *, point, layer, history, state):
        self.ask_calls.append({"point": point, "layer": layer, "turns": len(history)})
        if self.questions:
            return self.questions.pop(0)
        return f"问题 {len(self.ask_calls)}"

    def evaluate(self, *, point, question, answer, rubric):
        self.eval_calls.append(
            {"point": point, "question": question, "answer": answer, "rubric": rubric}
        )
        if self.evaluations:
            return self.evaluations.pop(0)
        return TurnEvaluation(quality="answered", score=4, evidence=("我说了具体做法",))

    def evaluate_closing(self, *, question, answer, rubric):
        return TurnEvaluation(quality="answered", structure_score=3, evidence=("收尾的原话",))

    def hint(self, *, point, question, layer):
        return "可以从取舍和指标这两个方向想想。"

    def ask_stream(self, *, point, layer, history, state):
        yield "这是"
        yield "流式问题"


def _rubric() -> Rubric:
    return Rubric(
        version="v1",
        note=None,
        status="active",
        anchors={
            dimension: {score: f"{dimension}-{score}" for score in range(1, 6)}
            for dimension in DIMENSIONS
        },
    )


def _start(port: FakePort, *, strength: str = "standard"):
    return start(
        mode="resume_job",
        strength=strength,
        port=port,
        resume={"name": "后端版", "parsed": {"skills": ["Go"]}},
        job={"title": "后端工程师", "jd_parsed": {"keywords": ["Go"]}},
        rubric=_rubric(),
    )


def test_start_builds_four_points_and_the_first_question() -> None:
    port = FakePort(questions=["先讲讲你最近做的项目"])

    result = _start(port)

    assert result.question == "先讲讲你最近做的项目"
    assert result.state.status == "ongoing"
    assert result.state.rounds_used == 0
    assert len(result.state.points) == 4
    assert [point.target_layers for point in result.state.points] == [3, 3, 3, 3]
    assert result.state.current_point_idx == 0
    assert result.state.points[0].label == "项目经历"


def test_start_can_defer_the_first_question_to_the_streaming_room() -> None:
    port = FakePort(questions=["不该在这里被问到"])

    result = start(
        mode="resume_job",
        strength="standard",
        port=port,
        resume={"name": "后端版"},
        job={"title": "后端工程师"},
        rubric=_rubric(),
        defer_question=True,
    )

    assert result.question == ""
    assert result.state.current_question is None
    assert result.state.current_point_idx == 0
    assert len(result.state.points) == 4
    assert port.ask_calls == []
    # 流式出题时再问第一题。
    chunks = list(ask_stream(result.state, port=port))
    assert "".join(chunks)


def test_quick_mode_caps_each_point_at_one_layer() -> None:
    result = _start(FakePort(), strength="quick")

    assert [point.target_layers for point in result.state.points] == [1, 1, 1, 1]
    assert result.state.round_budget == 6
    assert result.state.min_rounds == 6


def test_answered_turn_with_evidence_resolves_the_point_and_moves_on() -> None:
    port = FakePort(
        evaluations=[TurnEvaluation(score=4, evidence=("我负责了订单拆分",))],
    )
    state = _start(port).state

    result = respond(
        state,
        "我负责把订单链路拆成事件驱动，QPS 提升三倍。",
        port=port,
        rubric=_rubric(),
    )

    assert result.turn.quality == "answered"
    assert result.turn.score == 4
    assert result.turn.evidence == ("我负责了订单拆分",)
    assert result.turn.insufficient is False
    assert result.state.rounds_used == 1
    assert result.state.points[0].layers_used == 1
    assert result.state.points[0].evidence_state == "resolved"
    assert result.state.current_point_idx == 1
    assert result.next_question


def test_score_without_evidence_becomes_insufficient_and_does_not_resolve() -> None:
    port = FakePort(evaluations=[TurnEvaluation(score=5, evidence=())])
    state = _start(port).state

    result = respond(
        state,
        "我做了很多优化，具体记不清了但是效果很好。",
        port=port,
        rubric=_rubric(),
    )

    assert result.turn.score is None
    assert result.turn.insufficient is True
    assert result.state.points[0].evidence_state == "pending"
    assert result.state.current_point_idx == 0  # 同一考核点继续追问


def test_unknown_or_off_topic_answer_moves_on_instead_of_hard_following_up() -> None:
    port = FakePort(
        evaluations=[TurnEvaluation(quality="off_topic", score=4, evidence=("跑题的原话",))]
    )
    state = _start(port).state

    result = respond(
        state,
        "这个问题我没准备过，随便说点别的吧。",
        port=port,
        rubric=_rubric(),
    )

    assert result.turn.quality == "off_topic"
    assert result.turn.insufficient is True
    assert result.turn.score is None
    assert result.state.current_point_idx == 1


def test_a_point_stops_at_three_layers_then_moves_to_the_next_one() -> None:
    insufficient = TurnEvaluation(score=None, insufficient=True)
    port = FakePort(evaluations=[insufficient, insufficient, insufficient])
    state = _start(port).state
    answer = "这段回答足够长，但确实没有给出可引用的具体证据。"

    state = respond(state, answer, port=port, rubric=_rubric()).state
    assert state.points[0].layers_used == 1
    assert state.current_point_idx == 0

    state = respond(state, answer, port=port, rubric=_rubric()).state
    assert state.points[0].layers_used == 2
    assert state.current_point_idx == 0

    state = respond(state, answer, port=port, rubric=_rubric()).state
    assert state.points[0].layers_used == 3
    assert state.current_point_idx == 1


def test_too_short_answer_does_not_count_a_round_and_stays_on_the_same_question() -> None:
    port = FakePort(questions=["先讲讲你最近做的项目"])
    started = _start(port)
    state = started.state

    result = respond(state, "不知道", port=port, rubric=_rubric())

    assert result.turn.quality == "too_short"
    assert result.turn.insufficient is False
    assert result.state.rounds_used == 0
    assert result.state.points[0].layers_used == 0
    assert result.state.current_point_idx == 0
    assert result.state.current_question == started.question
    assert result.next_question == started.question
    assert len(port.eval_calls) == 0
    assert len(port.ask_calls) == 1


def test_six_answered_rounds_finish_a_quick_session() -> None:
    port = FakePort()
    state = _start(port, strength="quick").state
    answer = "这是一个足够长的回答，包含具体做法和结果。"

    for _ in range(4):
        result = respond(state, answer, port=port, rubric=_rubric())
        state = result.state
    assert state.rounds_used == 4
    assert state.status == "ongoing"

    for _ in range(2):
        result = respond(state, answer, port=port, rubric=_rubric())
        state = result.state

    assert state.rounds_used == 6
    assert state.status == "finished"
    assert state.current_question is None
    # 收尾轮仍然评表达结构，不能整段空着。
    assert state.turns[-1].structure_score == 3


def test_standard_session_uses_closing_rounds_until_the_minimum() -> None:
    port = FakePort()
    state = _start(port).state
    answer = "这是一个足够长的回答，包含具体做法和结果。"

    for _ in range(4):
        state = respond(state, answer, port=port, rubric=_rubric()).state
    assert state.rounds_used == 4
    assert all(point.resolved for point in state.points)
    assert state.status == "ongoing"
    assert state.current_point_idx is None  # 进入收尾轮

    for _ in range(4):
        state = respond(state, answer, port=port, rubric=_rubric()).state

    assert state.rounds_used == 8
    assert state.status == "finished"


def test_finish_below_the_minimum_is_rejected_with_the_remaining_count() -> None:
    port = FakePort()
    state = _start(port).state

    with pytest.raises(RoundsBelowMinimum) as excinfo:
        finish(state)

    assert excinfo.value.extra["remaining_rounds"] == 8


def test_finish_at_the_minimum_closes_the_session() -> None:
    from dataclasses import replace

    port = FakePort()
    state = _start(port).state
    answer = "这是一个足够长的回答，包含具体做法和结果。"
    for _ in range(4):
        state = respond(state, answer, port=port, rubric=_rubric()).state

    # 走到下限后引擎会自动收尾；这里单独验证 finish 在恰好达标时放行。
    finished = finish(replace(state, rounds_used=state.min_rounds))

    assert finished.status == "finished"
    assert finished.incomplete is False


def test_idle_timeout_finishes_an_ongoing_session_only_after_the_minimum() -> None:
    port = FakePort()
    state = _start(port).state
    answer = "这是一个足够长的回答，包含具体做法和结果。"
    for _ in range(4):
        state = respond(state, answer, port=port, rubric=_rubric()).state

    paused = apply_idle_timeout(state, idle=timedelta(minutes=11))
    assert paused.status == "ongoing"

    state = respond(state, answer, port=port, rubric=_rubric()).state
    state = respond(state, answer, port=port, rubric=_rubric()).state
    state = respond(state, answer, port=port, rubric=_rubric()).state
    state = respond(state, answer, port=port, rubric=_rubric()).state
    assert state.status == "finished"

    # 已经结束的会话再超时也不会变
    assert apply_idle_timeout(state, idle=timedelta(hours=1)) == state


def test_answering_after_finish_is_rejected() -> None:
    port = FakePort()
    state = _start(port, strength="quick").state
    answer = "这是一个足够长的回答，包含具体做法和结果。"
    for _ in range(6):
        state = respond(state, answer, port=port, rubric=_rubric()).state

    with pytest.raises(SessionNotOngoing):
        respond(state, answer, port=port, rubric=_rubric())


def test_out_of_range_scores_are_ignored() -> None:
    port = FakePort(evaluations=[TurnEvaluation(score=9, evidence=("引用",))])
    state = _start(port).state

    result = respond(
        state,
        "这是一个足够长的回答，包含具体做法和结果。",
        port=port,
        rubric=_rubric(),
    )

    assert result.turn.score is None
    assert result.turn.insufficient is True


def test_answer_shorter_than_ten_chars_is_too_short() -> None:
    port = FakePort()
    state = _start(port).state
    short = "字" * (MIN_ANSWER_CHARS - 1)

    result = respond(state, short, port=port, rubric=_rubric())

    assert result.turn.quality == "too_short"


def test_skip_records_insufficient_and_counts_a_round_without_scoring() -> None:
    port = FakePort()
    state = _start(port).state

    result = respond(state, "", port=port, rubric=_rubric(), skip=True)

    assert result.turn.quality == "skipped"
    assert result.turn.insufficient is True
    assert result.turn.score is None
    assert result.state.rounds_used == 1
    assert result.state.points[0].layers_used == 1
    assert result.state.points[0].evidence_state == "pending"
    assert result.state.current_point_idx == 1
    assert port.eval_calls == []
    assert result.next_question


def test_defer_question_leaves_the_next_question_to_the_streaming_caller() -> None:
    port = FakePort()
    state = _start(port).state
    asked_before = len(port.ask_calls)

    result = respond(
        state,
        "这是一个足够长的回答，包含具体做法和结果。",
        port=port,
        rubric=_rubric(),
        defer_question=True,
    )

    assert result.next_question is None
    assert result.state.current_question is None
    assert result.state.status == "ongoing"
    assert len(port.ask_calls) == asked_before
    # 下一题的上下文仍可从状态里读出来，交给流式出题。
    point, layer = question_cursor(result.state)
    assert point is not None
    assert (point.idx, layer) == (1, 1)


def test_ask_stream_prefers_the_port_streaming_method() -> None:
    port = FakePort()
    state = _start(port).state

    chunks = list(ask_stream(state, port=port))

    assert chunks == ["这是", "流式问题"]


def test_hint_returns_direction_and_requires_a_current_question() -> None:
    port = FakePort()
    state = _start(port).state

    assert hint(state, port=port) == "可以从取舍和指标这两个方向想想。"

    with pytest.raises(InterviewRuleError):
        hint(replace(state, current_question=None), port=port)
