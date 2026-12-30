"""Read a frozen, restored uthCalendar snapshot. Never query the live UTH services."""

import hashlib
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

import asyncpg

from uth_core.infrastructure.sessions import Cipher
from uth_core.modules.sessions import SessionError

BATCH = 500


class MigrationError(Exception):
    """Only fixed, non-sensitive codes may reach the CLI."""


def check(condition: object, code: str) -> None:
    if not condition:
        raise MigrationError(code)


@dataclass(frozen=True)
class Config:
    client: str
    timezone: str
    old_key: str = field(repr=False)
    key: str = field(repr=False)
    allow_cleanup: bool = False


# Static identifiers only. Each projection is ordered by its complete primary key.
TABLES = {
    "ics_subscriptions": (
        "calendar_subscriptions",
        "chat_id,external_id,caldera_enabled,portal_since,deadline_since,delete_pending,last_synced_at,last_error,retry_at,failures",
        'chat_id COLLATE "C"',
    ),
    "ics_events": (
        "calendar_events",
        "external_id,source,mode,uid,component,observed_at,published,version",
        'external_id,mode COLLATE "C",uid',
    ),
    "ics_portal_aliases": (
        "calendar_portal_aliases",
        "external_id,alias_uid,event_uid,is_slot,observed_at",
        "external_id,alias_uid",
    ),
    "ics_portal_duplicates": (
        "calendar_portal_duplicates",
        "external_id,duplicate_uid,keep_uid",
        "external_id,duplicate_uid",
    ),
    "ics_scan_coverage": (
        "calendar_scan_coverage",
        "external_id,scope,period,observed_at,details",
        'external_id,scope COLLATE "C",period',
    ),
    "ics_scan_jobs": (
        "calendar_scan_jobs",
        "external_id,source,due_at,requested_at,lease_until",
        'external_id,source COLLATE "C"',
    ),
    "caldera_cleanups": (
        "caldera_cleanups",
        "external_id,requested,retry_at,attempts",
        "external_id",
    ),
}

USERS = """
 SELECT chat_id,uth_user,uth_pass,notify_enabled,notify_deadline,
 created_at AT TIME ZONE $1 AS created,
 COALESCE(last_retention_confirmed_at,created_at) AT TIME ZONE $1 AS confirmed,
 retention_requested_at
 FROM public.users ORDER BY chat_id COLLATE "C"
"""


async def batches(conn: asyncpg.Connection, sql: str, *args):
    cursor = await conn.cursor(sql, *args)
    while rows := await cursor.fetch(BATCH):
        yield rows


def credentials(cipher: Cipher, user: bytes, password: bytes) -> tuple[str, str]:
    try:
        values = cipher.decrypt(user), cipher.decrypt(password)
    except SessionError:
        raise MigrationError("INVALID_CREDENTIALS") from None
    check(all(values), "EMPTY_CREDENTIALS")
    return values


