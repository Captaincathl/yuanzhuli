"""模型返回 JSON 的容错读取。

供应商偶尔会裹一层 Markdown 围栏，或者在 JSON 前后多写一句解释。只接受一个 JSON
对象；数组或标量一律视为失败，由调用方降级成空白草稿。
"""

from __future__ import annotations

import json
from typing import Any


def load_json_object(text: str) -> dict[str, Any]:
    cleaned = _strip_fence(text.strip())
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        value = json.loads(cleaned[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("模型返回的不是 JSON 对象")
    return value


def _strip_fence(text: str) -> str:
    if not text.startswith("```"):
        return text
    lines = text.splitlines()[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines).strip()
