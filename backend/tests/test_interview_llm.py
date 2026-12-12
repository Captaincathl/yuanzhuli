"""面试端口的测试：只验证 prompt 出入与 JSON 形状，规则在引擎里测。"""

import json

import pytest

from app.services import interview_engine as engine
from app.services import llm
from app.services.interview_llm import InterviewLLMPort
from app.services.rubric import DIMENSIONS, Rubric

from .conftest import FakeChatTransport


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


def _point() -> engine.PointState:
    return engine.PointState(idx=0, label="订单系统", dimension="project_depth", target_layers=3)


def _plan_reply() -> str:
    return json.dumps(
        {
            "points": [
                {"label": "订单系统", "dimension": "project_depth", "target_layers": 3},
                {"label": "Go 并发", "dimension": "technical", "target_layers": 3},
                {"label": "跨团队协作", "dimension": "communication", "target_layers": 3},
                {"label": "系统设计", "dimension": "technical", "target_layers": 3},
            ]
        },
        ensure_ascii=False,
    )


def test_plan_masks_the_archive_context_before_it_leaves(monkeypatch) -> None:
    fake = FakeChatTransport(reply=_plan_reply())
    monkeypatch.setattr(llm, "_transport", fake)

    plans = InterviewLLMPort().plan(
        mode="resume_job",
        strength="standard",
        resume={"parsed": {"basics": {"name": "张三", "phone": "13800138000"}}},
        job={"company": "北京字节跳动科技有限公司", "title": "后端工程师"},
        rubric=_rubric(),
    )

    sent = fake.calls[0]["messages"][-1]["content"]
    assert "张三" not in sent
    assert "13800138000" not in sent
    assert "字节跳动" not in sent
    assert "[姓名_1]" in sent
    assert "[公司_1]" in sent
    assert len(plans) == 4
    assert plans[0].label == "订单系统"


def test_ask_returns_the_model_question(monkeypatch) -> None:
    monkeypatch.setattr(
        llm,
        "_transport",
        FakeChatTransport(reply="先讲讲你在订单系统里做的取舍？"),
    )

    question = InterviewLLMPort().ask(
        point=_point(),
        layer=1,
        history=(),
        state=engine.SessionState(
            mode="resume_job",
            strength="standard",
            round_budget=12,
            min_rounds=8,
            rounds_used=0,
            status="ongoing",
            points=(_point(),),
            turns=(),
            current_point_idx=0,
            current_question=None,
        ),
    )

    assert question == "先讲讲你在订单系统里做的取舍？"


def test_evaluate_parses_score_and_evidence(monkeypatch) -> None:
    reply = json.dumps(
        {
            "quality": "answered",
            "score": 4,
            "structure_score": 3,
            "evidence": ["我们最后选择了事件驱动"],
            "insufficient": False,
        },
        ensure_ascii=False,
    )
    fake = FakeChatTransport(reply=reply)
    monkeypatch.setattr(llm, "_transport", fake)

    evaluation = InterviewLLMPort().evaluate(
        point=_point(),
        question="你怎么拆的？",
        answer="我们最后选择了事件驱动，因为写放大更可控。",
        rubric=_rubric(),
    )

    assert evaluation.score == 4
    assert evaluation.structure_score == 3
    assert evaluation.evidence == ("我们最后选择了事件驱动",)
    sent = fake.calls[0]["messages"][-1]["content"]
    assert "project_depth-4" in sent
    assert "communication-3" in sent


def test_unusable_json_becomes_retryable_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(llm, "_transport", FakeChatTransport(reply="不是 JSON"))

    with pytest.raises(llm.LLMUnavailable):
        InterviewLLMPort().plan(
            mode="resume_job",
            strength="standard",
            resume={},
            job={},
            rubric=_rubric(),
        )


def _state(point: engine.PointState) -> engine.SessionState:
    return engine.SessionState(
        mode="resume_job",
        strength="standard",
        round_budget=12,
        min_rounds=8,
        rounds_used=0,
        status="ongoing",
        points=(point,),
        turns=(),
        current_point_idx=0,
        current_question="讲讲你的订单系统。",
    )


def test_ask_stream_yields_the_same_question_in_pieces(monkeypatch) -> None:
    monkeypatch.setattr(
        llm,
        "_transport",
        FakeChatTransport(reply="先讲讲你在订单系统里做的取舍？"),
    )
    point = _point()

    # 走引擎的 cursor，确保传给端口的是考核点对象而不是下标。
    chunks = list(engine.ask_stream(_state(point), port=InterviewLLMPort()))

    assert "".join(chunks) == "先讲讲你在订单系统里做的取舍？"
    assert len(chunks) > 1


def test_hint_prompt_asks_for_direction_and_returns_the_model_line(monkeypatch) -> None:
    fake = FakeChatTransport(reply="可以从取舍和可观测性两个方向展开。")
    monkeypatch.setattr(llm, "_transport", fake)

    text = InterviewLLMPort().hint(
        point=_point(),
        question="讲讲 [姓名_1] 在订单系统里的取舍。",
        layer=1,
    )

    assert text == "可以从取舍和可观测性两个方向展开。"
    system = fake.calls[0]["messages"][0]["content"]
    assert "不要" in system and "答案" in system
