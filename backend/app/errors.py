"""业务错误的共同形状：HTTP 状态码 + 机器可读 code + 一句人话。

认证、档案等模块各自继承它；API 层只注册一个处理器，前端只认 `code`。
"""

from __future__ import annotations


class AppError(Exception):
    status_code: int = 400
    code: str = "error"

    def __init__(self, message: str, *, extra: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.extra: dict[str, object] = extra or {}
