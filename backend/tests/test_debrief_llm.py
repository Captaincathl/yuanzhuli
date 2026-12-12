"""复盘叙述端口：只验证 prompt 出入与 JSON 形状，算分规则在 `debrief.py` 里测。"""

import json
from datetime import UTC, datetime

import pytest

from app.models import AssessmentPoint, InterviewSession, Turn
from app.services import debrief, llm
from app.services.debrief_llm import DebriefLLMPort


def _report() -> debrief.Report:
    session = InterviewSession(
        id="s-1",
        mode="resume_job",
        status="finished",
        round_budget=12,
        min_rounds=8,
        rounds_used=1,
        scoring_version="v1",
        incomplete=0,
    )
    point = AssessmentPoint(
        id="p-0",
        session_id="s-1",
        idx=0,
        label="订单改造",
        dimension="project_depth",
        target_layers=3,
        layers_used=1,
        evidence_state="resolved",
    )
    turn = Turn(
        id="t-1",
        session_id="s-1",
        point_id="p-0",
        idx=1,
        question="订单系统怎么改的？",
        answer="我的手机是 13800138000，我把订单链路拆成事件驱动。",
        quality="answered",
        dimension="project_depth",
        score=4,
        structure_score=3,
        evidence=["我把订单链路拆成事件驱动"],
        insufficient=0,
        hint_used=0,
    )
    return debrief.build_report(
        session=session,
        points=(point,),
        turns=(turn,),
        generated_at=datetime(2026, 1, 2, tzinfo=UTC),
    )


class FakeTransport:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.calls: list[dict[str, object]] = []

    def chat(self, *, model, messages, temperature, timeout, json_mode):
        self.calls.append(
            {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "timeout": timeout,
                "json_mode": json_mode,
            }
        )
        return self.reply, 10, 5


def test_narrative_is_masked_before_it_leaves(monkeypatch) -> None:
    reply = json.dumps(
        {
            "dimensions": {"project_depth": "取舍讲得清楚，结果还能再落到口径。"},
            "turns": [{"idx": 1, "comment": "先说结论，再给依据，顺序是对的。"}],
            "actions": ["把结果指标补上口径", "重答信息不足的轮次", "复述一遍最强的项目"],
        },
        ensure_ascii=False,
    )
    fake = FakeTransport(reply)
    monkeypatch.setattr(llm, "_transport", fake)

    narrative = DebriefLLMPort().narrate(report=_report(), job_title="后端工程师")

    sent = str(fake.calls[0]["messages"][-1]["content"])
    assert "13800138000" not in sent
    assert "[手机_1]" in sent
    assert narrative.conclusions["project_depth"] == "取舍讲得清楚，结果还能再落到口径。"
    assert narrative.comments[1] == "先说结论，再给依据，顺序是对的。"
    assert narrative.actions == ("把结果指标补上口径", "重答信息不足的轮次", "复述一遍最强的项目")


def test_unusable_json_becomes_retryable_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(llm, "_transport", FakeTransport("不是 JSON"))

    with pytest.raises(llm.LLMUnavailable):
        DebriefLLMPort().narrate(report=_report(), job_title="")
