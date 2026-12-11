"""档案类资源（简历 / 岗位）共享的上限判定。

上限必须和写入放在同一条 SQL 里才算数：先 COUNT 再 INSERT，两个并发请求都会
读到「还剩一个名额」。`active_count_subquery` 就是塞进 `INSERT … SELECT … WHERE`
里的那个计数子查询，写锁保证判定与写入之间没有窗口。
"""

from __future__ import annotations

from sqlalchemy import func, select


def active_count_subquery(model: type, user_id: str):
    """某用户未软删除的档案数，作为可嵌入其它语句的标量子查询。"""
    return (
        select(func.count())
        .select_from(model)
        .where(model.user_id == user_id, model.deleted_at.is_(None))
        .scalar_subquery()
    )
