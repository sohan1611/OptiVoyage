"""Create durable plan headers, ordered lines and transactional audit records."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create the initial portable persistence schema."""
    op.create_table(
        "plans",
        sa.Column("plan_id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("method", sa.String(40), nullable=False),
        sa.Column("budget", sa.Float(), nullable=False),
        sa.Column("spend", sa.Float(), nullable=False),
        sa.Column("expected_profit", sa.Float(), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("allocation", sa.JSON(), nullable=False),
    )
    op.create_table(
        "plan_lines",
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.plan_id"), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("line", sa.JSON(), nullable=False),
    )
    op.create_index("ix_plan_lines_plan_id", "plan_lines", ["plan_id"])
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("action", sa.String(80), nullable=False),
        sa.Column("entity", sa.String(80), nullable=False),
        sa.Column("entity_id", sa.String(36), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    """Remove the initial schema in dependency order."""
    op.drop_table("audit_log")
    op.drop_index("ix_plan_lines_plan_id", table_name="plan_lines")
    op.drop_table("plan_lines")
    op.drop_table("plans")
