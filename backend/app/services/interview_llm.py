"""面试引擎的生产端口：把出题与判质评分接到唯一模型网关。

这里只负责 prompt 与 JSON 形状，业务规则（4 个点、3 层、有分必有据）仍在
`interview_engine.py`。所有用户内容都经过 `llm.complete` 的脱敏与回填。
"""

from __future__ import annotations

import json
from typing import Any

from . import interview_engine as engine
from . import llm
from .llm_json import load_json_object
from .rubric import DIMENSION_LABELS, Rubric

_PLAN_SYSTEM = """你是模拟面试的出题人。根据岗位 JD 与候选人简历，提炼 4 个考核点。
规则：
1. 只输出 JSON：
   {"points":[{"label":"","dimension":"project_depth|technical|communication","target_layers":1}]}。
2. 正好 4 个点，标题短而具体（如「订单系统的取舍」），不要写成宽泛的「技术能力」。
3. 维度只能是 project_depth / technical / communication；优先覆盖岗位最核心的要求。
4. target_layers 取 1–3；标准场给 3，快速场给 1。
5. 占位符（[姓名_1]、[公司_1] 等）原样保留，不要猜测真实值。"""

_ASK_SYSTEM = """你是技术面试官。一次只问一个问题，口语化、具体、可回答，不要给提示或答案，
不要重复候选人已经说过的内容。问题控制在 60 字以内。"""

_HINT_SYSTEM = """你是面试官的助手，只给方向，不给答案。
规则：
1. 不直接说出答案、不列技术方案、不替候选人编造项目事实。
2. 用一句提示指向可以展开的维度（如取舍、指标、边界、复盘），不超过 60 字。
3. 不要复述问题，也不要评价候选人。"""

_EVALUATE_SYSTEM = """你是严格的技术面试评分员。根据评分锚点评价候选人的回答。
规则：
1. 只输出 JSON：{"quality":"answered|unknown|off_topic","score":1-5|null,
   "structure_score":1-5|null,"evidence":["候选人原话"],"insufficient":false}。
2. 必须引用候选人回答里的原话作为 evidence；复述或改写不算证据。
3. 取不到可引用证据时，score 必须为 null、insufficient 为 true，不要给中间分。
4. score 只评该考核点所属维度；structure_score 评表达结构。
5. 回答与问题无关时 quality=off_topic；无法判断时 quality=unknown。
6. 不引用任何外部知识，不要编造候选人没说过的话。"""

_CLOSING_SYSTEM = """你在给面试的收尾轮评表达结构，不评技术维度。
只输出 JSON：{"structure_score":1-5|null,"evidence":["候选人原话"]}。
必须引用原话；取不到就返回 null 和空数组。"""


