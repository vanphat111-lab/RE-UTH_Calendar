#!/usr/bin/env bash
set -euo pipefail
temp=$(mktemp -d)
export PGHOST="$temp" PGDATABASE=postgres
export DATABASE_URL="postgresql+asyncpg:///postgres?host=$temp"
initdb -D "$temp/data" --auth-local=trust --auth-host=reject --no-locale -E UTF8 >/dev/null
trap 'pg_ctl -D "$temp/data" -m fast stop >/dev/null || true; rm -rf -- "$temp"' EXIT
pg_ctl -D "$temp/data" -l "$temp/log" -o "-k $temp -h ''" start || { cat "$temp/log"; exit 1; }
alembic upgrade head
psql -X -v ON_ERROR_STOP=1 -f tests/schema.sql
alembic downgrade base
alembic upgrade head
UTH_TEST_DB=1 pytest -q
