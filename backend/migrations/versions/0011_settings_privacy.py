"""设置与隐私：公司名脱敏开关 + 删号后的邮箱指纹（DDL 见 docs/DOMAIN-MODEL.md）。

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-12 11:20:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 开关放在 users 上：它随用户生灭，删号时自然一起消失，不必再建一张表。
    op.add_column(
        "users",
        sa.Column("mask_company_names", sa.Integer(), nullable=False, server_default="1"),
    )
    # 删号不可逆，但登录入口需要知道「这个邮箱注销过」。只留 HMAC 指纹，不留邮箱明文。
    op.create_table(
        "deleted_accounts",
        sa.Column("email_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "deleted_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.text("(datetime('now'))"),
        ),
        sa.PrimaryKeyConstraint("email_hash"),
    )


def downgrade() -> None:
    op.drop_table("deleted_accounts")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("mask_company_names")