class InterviewLLMPort:
    def __init__(self, *, mask_companies: bool = True) -> None:
        # 用户关掉「隐藏公司名」后，出题与评分请求也要跟着改，不能只改设置页的预览。
        self._mask_companies = mask_companies

    def plan(
        self,
        *,
        mode: str,
        strength: str,
        resume: dict[str, object] | None,
        job: dict[str, object],
        rubric: Rubric,
    ) -> tuple[engine.PointPlan, ...]:
        reply = llm.complete(
            purpose="question",
            messages=plan_messages(
                mode=mode, strength=strength, resume=resume, job=job, rubric=rubric
            ),
            json_mode=True,
            temperature=0.3,
            mask_companies=self._mask_companies,
        )
        data = _load(reply.text)
        points = data.get("points")
        if not isinstance(points, list) or len(points) != engine.POINT_COUNT:
            raise engine.InvalidPlan("模型没有给出 4 个考核点")
        plans: list[engine.PointPlan] = []
        for item in points:
            if not isinstance(item, dict):
                raise engine.InvalidPlan("考核点格式不对")
            plans.append(
                engine.PointPlan(
                    label=str(item.get("label", "")),
                    dimension=str(item.get("dimension", "")),
                    target_layers=_int(item.get("target_layers"), 3),
                )
            )
        return tuple(plans)

    def ask(
        self,
        *,
        point: engine.PointState | None,
        layer: int,
        history: tuple[engine.TurnState, ...],
        state: engine.SessionState,
    ) -> str:
        messages = _ask_messages(point=point, layer=layer, history=history, state=state)
        reply = llm.complete(
            purpose="followup" if history else "question",
            messages=messages,
            temperature=0.5,
            mask_companies=self._mask_companies,
        )
        return reply.text.strip()

    def ask_stream(
        self,
        *,
        point: engine.PointState | None,
        layer: int,
        history: tuple[engine.TurnState, ...],
        state: engine.SessionState,
    ):
        messages = _ask_messages(point=point, layer=layer, history=history, state=state)
        return llm.stream(
            purpose="followup" if history else "question",
            messages=messages,
            temperature=0.5,
            mask_companies=self._mask_companies,
        )

    def hint(
        self,
        *,
        point: engine.PointState | None,
        question: str,
        layer: int,
    ) -> str:
        target = f"考核点：{point.label}（{point.dimension}）" if point else "收尾轮"
        reply = llm.complete(
            purpose="hint",
            messages=[
                {"role": "system", "content": _HINT_SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(
                        {"task": target, "layer": layer, "question": question},
                        ensure_ascii=False,
                    ),
                },
            ],
            temperature=0.4,
            mask_companies=self._mask_companies,
        )
        return reply.text.strip()

    def evaluate(
        self,
        *,
        point: engine.PointState,
        question: str,
        answer: str,
        rubric: Rubric,
    ) -> engine.TurnEvaluation:
        anchors = {
            str(score): text
            for score, text in sorted(rubric.anchors[point.dimension].items())
        }
        structure_anchors = {
            str(score): text
            for score, text in sorted(rubric.anchors["communication"].items())
        }
        reply = llm.complete(
            purpose="scoring",
            messages=[
                {"role": "system", "content": _EVALUATE_SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "dimension": point.dimension,
                            "anchors": anchors,
                            "structure_anchors": structure_anchors,
                            "question": question,
                            "answer": answer,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            json_mode=True,
            temperature=0.1,
            mask_companies=self._mask_companies,
        )
        data = _load(reply.text)
        evidence = data.get("evidence")
        return engine.TurnEvaluation(
            quality=str(data.get("quality", "unknown")),
            score=_score(data.get("score")),
            structure_score=_score(data.get("structure_score")),
            evidence=tuple(str(item) for item in evidence) if isinstance(evidence, list) else (),
            insufficient=bool(data.get("insufficient")),
        )

    def evaluate_closing(
        self,
        *,
        question: str,
        answer: str,
        rubric: Rubric,
    ) -> engine.TurnEvaluation:
        anchors = {
            str(score): text
            for score, text in sorted(rubric.anchors["communication"].items())
        }
        reply = llm.complete(
            purpose="scoring",
            messages=[
                {"role": "system", "content": _CLOSING_SYSTEM},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "structure_anchors": anchors,
                            "question": question,
                            "answer": answer,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            json_mode=True,
            temperature=0.1,
            mask_companies=self._mask_companies,
        )
        data = _load(reply.text)
        evidence = data.get("evidence")
        return engine.TurnEvaluation(
            quality="answered",
            structure_score=_score(data.get("structure_score")),
            evidence=tuple(str(item) for item in evidence) if isinstance(evidence, list) else (),
        )


def _ask_messages(
    *,
    point: engine.PointState | None,
    layer: int,
    history: tuple[engine.TurnState, ...],
    state: engine.SessionState,
) -> list[dict[str, str]]:
    if point is None:
        target = "本场考核点已经问完，进入收尾：请候选人补充一个他认为最值得说的点。"
    else:
        target = (
            f"考核点：{point.label}（{point.dimension}），第 {layer} 层追问。"
            f"这一层要换一个角度，不要重复上一层的问题。"
        )
    transcript = [
        {"question": turn.question, "answer": turn.answer, "quality": turn.quality}
        for turn in history[-6:]
    ]
    return [
        {"role": "system", "content": _ASK_SYSTEM},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "task": target,
                    "mode": state.mode,
                    "history": transcript,
                    "round": state.rounds_used + 1,
                },
                ensure_ascii=False,
            ),
        },
    ]


