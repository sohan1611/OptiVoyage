"""Persist seasonal comparisons and resumable operations state as portable JSON."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add comparison reports and saved operations ledgers."""
    op.create_table(
        "backtests",
        sa.Column("backtest_id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    op.create_index("ix_backtests_created_at", "backtests", ["created_at"])
    op.create_table(
        "sim_sessions",
        sa.Column("session_id", sa.String(36), primary_key=True),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.plan_id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    """Remove operations ledgers and seasonal reports."""
    op.drop_table("sim_sessions")
    op.drop_index("ix_backtests_created_at", table_name="backtests")
    op.drop_table("backtests")
