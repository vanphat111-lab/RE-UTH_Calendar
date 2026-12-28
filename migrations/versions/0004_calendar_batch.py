"""Persist the exact batch across timeouts, restarts and concurrent observations."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""ALTER TABLE caldera_cleanups ADD COLUMN action TEXT NOT NULL
        DEFAULT 'DELETE' CHECK (action IN ('PAUSE','DELETE'))""")
    op.execute("ALTER TABLE calendar_subscriptions ADD COLUMN pending_batch JSONB")


def downgrade() -> None:
    # A downgrade must never reinterpret a non-destructive pause as a deletion.
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM caldera_cleanups WHERE action='PAUSE') THEN
            RAISE EXCEPTION 'Finish pending Caldera pauses before downgrade';
        END IF;
    END $$""")
    op.drop_column("caldera_cleanups", "action")
    op.drop_column("calendar_subscriptions", "pending_batch")
