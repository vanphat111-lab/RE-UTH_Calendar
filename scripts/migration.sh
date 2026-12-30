#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
action=${1:?missing action}
dir=migration-data
dump=$dir/legacy.dump
mkdir -p "$dir/reports"
if [[ "$action" == restore || "$action" == all ]]; then
    for file in admin reader; do
        if [[ ! -s "$dir/$file.key" ]]; then
            openssl rand -hex 32 > "$dir/$file.key"
        fi
    done
fi
if [[ ! -s "$dir/admin.key" || ! -s "$dir/reader.key" ]]; then
    echo 'Run make migration-restore first.' >&2
    exit 1
fi
export RESTORE_ADMIN_PASSWORD RESTORE_READER_PASSWORD
RESTORE_ADMIN_PASSWORD=$(<"$dir/admin.key")
RESTORE_READER_PASSWORD=$(<"$dir/reader.key")
[[ "$RESTORE_READER_PASSWORD" =~ ^[0-9a-f]{64}$ ]] || exit 1
compose=(docker compose -f docker-compose.migration.yaml --profile transfer)
if [[ "$action" == discard-source ]]; then
    # Only the anonymous volume on the temporary service. Never remove the target pgdata.
    "${compose[@]}" rm --stop --force --volumes legacy-db
    exit 0
fi
test -s "$dump" || { echo 'Missing migration-data/legacy.dump' >&2; exit 1; }
digest=$(sha256sum "$dump" | cut -d' ' -f1)
running=$("${compose[@]}" ps --orphans=true --services --status running)
if grep -Eq '^(core|telegram)$' <<< "$running"; then
    echo 'Stop Core and Telegram before import or use an isolated Compose project.' >&2
    exit 1
fi

restore_source() {
    "${compose[@]}" pull db migrate legacy-db
    "${compose[@]}" up -d --wait db
    "${compose[@]}" run --rm --no-deps -T migrate
    "${compose[@]}" up -d --wait --no-recreate legacy-db
    local existing
    existing=$("${compose[@]}" exec -T legacy-db sh -c 'cat "$PGDATA/import.sha256" 2>/dev/null || true')
    if [[ -n "$existing" ]]; then
        [[ "$existing" == "$digest" ]] || { echo 'Different dump. Review the temporary source before replacing it.' >&2; exit 1; }
    else
        "${compose[@]}" exec -T legacy-db pg_restore -U postgres -d legacy --no-owner --no-privileges --single-transaction < "$dump" 2>/dev/null || {
            echo "Restore failed. Check dump format, PostgreSQL version and whether staging is empty." >&2
            exit 1
        }
        "${compose[@]}" exec -T legacy-db psql -X -U postgres -d legacy -v ON_ERROR_STOP=1 <<SQL
CREATE ROLE legacy_reader LOGIN PASSWORD '$RESTORE_READER_PASSWORD';
GRANT USAGE ON SCHEMA public TO legacy_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO legacy_reader;
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO legacy_reader;
ALTER ROLE legacy_reader SET default_transaction_read_only = on;
SQL
        printf '%s\n' "$digest" | "${compose[@]}" exec -T legacy-db sh -c 'cat > "$PGDATA/import.sha256"'
    fi
}

run_import() {
    local actual
    actual=$("${compose[@]}" exec -T legacy-db sh -c 'cat "$PGDATA/import.sha256"')
    [[ "$actual" == "$digest" ]] || { echo 'Wrong restored snapshot.' >&2; exit 1; }
    "${compose[@]}" run --rm --no-deps -T legacy-import "$1" | tee "$dir/reports/$1.json"
}

case "$action" in
    restore) restore_source ;;
    all) restore_source; run_import apply; run_import verify ;;
    preflight|dry-run|users|calendar|verify) run_import "$action" ;;
    *) exit 2 ;;
esac
