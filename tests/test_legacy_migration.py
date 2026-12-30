import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
import pytest_asyncio
from asgi_lifespan import LifespanManager
from cryptography.fernet import Fernet

from uth_core.bootstrap.app import create_app
from uth_core.legacy_migration import transfer
from uth_core.legacy_migration.snapshot import Config, MigrationError
from uth_core.modules.retention import REQUEST_ALL

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(os.getenv("UTH_TEST_DB") != "1", reason="make test-db"),
]


@pytest_asyncio.fixture
async def databases(tmp_path):
    # Use only the private Unix socket created by tests/postgres.sh.
    host = os.environ["PGHOST"]
    assert host.startswith("/")
    names = ["fixture_" + uuid4().hex for _ in range(3)]
    source, restored, target = names
    root = await asyncpg.connect(database="postgres", host=host)
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    cfg = Config("telegram", "Asia/Ho_Chi_Minh", old, new)
    try:
        for name in names:
            await root.execute(f"CREATE DATABASE {name}")
        db = await asyncpg.connect(database=source, host=host)
        try:
            await db.execute(await asyncio.to_thread(Path("tests/legacy.sql").read_text))
            cipher = Fernet(old)
            for chat in ("001", "002"):
                await db.execute(
                    """INSERT INTO users VALUES($1,$2,$3,false,true,'2025-01-01 07:00',NULL,
                    CASE WHEN $1='001' THEN now() END)""",
                    chat,
                    cipher.encrypt(b"same").decode(),
                    cipher.encrypt(chat.encode()).decode(),
                )
            await db.execute("""
                INSERT INTO ics_subscriptions VALUES('001',gen_random_uuid(),true,now(),now(),false,NULL,NULL,NULL,0);
                INSERT INTO ics_events SELECT external_id,'portal','authorized',gen_random_uuid(),'{"ok":true}',now(),true,201 FROM ics_subscriptions;
                INSERT INTO ics_portal_aliases SELECT external_id,gen_random_uuid(),uid,true,now() FROM ics_events;
                INSERT INTO ics_portal_duplicates SELECT external_id,gen_random_uuid(),uid FROM ics_events;
                INSERT INTO ics_scan_coverage SELECT external_id,'course',current_date,now(),'{}' FROM ics_events;
                INSERT INTO ics_scan_jobs SELECT external_id,'portal',now(),now(),NULL FROM ics_events;
            """)
        finally:
            await db.close()
        dump = tmp_path / "legacy.dump"
        await asyncio.to_thread(
            subprocess.run, ["pg_dump", "-Fc", "-f", str(dump), source], check=True
        )
        await asyncio.to_thread(
            subprocess.run,
            ["pg_restore", "-1", "--no-owner", "--no-privileges", "-d", restored, str(dump)],
            check=True,
        )
        env = dict(
            os.environ,
            DATABASE_URL=f"postgresql+asyncpg:///{target}?host={host}",
            LEGACY_DATABASE_URL=f"postgresql:///{restored}?host={host}",
            CLIENT_TOKENS=json.dumps({"telegram": "test"}),
            LEGACY_TIMEZONE=cfg.timezone,
            LEGACY_CLIENT_ID=cfg.client,
            LEGACY_ENCRYPTION_KEY=old,
            ENCRYPTION_KEY=new,
            PYTHONPATH="src",
        )
        await asyncio.to_thread(subprocess.run, ["alembic", "upgrade", "head"], check=True, env=env)
        yield restored, target, cfg, env
    finally:
        for name in names:
            await root.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        await root.close()


async def invoke(databases, cmd, config=None):
    source, target, cfg, _ = databases
    src = await asyncpg.connect(database=source)
    dst = await asyncpg.connect(database=target)
    try:
        return await transfer.migrate(src, dst, config or cfg, cmd)
    finally:
        await src.close()
        await dst.close()


async def sql(name, query):
    db = await asyncpg.connect(database=name)
    try:
        return await db.fetchval(query)
    finally:
        await db.close()


