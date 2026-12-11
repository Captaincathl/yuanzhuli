"""测试用内存 SQLite：每条用例一张干净的表，绝不碰 data/app.db。

内存库必须用 StaticPool，否则每个连接一个独立的库，建的表在下一个连接里就没了。
外键 PRAGMA 是逐连接的，所以要挂到每个新连接上——和 db.py 对生产库做的事一致。
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  导入即把所有表注册进 Base.metadata
from app.db import Base


@pytest.fixture
def db() -> Iterator[Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_foreign_keys(dbapi_connection, _record) -> None:
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()
