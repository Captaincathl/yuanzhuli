"""模型包：导入即注册到 Base.metadata，Alembic 与环境共用同一份元数据。"""

from .auth import Identity, LoginCode, RefreshToken, User
from .base import new_id, utcnow
from .job import JobProfile
from .resume import ResumeProfile
from .rubric import RubricAnchor, RubricVersion

__all__ = [
    "Identity",
    "JobProfile",
    "LoginCode",
    "RefreshToken",
    "ResumeProfile",
    "RubricAnchor",
    "RubricVersion",
    "User",
    "new_id",
    "utcnow",
]
