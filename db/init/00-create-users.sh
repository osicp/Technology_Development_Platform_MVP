#!/bin/bash
# Runs once, on first start of an empty MySQL data volume.
# Creates least-privilege users and the restricted vault schema.
# Table-level grants arrive with the schema (slice 4). Avoid single quotes in passwords.
set -euo pipefail

mysql -uroot -p"${MYSQL_ROOT_PASSWORD}" <<SQL
CREATE DATABASE IF NOT EXISTS otd_vault CHARACTER SET utf8mb4;

CREATE USER IF NOT EXISTS '${DB_APP_USER}'@'%'   IDENTIFIED BY '${DB_APP_PASSWORD}';
CREATE USER IF NOT EXISTS '${DB_SYNC_USER}'@'%'  IDENTIFIED BY '${DB_SYNC_PASSWORD}';
CREATE USER IF NOT EXISTS '${DB_VAULT_USER}'@'%' IDENTIFIED BY '${DB_VAULT_PASSWORD}';

-- App and sync users may read the core schema; table-level grants refine this in slice 4.
GRANT SELECT ON ${MYSQL_DATABASE}.* TO '${DB_APP_USER}'@'%';
GRANT SELECT ON ${MYSQL_DATABASE}.* TO '${DB_SYNC_USER}'@'%';

-- Only the vault user can reach the restricted vault schema.
GRANT ALL PRIVILEGES ON otd_vault.* TO '${DB_VAULT_USER}'@'%';
FLUSH PRIVILEGES;
SQL
