"""记录结构化内容来自哪一版原文，避免“新原文 + 旧草稿”被误判为缓存。

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11 22:35:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "resume_profiles",
        sa.Column("parsed_text_hash", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("resume_profiles", "parsed_text_hash")
