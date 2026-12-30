"""Offline import with transactional checkpoints and two-way reconciliation."""

from uuid import UUID, uuid4

import asyncpg

from uth_core.infrastructure.sessions import Cipher
from uth_core.legacy_migration.snapshot import (
    BATCH,
    TABLES,
    Config,
    batches,
    check,
    credentials,
    stage,
)
from uth_core.modules.retention import REQUEST_ALL

EMPTY = (
    "school_sessions",
    "completed_deadlines",
    "user_deletion_logs",
    "retention_receipts",
    "notification_deliveries",
)
ACCOUNT = ("users", "school_accounts", "user_preferences", "user_retention")
CALENDAR = tuple(t[0] for t in TABLES.values())
LOCK = 982133147


async def compare_users(db: asyncpg.Connection, cfg: Config, done: int, batch: UUID) -> None:
    for table in ACCOUNT:
        check(
            await db.fetchval(f"SELECT count(*) FROM public.{table}") == done,
            "ACCOUNT_COUNT_MISMATCH",
        )
    cipher = Cipher(cfg.key)
    matched = 0
    async for rows in batches(
        db,
        """
        SELECT i.username,i.password,a.username_encrypted,a.password_encrypted
        FROM incoming_users i JOIN users u ON u.external_id=i.chat_id AND u.client_id=$1
        JOIN school_accounts a ON a.user_id=u.id
        JOIN user_preferences p ON p.user_id=u.id
        JOIN user_retention r ON r.user_id=u.id
        WHERE i.pos<=$2 AND i.created=u.created_at AND i.created=a.created_at
        AND i.confirmed=r.last_confirmed_at AND i.schedule=p.schedule_notifications
        AND i.deadline=p.deadline_notifications AND p.schedule_muted_date IS NULL
        AND u.banned_until IS NULL AND u.ban_reason IS NULL AND u.spam_violations=0
        AND u.last_violation_at IS NULL AND u.spam_windows='{}'::jsonb
        AND r.delivered_at IS NULL AND r.expires_at IS NULL AND r.blocked_count=0
        AND i.pending=(r.request_id IS NOT NULL)
        AND r.request_batch IS NOT DISTINCT FROM CASE WHEN i.pending THEN $3::uuid END
    """,
        cfg.client,
        done,
        batch,
    ):
        for user, password, actual_user, actual_password in rows:
            check(
                credentials(cipher, user, password)
                == credentials(cipher, actual_user, actual_password),
                "CREDENTIAL_MISMATCH",
            )
            matched += 1
    check(matched == done, "ACCOUNT_MISMATCH")


async def insert_users(
    db: asyncpg.Connection, client: str, batch: UUID, start: int, end: int
) -> None:
    await db.execute(
        """
        INSERT INTO users(client_id,external_id,created_at)
        SELECT $1,chat_id,created FROM incoming_users WHERE pos>$2 AND pos<=$3 ORDER BY pos
    """,
        client,
        start,
        end,
    )
    mapping = """ FROM incoming_users i JOIN users u ON u.external_id=i.chat_id AND u.client_id=$1
                  WHERE i.pos>$2 AND i.pos<=$3"""
    await db.execute(
        """INSERT INTO school_accounts(user_id,username_encrypted,password_encrypted,created_at)
        SELECT u.id,i.username,i.password,i.created"""
        + mapping,
        client,
        start,
        end,
    )
    await db.execute(
        """INSERT INTO user_preferences(user_id,schedule_notifications,deadline_notifications)
        SELECT u.id,i.schedule,i.deadline"""
        + mapping,
        client,
        start,
        end,
    )
    await db.execute(
        """INSERT INTO user_retention(user_id,last_confirmed_at,request_id,requested_at,request_batch)
        SELECT u.id,i.confirmed,CASE WHEN pending THEN gen_random_uuid() END,
            CASE WHEN pending THEN now() END,CASE WHEN pending THEN $4::uuid END"""
        + mapping,
        client,
        start,
        end,
        batch,
    )
    await db.execute("UPDATE legacy_import.checkpoint SET processed=$1", end)


async def insert_calendar(db: asyncpg.Connection, client: str, seq: int) -> None:
    for name, (target, columns, _) in TABLES.items():
        if name == "ics_subscriptions":
            fields = columns.replace("chat_id", "user_id")
            select = "u.id," + ",".join("s." + c for c in columns.split(",")[1:])
            await db.execute(
                f"""INSERT INTO {target}({fields})
                SELECT {select} FROM incoming_ics_subscriptions s JOIN users u
                ON u.client_id=$1 AND u.external_id=s.chat_id""",
                client,
            )
        else:
            await db.execute(
                f"INSERT INTO {target}({columns}) SELECT {columns} FROM incoming_{name}"
            )
    # setval survives rollback. Never move the sequence backwards, even on retry.
    await db.execute(
        """SELECT setval('caldera_event_version',
        greatest($1::bigint,last_value+is_called::int),false) FROM caldera_event_version""",
        seq,
    )
    await db.execute("UPDATE legacy_import.checkpoint SET calendar_done=true")


