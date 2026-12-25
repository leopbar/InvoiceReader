#!/bin/sh
# Puts back a backup made by backup.sh, replacing the current database.
# Give it the date in the file names of ./backups:
#
#   docker compose stop backend
#   docker compose run --rm --no-deps --entrypoint "sh /scripts/restore.sh" backup 20261224-221024
#   docker compose up -d
set -eu
cd /backups
dump="db-${1:?give the date of the backup, for example 20261224-221024}.dump"

# Only the 2 newest archives are kept, but a newer one also has the files of older invoices.
documents="documents-$1.tar.gz"
[ -f "$documents" ] || documents=$(ls -1 documents-*.tar.gz | sort | tail -n 1)

pg_restore --file=/tmp/restore.sql "$dump"
# A single transaction: if anything fails, the current database stays as it was.
PGOPTIONS='-c client_min_messages=warning' psql --quiet --single-transaction -v ON_ERROR_STOP=1 \
    -c 'DROP SCHEMA public CASCADE' -c 'CREATE SCHEMA public' -f /tmp/restore.sql > /dev/null
tar -xzf "$documents" -C /data

echo "Restored $dump and $documents."
