"""Tenant ownership, procurement orders and an append-only, hash-chained audit log."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

OWNED = ("plans", "frontiers", "backtests", "sim_sessions", "audit_log")


def upgrade() -> None:
    """Add tenants, orders and audit chain columns; then forbid audit edits."""
    for table in OWNED:
        op.add_column(table, sa.Column("tenant_id", sa.String(64), nullable=True))
        op.create_index(f"ix_{table}_tenant_id", table, ["tenant_id"])
        # Existing rows predate identity; they belong to the demo tenant.
        op.execute(sa.text(f"UPDATE {table} SET tenant_id = 'demo'"))
    op.add_column("audit_log", sa.Column("actor", sa.String(120), nullable=True))
    op.add_column("audit_log", sa.Column("role", sa.String(20), nullable=True))
    op.add_column("audit_log", sa.Column("prev_hash", sa.String(64), nullable=True))
    op.add_column("audit_log", sa.Column("hash", sa.String(64), nullable=True))
    op.create_table(
        "orders",
        sa.Column("order_id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(64), nullable=False),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.plan_id"), nullable=False),
        sa.Column("supplier_id", sa.String(64), nullable=False),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.Column("created_by", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=True),
        sa.Column("request_hash", sa.String(64), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    op.create_index("ix_orders_plan_id", "orders", ["plan_id"])
    op.create_index("ix_orders_tenant_id", "orders", ["tenant_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE FUNCTION audit_log_append_only() RETURNS trigger AS $$ "
            "BEGIN RAISE EXCEPTION 'audit_log is append-only'; END; $$ LANGUAGE plpgsql"
        )
        op.execute(
            "CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit_log "
            "FOR EACH ROW EXECUTE FUNCTION audit_log_append_only()"
        )
    else:
        for event in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER audit_log_no_{event.lower()} BEFORE {event} ON audit_log "
                "BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END"
            )


def downgrade() -> None:
    """Remove orders, audit chain columns and tenant ownership."""
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER audit_log_append_only ON audit_log")
        op.execute("DROP FUNCTION audit_log_append_only()")
    else:
        op.execute("DROP TRIGGER audit_log_no_update")
        op.execute("DROP TRIGGER audit_log_no_delete")
    op.drop_index("ix_orders_tenant_id", table_name="orders")
    op.drop_index("ix_orders_plan_id", table_name="orders")
    op.drop_table("orders")
    for table in OWNED:
        op.drop_index(f"ix_{table}_tenant_id", table_name=table)
        with op.batch_alter_table(table) as batch:
            batch.drop_column("tenant_id")
            if table == "audit_log":
                for column in ("hash", "prev_hash", "role", "actor"):
                    batch.drop_column(column)
