"""导入即把所有表注册进 `Base.metadata`（create_all / Alembic autogenerate 依赖这一步）。"""

from .rubric import RubricAnchor, RubricVersion

__all__ = ["RubricAnchor", "RubricVersion"]
