#!/usr/bin/env bash
# Daily backup of both NIFTY checkouts and their databases to pCloud.
#   files: rsync mirror of main + dev checkouts (git history included), never any .env file
#   db:    pg_dump (custom format) of nifty and nifty_dev, piped through zstd -19 on all cores
#          (pg_dump's own compression is single-threaded), kept DB_KEEP_DAYS days
# Usage: backup_to_pcloud.sh [--files-only]
# Restore (TimescaleDB; same extension version), into an empty database:
#   psql <url> -c "CREATE EXTENSION timescaledb; SELECT timescaledb_pre_restore();"
#   zstd -d <file>.dump.zst            # gives <file>.dump
#   pg_restore -d <url> --no-owner <file>.dump
#   psql <url> -c "SELECT timescaledb_post_restore();"
# pg_dump's "circular foreign-key constraints ... continuous_agg" warning is normal Timescale noise.
set -euo pipefail

DEST="${DEST:-$HOME/pCloudDrive/Nifty-ubuntu}"
MOUNT="$HOME/pCloudDrive"
STAGE="${STAGE:-$HOME/.local/share/nifty-backup/stage}"
LOG_DIR="$HOME/.local/state/nifty-backup"
DB_KEEP_DAYS="${DB_KEEP_DAYS:-14}"
ZSTD_LEVEL="${ZSTD_LEVEL:-19}"
SRC_ROOT="$HOME/projects/sunrise"
CHECKOUTS=(nifty-platform nifty-platform-dev nifty-lab)  # files mirror
# databases: one dump per platform checkout's DATABASE_URL. nifty-lab has no database of its own (it reads
# nifty_dev read-only); its data/ (live shadow logs, scored sessions, seal log) is covered by the files mirror.
DB_CHECKOUTS=(nifty-platform nifty-platform-dev)
DAY="$(date +%Y-%m-%d)"

mkdir -p "$LOG_DIR" "$STAGE"
exec > >(tee -a "$LOG_DIR/backup.log") 2>&1
exec 9>"$LOG_DIR/lock"
flock -n 9 || { echo "$(date -Is) another backup is running; skip"; exit 0; }

fail() {
  echo "$(date -Is) FAILED: $*"
  notify-send -u critical "NIFTY backup failed" "$*" 2>/dev/null || true
  exit 1
}
trap 'fail "line $LINENO (see $LOG_DIR/backup.log)"' ERR

echo "$(date -Is) backup start -> $DEST"
# a run caught up at login can start before the pCloud app has mounted its drive: wait up to 10 min
for _ in $(seq 60); do mountpoint -q "$MOUNT" && break; sleep 10; done
mountpoint -q "$MOUNT" || fail "pCloud drive not mounted at $MOUNT (is the pCloud app running?)"
mkdir -p "$DEST/files" "$DEST/db"

# --- files: mirror; changed/deleted files of the day go to files-old/<day> ---
for co in "${CHECKOUTS[@]}"; do
  [ -d "$SRC_ROOT/$co" ] || { echo "skip missing $co"; continue; }
  rsync -rt --no-links --delete --delete-excluded --modify-window=2 \
    --backup --backup-dir="$DEST/files-old/$DAY/$co" \
    --include='.env.example' --exclude='.env' --exclude='.env.*' --exclude='*.env' \
    --exclude='node_modules' --exclude='.venv' --exclude='__pycache__/' \
    --exclude='.pytest_cache/' --exclude='.mypy_cache/' --exclude='.ruff_cache/' \
    --exclude='/backups/' \
    "$SRC_ROOT/$co/" "$DEST/files/$co/"
  echo "$(date -Is) files ok: $co"
done
# belt and braces: no .env may ever reach pCloud
if find "$DEST/files" \( -name '.env' -o -name '.env.*' ! -name '.env.example' \) -print -quit | grep -q .; then
  fail ".env file found in $DEST/files; remove it"
fi

[ "${1:-}" = "--files-only" ] && { echo "$(date -Is) done (files only)"; exit 0; }

# --- databases: dump locally first, then copy (pCloud's drive is slow for big streaming writes) ---
db_url() {  # DATABASE_URL from a checkout's .env, without printing it
  (set -a; . "$1/.env"; set +a; u="${DATABASE_URL:?}"; echo "${u/+psycopg/}")
}
mkdir -p "$DEST/db/$DAY"
rm -f "$STAGE"/*.dump.zst
for co in "${DB_CHECKOUTS[@]}"; do
  [ -f "$SRC_ROOT/$co/.env" ] || { echo "skip db of $co (no .env)"; continue; }
  out="$STAGE/$co.dump.zst"
  # kite_tokens: encrypted daily session token; no value in a backup, so its rows are left out
  pg_dump --format=custom --compress=none --no-owner \
    --exclude-table-data=kite_tokens "$(db_url "$SRC_ROOT/$co")" \
    | zstd -q -T0 -"$ZSTD_LEVEL" -o "$out" -f
  cp "$out" "$DEST/db/$DAY/$co.dump.zst.part"
  mv "$DEST/db/$DAY/$co.dump.zst.part" "$DEST/db/$DAY/$co.dump.zst"
  echo "$(date -Is) db ok: $co ($(du -h "$out" | cut -f1))"
done
rm -f "$STAGE"/*.dump.zst

# --- retention ---
# by folder name (YYYY-MM-DD), not mtime: the pCloud drive's timestamps are not reliable
cutoff="$(date -d "-$DB_KEEP_DAYS days" +%Y-%m-%d)"
for d in "$DEST"/db/????-??-?? "$DEST"/files-old/????-??-??; do
  if [ -d "$d" ] && [[ "$(basename "$d")" < "$cutoff" ]]; then rm -rf "$d"; fi
done
echo "$(date -Is) backup done"
