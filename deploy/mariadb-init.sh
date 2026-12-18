#!/bin/sh
# Runs once, when the database volume is first created (MariaDB image: /docker-entrypoint-initdb.d).
# Two users: the owner builds the tables (migrations); the application may only read and write rows (docs/SECURITY.md).
set -eu
: "${MARIADB_DATABASE:?}" "${MARIADB_ROOT_PASSWORD:?}" "${GA_OWNER_PASSWORD:?}" "${GA_APP_PASSWORD:?}"
mariadb -uroot -p"${MARIADB_ROOT_PASSWORD}" <<SQL
CREATE USER 'ga_owner'@'%' IDENTIFIED BY '${GA_OWNER_PASSWORD}';
CREATE USER 'ga_app'@'%'   IDENTIFIED BY '${GA_APP_PASSWORD}';
GRANT ALL PRIVILEGES ON \`${MARIADB_DATABASE}\`.* TO 'ga_owner'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON \`${MARIADB_DATABASE}\`.* TO 'ga_app'@'%';
FLUSH PRIVILEGES;
SQL
