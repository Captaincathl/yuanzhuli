"""简历档案增加 secrets_enc：parsed 只留占位符，真实敏感值加密存放。

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11 22:10:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "resume_profiles",
        sa.Column("secrets_enc", sa.LargeBinary(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("resume_profiles", "secrets_enc")
