"""发信端口。开发环境只写服务端日志，不接外部邮件服务也能把登录跑通。

真实 SMTP/API 适配器等有发信域名后再补，端口形状不变：业务侧只认
`EmailSender.send_login_code`，换实现不动认证逻辑。
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Protocol

from ..config import settings

logger = logging.getLogger("app.email")


class EmailSender(Protocol):
    def send_login_code(self, *, to: str, code: str, ttl_minutes: int) -> None: ...


class LogEmailSender:
    """开发适配器：验证码只出现在服务端日志里，不落盘、不外发。"""

    def send_login_code(self, *, to: str, code: str, ttl_minutes: int) -> None:
        logger.info(
            "[dev-mail] 登录验证码 to=%s code=%s 有效期=%s 分钟（仅开发环境，未真实发信）",
            to,
            code,
            ttl_minutes,
        )


@lru_cache
def get_email_sender() -> EmailSender:
    backend = settings.email_backend.strip().lower()
    if backend == "log":
        return LogEmailSender()
    raise RuntimeError(f"未知的邮件适配器 email_backend={settings.email_backend!r}；当前只实现 log")
