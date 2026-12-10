#!/usr/bin/env bash
# One-time database setup on the lab's Amazon RDS MySQL instance.
# Creates the `inventory` database and a least-privilege user `inventory_app` with a random password,
# then writes DATABASE_URL and a random API_KEY to /etc/inventory.env (mode 600, never committed).
# Run on the EC2 instance:
#   DB_HOST=<rds-endpoint> ADMIN_USER=<mysql user allowed to CREATE USER> ./scripts/setup-db.sh
set -euo pipefail
: "${DB_HOST:?set DB_HOST to the RDS endpoint}"
: "${ADMIN_USER:?set ADMIN_USER}"

if [ -z "${MYSQL_PWD:-}" ]; then
  read -rsp "MySQL password for $ADMIN_USER: " MYSQL_PWD; echo
fi
export MYSQL_PWD

APP_PW=$(openssl rand -hex 16)
API_KEY=$(openssl rand -hex 16)

mysql -h "$DB_HOST" -u "$ADMIN_USER" <<SQL
CREATE DATABASE IF NOT EXISTS inventory;
CREATE USER IF NOT EXISTS 'inventory_app'@'%' IDENTIFIED BY '$APP_PW';
ALTER USER 'inventory_app'@'%' IDENTIFIED BY '$APP_PW';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE ON inventory.* TO 'inventory_app'@'%';
SQL

sudo install -m 600 -o "$USER" /dev/null /etc/inventory.env
printf 'DATABASE_URL=mysql://inventory_app:%s@%s:3306/inventory\nAPI_KEY=%s\n' \
  "$APP_PW" "$DB_HOST" "$API_KEY" > /etc/inventory.env
unset MYSQL_PWD
echo "Database ready, /etc/inventory.env written (mode 600)."
