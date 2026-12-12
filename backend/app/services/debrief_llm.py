"""复盘叙述的生产端口：把已经算好的分数与证据交给模型，只换回人话。

分数、均分、覆盖表与证据引用都不经过模型；这里只生成三类文本：每维一句结论、逐题
点评、3 条改进动作。所有用户内容都走 `llm.complete` 的脱敏与回填。
"""

from __future__ import annotations

import json
from typing import Any

from . import debrief, llm
from .llm_json import load_json_object

_SYSTEM = """你是模拟面试的复盘编辑，负责把已经算好的分数和证据写成候选人能读的结论。
规则：
1. 只输出 JSON：
   {"dimensions":{"project_depth":"一句结论","technical":"","communication":""},
    "turns":[{"idx":1,"comment":"一句点评"}],
    "actions":["","",""]}。
2. 只依据给出的问答、分数与证据，不编造候选人没说过的事实，不引用外部知识。
3. 维度结论要说明这个分数意味着什么；信息不足的维度写「这一维度本场没有取到证据，不计分」。
4. 逐题点评 1–2 句，说清好在哪、差在哪；id 必须用给出的轮次编号。
5. actions 正好 3 条，是下一场之前能执行的动作，每条不超过 40 字，不要空泛的「多练习」。
6. 候选人的姓名、公司、学校、联系方式都用占位符表示，原样保留（如 [姓名_1]、[公司_1]）。"""


class DebriefLLMPort:
    def __init__(self, *, mask_companies: bool = True) -> None:
        # 复盘叙述也是一次外发请求，公司名开关与出题/评分共用同一个偏好（ADR-0009）。
        self._mask_companies = mask_companies

    def narrate(
        self, *, report: debrief.Report, job_title: str
    ) -> debrief.Narrative:
        reply = llm.complete(
            purpose="debrief",
            messages=[
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": _brief(report, job_title)},
            ],
            json_mode=True,
            temperature=0.3,
            mask_companies=self._mask_companies,
        )
        data = _load(reply.text)
        return debrief.Narrative(
            conclusions=_conclusions(data.get("dimensions")),
            comments=_comments(data.get("turns")),
            actions=_actions(data.get("actions")),
        )


def _brief(report: debrief.Report, job_title: str) -> str:
    return json.dumps(
        {
            "job": job_title,
            "dimensions": [
                {
                    "dimension": item.dimension,
                    "label": item.label,
                    "score": item.score,
                    "turn_count": item.turn_count,
                    "insufficient": item.insufficient,
                }
                for item in report.dimensions
            ],
            "turns": [
                {
                    "idx": turn.idx,
                    "question": turn.question,
                    "answer": turn.answer,
                    "quality": turn.quality,
                    "dimension": turn.dimension,
                    "score": turn.score,
                    "structure_score": turn.structure_score,
                    "evidence": list(turn.evidence),
                    "insufficient": turn.insufficient,
                }
                for turn in report.turns
            ],
            "insufficient_turns": [
                {"turn_idx": item.turn_idx, "reason": item.reason}
                for item in report.insufficient_turns
            ],
        },
        ensure_ascii=False,
    )


def _load(text: str) -> dict[str, Any]:
    try:
        return load_json_object(text)
    except ValueError as exc:
        raise llm.LLMUnavailable("模型返回的复盘内容无法识别，请重试") from exc


def _conclusions(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(value).strip() for key, value in raw.items() if str(value).strip()}


def _comments(raw: object) -> dict[int, str]:
    if not isinstance(raw, list):
        return {}
    comments: dict[int, str] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        idx = item.get("idx")
        comment = item.get("comment")
        if isinstance(idx, int) and isinstance(comment, str) and comment.strip():
            comments[idx] = comment.strip()
    return comments


def _actions(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(
        str(item).strip() for item in raw if isinstance(item, str) and item.strip()
    )
