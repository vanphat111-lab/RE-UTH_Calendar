"""Persist the last normalized ACK for idempotent retries."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("ALTER TABLE notification_deliveries ADD COLUMN last_result JSONB")
    op.execute("""
        CREATE INDEX delivery_expiry ON notification_deliveries (expires_at)
        WHERE status IN ('PENDING','IN_FLIGHT','RETRY_WAIT') AND expires_at IS NOT NULL
    """)


def downgrade() -> None:
    op.drop_index("delivery_expiry", table_name="notification_deliveries")
    op.drop_column("notification_deliveries", "last_result")
