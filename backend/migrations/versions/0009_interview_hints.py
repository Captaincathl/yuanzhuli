"""面试间：提示落库与「跳过」轮次。

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12 11:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "interview_sessions",
        sa.Column("current_hint", sa.Text(), nullable=True),
    )
    op.add_column(
        "interview_sessions",
        sa.Column("hint_used", sa.Integer(), nullable=False, server_default="0"),
    )
    # SQLite 改 CHECK 只能重建表；batch 模式会把索引与其余约束一起带过去。
    with op.batch_alter_table("turns", recreate="always") as batch:
        batch.drop_constraint("ck_turn_quality", type_="check")
        batch.create_check_constraint(
            "ck_turn_quality",
            "quality IS NULL OR quality IN "
            "('answered','too_short','unknown','off_topic','skipped')",
        )


def downgrade() -> None:
    with op.batch_alter_table("turns", recreate="always") as batch:
        batch.drop_constraint("ck_turn_quality", type_="check")
        batch.create_check_constraint(
            "ck_turn_quality",
            "quality IS NULL OR quality IN "
            "('answered','too_short','unknown','off_topic')",
        )
    op.drop_column("interview_sessions", "hint_used")
    op.drop_column("interview_sessions", "current_hint")