async def stage(
    src: asyncpg.Connection, dst: asyncpg.Connection, cfg: Config
) -> tuple[dict, str, int]:
    """Only temporary tables in the tool's private connection, including during dry runs."""
    check(cfg.client and cfg.client.strip() == cfg.client, "INVALID_CLIENT")
    ZoneInfo(cfg.timezone)
    old = Cipher(cfg.old_key)
    new = Cipher(cfg.key)
    check(
        await src.fetchval("SELECT to_regclass('public.alembic_version') IS NULL"), "WRONG_SOURCE"
    )
    check(
        await dst.fetchval("SELECT version_num FROM public.alembic_version") == "0005",
        "WRONG_REVISION",
    )
    check(
        await src.fetchval("""SELECT count(*)=3 FROM information_schema.columns WHERE
        table_schema='public' AND table_name='users' AND data_type='timestamp without time zone'
        AND column_name IN ('created_at','last_retention_confirmed_at','retention_requested_at')"""),
        "WRONG_SOURCE_TIMESTAMPS",
    )
    accounts = await src.prepare(USERS)
    check(
        [a.type.name for a in accounts.get_attributes()]
        == ["text", "text", "text", "bool", "bool", "timestamptz", "timestamptz", "timestamp"],
        "WRONG_SOURCE_USERS",
    )
    digest = hashlib.sha256()
    digest.update(repr((cfg.client, cfg.timezone)).encode())
    counts = dict(users=0, pending_retention=0, null_preferences=0)
    await dst.execute("""CREATE TEMP TABLE incoming_users(
        pos bigint PRIMARY KEY,chat_id text UNIQUE NOT NULL,username bytea NOT NULL,password bytea NOT NULL,
        schedule boolean NOT NULL,deadline boolean NOT NULL,created timestamptz NOT NULL,
        confirmed timestamptz NOT NULL,pending boolean NOT NULL)""")
    async for rows in batches(src, USERS, cfg.timezone):
        records = []
        for row in rows:
            digest.update(repr(tuple(row)).encode())
            chat, user, password, schedule, deadline, created, confirmed, requested = row
            check(chat and chat.strip() == chat and created and confirmed, "INVALID_ACCOUNT")
            tokens = user.encode(), password.encode()
            plain = credentials(old, *tokens)
            if cfg.old_key != cfg.key:
                tokens = new.encrypt(plain[0]), new.encrypt(plain[1])
                check(credentials(new, *tokens) == plain, "REKEY_FAILED")
            counts["users"] += 1
            counts["pending_retention"] += int(requested is not None)
            counts["null_preferences"] += int(schedule is None or deadline is None)
            records.append(
                (
                    counts["users"],
                    chat,
                    *tokens,
                    bool(schedule),
                    bool(deadline),
                    created,
                    confirmed,
                    requested is not None,
                )
            )
        await dst.copy_records_to_table("incoming_users", records=records)
    check(counts["users"], "EMPTY_SOURCE")
    for name, (target, columns, order) in TABLES.items():
        digest.update(name.encode())
        counts[name] = 0
        # Enforce the destination's nullability, uniqueness and checks even on dry-run.
        await dst.execute(f"""CREATE TEMP TABLE incoming_{name}
            (LIKE public.{target} INCLUDING CONSTRAINTS INCLUDING INDEXES)""")
        if name == "ics_subscriptions":
            await dst.execute("""ALTER TABLE incoming_ics_subscriptions DROP COLUMN pending_batch,
                ALTER COLUMN user_id TYPE text USING user_id::text;
                ALTER TABLE incoming_ics_subscriptions RENAME COLUMN user_id TO chat_id""")
        if name == "caldera_cleanups":
            await dst.execute("ALTER TABLE incoming_caldera_cleanups DROP COLUMN action")
        source_query = await src.prepare(f"SELECT {columns} FROM public.{name}")
        target_query = await dst.prepare(f"SELECT {columns} FROM incoming_{name}")
        check(
            [a.type.name for a in source_query.get_attributes()]
            == [a.type.name for a in target_query.get_attributes()],
            "TYPE_MISMATCH_" + name.upper(),
        )
        async for rows in batches(src, f"SELECT {columns} FROM public.{name} ORDER BY {order}"):
            counts[name] += len(rows)
            for row in rows:
                digest.update(repr(tuple(row)).encode())
            await dst.copy_records_to_table(f"incoming_{name}", records=rows)
    check(
        not await dst.fetchval("""SELECT EXISTS(SELECT FROM incoming_ics_subscriptions s
        LEFT JOIN incoming_users u USING(chat_id) WHERE u.pos IS NULL OR s.failures<0)"""),
        "INVALID_SUBSCRIPTION",
    )
    for name in TABLES:
        if name not in ("ics_subscriptions", "caldera_cleanups"):
            check(
                not await dst.fetchval(f"""SELECT EXISTS(SELECT FROM incoming_{name} c
                LEFT JOIN incoming_ics_subscriptions s USING(external_id) WHERE s.chat_id IS NULL)"""),
                "ORPHAN_CALENDAR",
            )

    pending = await dst.fetchval(
        "SELECT count(*) FROM incoming_ics_subscriptions WHERE delete_pending"
    )
    assert pending is not None
    counts["delete_pending"] = pending
    sequence = await src.fetchrow("SELECT last_value,is_called FROM public.caldera_event_version")
    assert sequence is not None
    last, called = sequence
    digest.update(repr((last, called)).encode())
    maximum = await dst.fetchval("SELECT COALESCE(max(version),0) FROM incoming_ics_events")
    assert maximum is not None
    next_value = max(last + int(called), (maximum + 1) // 2, 1)
    check(next_value < 2**62, "SEQUENCE_OVERFLOW")
    return counts, digest.hexdigest(), next_value
