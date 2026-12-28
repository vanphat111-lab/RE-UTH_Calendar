"""Track the current request round and preserve final blocked ACKs across deletion."""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE user_retention
        ADD COLUMN blocked_count smallint NOT NULL DEFAULT 0 CHECK (blocked_count BETWEEN 0 AND 2),
        ADD COLUMN request_batch uuid,
        ADD CONSTRAINT retention_block_pending CHECK (blocked_count=0 OR (request_id IS NOT NULL AND delivered_at IS NULL))
    """)
    op.execute(
        "CREATE INDEX retention_batch ON user_retention(request_batch) WHERE request_batch IS NOT NULL"
    )
    op.execute("""
        CREATE TABLE retention_receipts(
            delivery_id uuid PRIMARY KEY, client_id text NOT NULL, result jsonb NOT NULL,
            expires_at timestamptz NOT NULL DEFAULT now()+interval '7 days'
        )
    """)
    op.execute("CREATE INDEX retention_receipts_expiry ON retention_receipts(expires_at)")


def downgrade() -> None:
    op.drop_table("retention_receipts")
    op.drop_column("user_retention", "request_batch")
    op.drop_column("user_retention", "blocked_count")
