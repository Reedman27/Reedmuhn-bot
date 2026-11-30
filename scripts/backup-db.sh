#!/bin/sh
# Online backup of ReedMuhn's SQLite database while the bot keeps running.
#
# Uses SQLite's backup API inside the bot container, so the copy is
# consistent even mid-write (a plain `cp data/bot.db` can catch a WAL
# database half-written). The finished file is copied out with
# `podman cp`, so it ends up owned by you rather than by a container UID.
#
# Usage (from the repo folder):
#   sh scripts/backup-db.sh                 # container "mybot", into ./backups
#   BACKUP_DIR=/mnt/usb sh scripts/backup-db.sh
#   CONTAINER_ENGINE=docker sh scripts/backup-db.sh
#
# Restore: stop the stack, copy a backup over data/bot.db (and delete
# data/bot.db-wal / data/bot.db-shm), start the stack. See DEPLOYMENT.md.
set -eu

ENGINE="${CONTAINER_ENGINE:-podman}"
CONTAINER="${1:-mybot}"
OUT_DIR="${BACKUP_DIR:-./backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
TMP_IN_CONTAINER="/tmp/reedmuhn-backup-$STAMP.db"

mkdir -p "$OUT_DIR"
"$ENGINE" exec "$CONTAINER" python -c "
import sqlite3, sys
src = sqlite3.connect('/app/data/bot.db', timeout=30)
dst = sqlite3.connect(sys.argv[1])
src.backup(dst)
ok = dst.execute('PRAGMA integrity_check').fetchone()[0]
dst.close(); src.close()
print('integrity_check:', ok)
sys.exit(0 if ok == 'ok' else 1)
" "$TMP_IN_CONTAINER"
"$ENGINE" cp "$CONTAINER:$TMP_IN_CONTAINER" "$OUT_DIR/bot-$STAMP.db"
"$ENGINE" exec "$CONTAINER" rm -f "$TMP_IN_CONTAINER"
echo "Saved $OUT_DIR/bot-$STAMP.db"