async def compare_calendar(db: asyncpg.Connection, seq: int) -> None:
    for name, (target, fields, _) in TABLES.items():
        actual = f"SELECT {fields} FROM {target}"
        if name == "ics_subscriptions":
            actual = """SELECT u.external_id AS chat_id,s.external_id,s.caldera_enabled,s.portal_since,
                s.deadline_since,s.delete_pending,s.last_synced_at,s.last_error,s.retry_at,s.failures
                FROM calendar_subscriptions s JOIN users u ON s.user_id=u.id"""
        check(
            not await db.fetchval(f"""WITH actual AS ({actual})
            SELECT EXISTS((SELECT * FROM actual EXCEPT ALL SELECT * FROM incoming_{name})
            UNION ALL (SELECT * FROM incoming_{name} EXCEPT ALL SELECT * FROM actual))"""),
            "MISMATCH_" + name.upper(),
        )
    check(
        not await db.fetchval("""SELECT EXISTS(SELECT FROM calendar_subscriptions WHERE pending_batch IS NOT NULL)
        OR EXISTS(SELECT FROM caldera_cleanups WHERE action<>'DELETE')"""),
        "CALENDAR_STATE_MISMATCH",
    )
    check(
        (await db.fetchval("SELECT last_value+is_called::int FROM caldera_event_version") or 0)
        >= seq,
        "VERSION_REGRESSION",
    )


async def inspect_target(
    db: asyncpg.Connection, cfg: Config, counts: dict, signature: str, seq: int
):
    state = None
    if await db.fetchval("SELECT to_regclass('legacy_import.checkpoint') IS NOT NULL"):
        state = await db.fetchrow("SELECT * FROM legacy_import.checkpoint")
        check(state and state["signature"] == signature, "SNAPSHOT_CHANGED")
    done = state["processed"] if state else 0
    batch = state["batch"] if state else uuid4()
    complete = bool(state and state["calendar_done"])
    check(
        0 <= done <= counts["users"] and (not complete or done == counts["users"]), "BAD_CHECKPOINT"
    )
    for table in EMPTY + (() if complete else CALENDAR):
        check(
            not await db.fetchval(f"SELECT EXISTS(SELECT FROM public.{table})"), "TARGET_NOT_EMPTY"
        )
    if not state:
        check(not await db.fetchval("SELECT EXISTS(SELECT FROM users)"), "TARGET_NOT_EMPTY")
    await compare_users(db, cfg, done, batch)
    pending = bool(done == counts["users"] and counts["pending_retention"])
    check(
        await db.fetchval("SELECT count(*) FROM background_jobs") == int(pending), "UNEXPECTED_JOBS"
    )
    if pending:
        check(
            await db.fetchval(
                """SELECT EXISTS(SELECT FROM background_jobs
            WHERE id=$1 AND type=$2 AND status='PENDING' AND attempts=0
            AND payload=jsonb_build_object('client',$3::text))""",
                batch,
                REQUEST_ALL,
                cfg.client,
            ),
            "RETENTION_JOB_MISMATCH",
        )
    if complete:
        await compare_calendar(db, seq)
    return done, batch, complete


async def migrate(
    src: asyncpg.Connection, db: asyncpg.Connection, cfg: Config, command: str
) -> dict:
    """Both connections are private to one CLI invocation and closed afterwards."""
    check(
        command in ("preflight", "dry-run", "users", "calendar", "verify", "apply"),
        "INVALID_COMMAND",
    )
    check(await db.fetchval("SELECT pg_try_advisory_lock($1)", LOCK), "IMPORT_BUSY")
    await db.execute("SET search_path=pg_catalog,public")
    await db.execute("SET lock_timeout='5s'")
    async with src.transaction(isolation="repeatable_read", readonly=True):
        await src.execute("SET LOCAL TIME ZONE 'UTC'")
        counts, signature, seq = await stage(src, db, cfg)
    async with db.transaction(isolation="repeatable_read"):
        done, batch, complete = await inspect_target(db, cfg, counts, signature, seq)
    total = counts["users"]
    if command == "verify":
        check(complete, "INCOMPLETE")
    if command in ("calendar", "apply") and (
        counts["caldera_cleanups"] or counts["delete_pending"]
    ):
        check(cfg.allow_cleanup, "REVIEW_PENDING_DELETIONS")
    if command in ("users", "apply"):
        while done < total:
            end = min(done + BATCH, total)
            async with db.transaction():
                if done == 0:
                    await db.execute("""CREATE SCHEMA legacy_import;
                        CREATE TABLE legacy_import.checkpoint(
                        singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
                        signature text NOT NULL,batch uuid NOT NULL,processed bigint NOT NULL,
                        calendar_done boolean NOT NULL DEFAULT false)""")
                    await db.execute(
                        "INSERT INTO legacy_import.checkpoint(signature,batch,processed) VALUES($1,$2,0)",
                        signature,
                        batch,
                    )
                await insert_users(db, cfg.client, batch, done, end)
                if end == total and counts["pending_retention"]:
                    # C12 publishes only the rows carrying this batch, without issuing a global round.
                    await db.execute(
                        """INSERT INTO background_jobs(id,type,payload,status,deduplication_key,max_attempts,run_at,trace_id)
                        VALUES($1,$2,jsonb_build_object('client',$3::text),'PENDING',$4,3,now(),$5)""",
                        batch,
                        REQUEST_ALL,
                        cfg.client,
                        f"legacy:{batch}",
                        batch.hex,
                    )
            done = end
    if command in ("calendar", "apply") and not complete:
        check(done == total, "USERS_REQUIRED")
        async with db.transaction():
            await insert_calendar(db, cfg.client, seq)
            await compare_calendar(db, seq)
        complete = True
    if command in ("apply", "users", "calendar"):
        async with db.transaction(isolation="repeatable_read"):
            await inspect_target(db, cfg, counts, signature, seq)
    return dict(
        command=command,
        counts=counts,
        processed=done,
        calendar_done=complete,
        remaining_users=total - done,
        requires_cleanup_review=bool(
            (counts["caldera_cleanups"] or counts["delete_pending"]) and not cfg.allow_cleanup
        ),
    )
