import argparse
import asyncio
import json
import os
from contextlib import AsyncExitStack

import asyncpg

from uth_core.bootstrap.settings import Settings
from uth_core.legacy_migration.snapshot import Config, MigrationError, check
from uth_core.legacy_migration.transfer import migrate


async def run(command: str) -> dict:
    settings = Settings()  # pyright: ignore[reportCallIssue]
    client = os.environ["LEGACY_CLIENT_ID"]
    check(client in settings.client_tokens, "CLIENT_NOT_CONFIGURED")
    if not settings.encryption_key:
        raise MigrationError("MISSING_KEY")
    key = settings.encryption_key.get_secret_value()
    cfg = Config(
        client,
        os.environ["LEGACY_TIMEZONE"],
        os.getenv("LEGACY_ENCRYPTION_KEY") or key,
        key,
        os.getenv("LEGACY_ALLOW_CLEANUP") == "true",
    )
    source = os.environ["LEGACY_DATABASE_URL"]
    dest = settings.database_url.get_secret_value().replace(
        "postgresql+asyncpg://", "postgresql://", 1
    )
    check(source != dest, "SAME_DATABASE")
    async with AsyncExitStack() as stack:
        src = await asyncpg.connect(source, server_settings={"default_transaction_read_only": "on"})
        stack.push_async_callback(src.close)
        db = await asyncpg.connect(dest)
        stack.push_async_callback(db.close)
        return await migrate(src, db, cfg, command)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["preflight", "dry-run", "users", "calendar", "verify", "apply"]
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(run(args.command))
    except Exception as exc:
        code = str(exc) if isinstance(exc, MigrationError) else type(exc).__name__
        print(json.dumps(dict(status="FAILED", code=code)))
        return 1
    print(json.dumps(dict(status="PASS", **result)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
