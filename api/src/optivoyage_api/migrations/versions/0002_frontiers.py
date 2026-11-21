"""Persist computed frontiers using portable JSON and timestamp columns."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add durable frontier resources."""
    op.create_table(
        "frontiers",
        sa.Column("frontier_id", sa.String(36), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    """Remove frontier resources."""
    op.drop_table("frontiers")
