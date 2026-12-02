"""Add Google identities and support accounts without a local password."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Add an optional unique Google subject on SQLite and PostgreSQL."""
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("google_sub", sa.String(255), nullable=True))
        batch.create_unique_constraint("uq_users_google_sub", ["google_sub"])
        batch.alter_column("password_hash", existing_type=sa.String(255), nullable=True)


def downgrade() -> None:
    """Remove Google sign-in after each account has a local password."""
    missing_password = op.get_bind().scalar(
        sa.text("SELECT 1 FROM users WHERE password_hash IS NULL LIMIT 1")
    )
    if missing_password:
        raise RuntimeError("Set passwords for Google-only accounts before downgrading.")
    with op.batch_alter_table("users") as batch:
        batch.alter_column("password_hash", existing_type=sa.String(255), nullable=False)
        batch.drop_constraint("uq_users_google_sub", type_="unique")
        batch.drop_column("google_sub")
