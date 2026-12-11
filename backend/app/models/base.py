from datetime import UTC, datetime
from uuid import uuid4


def new_id() -> str:
    """所有业务表用字符串主键：换库、导出 JSON、上报日志都不需要再做类型转换。"""
    return str(uuid4())


def utcnow() -> datetime:
    """统一用朴素 UTC 入库；SQLite 里是 TEXT，带时区会污染字符串排序。"""
    return datetime.now(UTC).replace(tzinfo=None)
