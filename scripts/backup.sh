#!/bin/sh
# Runs inside the `backup` service (docker-compose.yml). Once a day it writes to ./backups:
#   db-<date>.dump            the whole database   (kept for 14 days)
#   documents-<date>.tar.gz   the invoice files    (the 2 newest are kept)
# To put one back: scripts/restore.sh.
set -eu
umask 077   # the dump has password hashes: only the owner may read it
cd /backups

while true; do
    stamp=$(date +%Y%m%d-%H%M%S)

    # Written under a temporary name first, so an interrupted run never looks like a good backup.
    pg_dump --format=custom --file=db.partial
    mv db.partial "db-$stamp.dump"
    tar -czf documents.partial -C /data documents
    mv documents.partial "documents-$stamp.tar.gz"

    find . -name 'db-*.dump' -mtime +14 -delete
    ls -1 documents-*.tar.gz | sort -r | tail -n +3 | xargs -r rm --

    echo "Backup $stamp finished."
    sleep 86400
done
