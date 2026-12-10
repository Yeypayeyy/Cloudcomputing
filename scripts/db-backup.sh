#!/usr/bin/env bash
# Logical backup and restore of the items table, using the app's own least-privilege DB user.
# The lab's RDS instance has automated backups disabled and we may not change it, so this is the recovery path.
#   ./scripts/db-backup.sh backup              -> ~/backups/items-<timestamp>.sql
#   ./scripts/db-backup.sh restore <file.sql>  -> re-inserts the rows (run after accidental deletes)
set -euo pipefail

URL=$(grep '^DATABASE_URL=' /etc/inventory.env | cut -d= -f2-)
read -r DB_USER MYSQL_PWD DB_HOST < <(echo "$URL" | sed -E 's|mysql://([^:]+):([^@]+)@([^:/]+).*|\1 \2 \3|')
export MYSQL_PWD

case "${1:-}" in
  backup)
    mkdir -p ~/backups
    out=~/backups/items-$(date -u +%Y%m%d-%H%M%S).sql
    # Data only, no locks or GTID statements: the app user has no RELOAD/SUPER privilege.
    mysqldump -h "$DB_HOST" -u "$DB_USER" --no-tablespaces --no-create-info --skip-add-locks \
      --skip-lock-tables --set-gtid-purged=OFF inventory items > "$out"
    grep -q '^INSERT' "$out" || { echo "backup is empty: $out" >&2; exit 1; }
    echo "$out"
    ;;
  restore)
    mysql -h "$DB_HOST" -u "$DB_USER" inventory < "${2:?usage: restore <file.sql>}"
    echo "restore OK"
    ;;
  *) echo "usage: $0 backup | restore <file.sql>" >&2; exit 1 ;;
esac