async def test_dump_roundtrip(databases):
    source, target, cfg, env = databases
    for command in ("preflight", "dry-run", "users", "calendar", "apply", "verify"):
        result = await asyncio.to_thread(
            subprocess.run,
            [sys.executable, "-m", "uth_core.legacy_migration", command],
            capture_output=True,
            text=True,
            env=env,
        )
        assert result.returncode == 0, result.stdout
        report = json.loads(result.stdout)
        assert report["counts"]["users"] == 2 and report["counts"]["pending_retention"] == 1
        assert cfg.old_key not in result.stdout and cfg.key not in result.stdout
        if command in ("preflight", "dry-run"):
            assert not await sql(target, "SELECT count(*) FROM users")
            assert not await sql(target, "SELECT to_regclass('legacy_import.checkpoint')")
    assert (
        await sql(target, "SELECT count(*) FROM users WHERE created_at='2025-01-01 00:00+00'") == 2
    )
    assert (
        await sql(
            target,
            "SELECT count(*) FROM user_preferences WHERE NOT schedule_notifications AND deadline_notifications",
        )
        == 2
    )
    assert await sql(target, "SELECT count(*) FROM background_jobs") == 1
    assert (
        await sql(
            target,
            "SELECT count(*) FROM user_retention WHERE request_id IS NOT NULL AND delivered_at IS NULL AND expires_at IS NULL",
        )
        == 1
    )
    assert await sql(target, "SELECT uid FROM calendar_events WHERE published") == await sql(
        source, "SELECT uid FROM ics_events"
    )
    assert await sql(target, "SELECT 2*nextval('caldera_event_version')+1") > 201
    await sql(target, "UPDATE calendar_events SET published=false")
    with pytest.raises(MigrationError, match="MISMATCH_ICS_EVENTS"):
        await invoke(databases, "verify")


async def test_resume_and_drift(databases, monkeypatch):
    source, target, cfg, _ = databases
    monkeypatch.setattr(transfer, "BATCH", 1)
    original = transfer.insert_users

    async def fail_second(*args):
        await original(*args)
        if args[-1] == 2:
            raise RuntimeError()

    with monkeypatch.context() as patch:
        patch.setattr(transfer, "insert_users", fail_second)
        with pytest.raises(RuntimeError):
            await invoke(databases, "apply")
    assert await sql(target, "SELECT count(*) FROM users") == 1
    assert (await invoke(databases, "apply"))["processed"] == 2
    await sql(source, "UPDATE users SET notify_enabled=true")
    with pytest.raises(MigrationError, match="SNAPSHOT_CHANGED"):
        await invoke(databases, "users")


async def test_refuse_unsafe_import(databases):
    source, target, cfg, _ = databases
    with pytest.raises(MigrationError, match="INVALID_CREDENTIALS"):
        await invoke(databases, "apply", Config(cfg.client, cfg.timezone, cfg.key, cfg.key))
    await sql(source, "INSERT INTO caldera_cleanups VALUES(gen_random_uuid(),true,now(),1)")
    with pytest.raises(MigrationError, match="REVIEW_PENDING_DELETIONS"):
        await invoke(databases, "apply")
    assert not await sql(target, "SELECT count(*) FROM users")
    await sql(target, "INSERT INTO users(client_id,external_id) VALUES('test','existing')")
    with pytest.raises(MigrationError, match="TARGET_NOT_EMPTY"):
        await invoke(databases, "users")


async def test_same_key_and_pending_cleanup(databases):
    source, target, cfg, _ = databases
    await sql(source, "INSERT INTO caldera_cleanups VALUES(gen_random_uuid(),true,now(),1)")
    config = Config(cfg.client, cfg.timezone, cfg.old_key, cfg.old_key, True)
    await invoke(databases, "apply", config)
    token = await sql(source, "SELECT uth_pass FROM users WHERE chat_id='001'")
    assert (
        await sql(
            target,
            "SELECT password_encrypted FROM school_accounts a JOIN users u ON a.user_id=u.id WHERE external_id='001'",
        )
        == token.encode()
    )
    assert await sql(target, "SELECT action FROM caldera_cleanups WHERE requested") == "DELETE"


async def test_orphan_and_calendar_first(databases):
    source, target, _, _ = databases
    with pytest.raises(MigrationError, match="USERS_REQUIRED"):
        await invoke(databases, "calendar")
    await sql(source, "UPDATE ics_events SET external_id=gen_random_uuid()")
    with pytest.raises(MigrationError, match="ORPHAN_CALENDAR"):
        await invoke(databases, "apply")
    assert not await sql(target, "SELECT count(*) FROM users")


async def test_retention_publishes_only_pending_group(databases, monkeypatch):
    _, target, _, env = databases
    await invoke(databases, "apply")
    for key in ("DATABASE_URL", "ENCRYPTION_KEY", "CLIENT_TOKENS"):
        monkeypatch.setenv(key, env[key])
    app = create_app()
    async with LifespanManager(app):
        (job,) = await app.state.jobs.store.claim([REQUEST_ALL], 1, 60)
        await app.state.retention.run(job)
        assert await sql(
            target,
            "SELECT array_agg(recipient_id) FROM notification_deliveries WHERE event_type='retention.requested'",
        ) == ["001"]
        assert not await sql(
            target, "SELECT count(*) FROM user_retention WHERE expires_at IS NOT NULL"
        )
