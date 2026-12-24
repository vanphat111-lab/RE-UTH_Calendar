"""Initial PostgreSQL schema for an empty database."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    path = Path(__file__).resolve().parents[2] / "schemas" / "0001.sql"
    # Baseline contains only simple DDL with one terminator per statement.
    for statement in path.read_text().split(";"):
        if statement.strip():
            op.execute(statement.strip())


def downgrade() -> None:
    for table in [
        "notification_deliveries",
        "background_jobs",
        "caldera_cleanups",
        "calendar_scan_jobs",
        "calendar_scan_coverage",
        "calendar_portal_duplicates",
        "calendar_portal_aliases",
        "calendar_events",
        "calendar_subscriptions",
        "completed_deadlines",
        "user_deletion_logs",
        "user_retention",
        "user_preferences",
        "school_sessions",
        "school_accounts",
        "users",
    ]:
        op.drop_table(table)
    op.execute("DROP SEQUENCE caldera_event_version")