def plan_messages(
    *,
    mode: str,
    strength: str,
    resume: dict[str, object] | None,
    job: dict[str, object],
    rubric: Rubric,
) -> list[dict[str, str]]:
    """出题请求的真实消息形状：生产出题与设置页预览共用，避免两套 prompt 漂移。"""
    return [
        {"role": "system", "content": _PLAN_SYSTEM},
        {
            "role": "user",
            "content": (
                f"模式：{mode}；强度：{strength}\n"
                f"维度说明：{_dimension_text(rubric)}\n\n{_context_text(resume, job)}"
            ),
        },
    ]


def _load(text: str) -> dict[str, Any]:
    try:
        return load_json_object(text)
    except ValueError as exc:
        raise llm.LLMUnavailable("模型返回的内容无法识别，请重试") from exc


def _dimension_text(rubric: Rubric) -> str:
    return "；".join(
        f"{dimension}={DIMENSION_LABELS[dimension]}" for dimension in rubric.anchors
    )


def _context_text(resume: dict[str, object] | None, job: dict[str, object]) -> str:
    """把档案写成带标签的纯文本，而不是 JSON：姓名/公司/学校才能被网关按标签脱敏。"""
    lines: list[str] = []
    title = str(job.get("title") or "")
    company = str(job.get("company") or "")
    if title:
        lines.append(f"岗位：{title}")
    if company:
        lines.append(f"公司：{company}")

    jd = job.get("jd_parsed")
    if isinstance(jd, dict):
        for key, label in (("responsibilities", "职责"), ("requirements", "要求")):
            items = jd.get(key)
            if isinstance(items, list) and items:
                lines.append(f"{label}：" + "；".join(str(item) for item in items))
        keywords = jd.get("keywords")
        if isinstance(keywords, list) and keywords:
            lines.append("关键词：" + "、".join(str(item) for item in keywords))

    if not resume:
        return "\n".join(lines)

    parsed = resume.get("parsed")
    if isinstance(parsed, dict):
        basics = parsed.get("basics")
        if isinstance(basics, dict):
            for key, label in (
                ("name", "姓名"),
                ("title", "求职方向"),
                ("years", "工作年限"),
                ("location", "城市"),
                ("phone", "手机"),
                ("email", "邮箱"),
            ):
                value = basics.get(key)
                if value not in (None, ""):
                    lines.append(f"{label}：{value}")
        summary = parsed.get("summary")
        if summary:
            lines.append(f"自我介绍：{summary}")
        skills = parsed.get("skills")
        if isinstance(skills, list) and skills:
            lines.append("技能：" + "、".join(str(item) for item in skills))
        projects = parsed.get("projects")
        if isinstance(projects, list):
            for item in projects:
                if not isinstance(item, dict):
                    continue
                lines.append(
                    "项目："
                    + "；".join(
                        str(part)
                        for part in (
                            item.get("name"),
                            item.get("role"),
                            item.get("period"),
                            item.get("summary"),
                        )
                        if part
                    )
                )
        experience = parsed.get("experience")
        if isinstance(experience, list):
            for item in experience:
                if not isinstance(item, dict):
                    continue
                lines.append(
                    "工作经历："
                    + "；".join(
                        str(part)
                        for part in (
                            item.get("company"),
                            item.get("title"),
                            item.get("period"),
                            item.get("summary"),
                        )
                        if part
                    )
                )
        education = parsed.get("education")
        if isinstance(education, list):
            for item in education:
                if not isinstance(item, dict):
                    continue
                lines.append(
                    "教育："
                    + "；".join(
                        str(part)
                        for part in (
                            item.get("school"),
                            item.get("major"),
                            item.get("degree"),
                            item.get("period"),
                        )
                        if part
                    )
                )
    return "\n".join(lines)


def _score(value: object) -> int | None:
    return value if isinstance(value, int) and 1 <= value <= 5 else None


def _int(value: object, default: int) -> int:
    return value if isinstance(value, int) else default
