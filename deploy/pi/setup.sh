#!/usr/bin/env bash
# One-time provisioning of the Raspberry Pi for Food Table. Safe to re-run.
#
# Run on the Pi (64-bit Raspberry Pi OS) as the normal login user, from anywhere:
#   bash setup.sh
# Optional env:
#   APP_DIR   where the repo lives (default ~/food-table)
set -euo pipefail

APP_DIR="${APP_DIR:-$HOME/food-table}"
REPO_URL="${REPO_URL:-https://github.com/beeckusu/food-table.git}"
PG_VERSION=16          # must be >= Neon's server version (16) so pg_dump/pg_restore work
DB_NAME=foodtable
DB_USER=foodtable

log() { printf '\n==> %s\n' "$*"; }

[ "$(uname -m)" = "aarch64" ] || { echo "Expected 64-bit OS (aarch64), got $(uname -m)"; exit 1; }

log "System packages"
sudo apt-get update -q
sudo apt-get install -y -q git python3-venv python3-dev curl ca-certificates gnupg openssl

log "PostgreSQL $PG_VERSION (PGDG repo; Debian's default is older)"
if [ ! -f /etc/apt/sources.list.d/pgdg.list ]; then
  . /etc/os-release
  sudo install -d /usr/share/postgresql-common/pgdg
  sudo curl -fsSo /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    https://www.postgresql.org/media/keys/ACCC4CF8.asc
  echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" \
    | sudo tee /etc/apt/sources.list.d/pgdg.list >/dev/null
  sudo apt-get update -q
fi
sudo apt-get install -y -q "postgresql-$PG_VERSION"
# Default listen_addresses is 'localhost' — leave it that way. Remote access goes via SSH tunnel.

if ! sudo -u postgres psql -tAc "select 1 from pg_roles where rolname='$DB_USER'" | grep -q 1; then
  DB_PASSWORD="$(openssl rand -hex 24)"
  sudo -u postgres psql -q -c "create role $DB_USER login password '$DB_PASSWORD'"
  NEW_DATABASE_URL="postgres://$DB_USER:$DB_PASSWORD@localhost:5432/$DB_NAME"
fi
if ! sudo -u postgres psql -tAc "select 1 from pg_database where datname='$DB_NAME'" | grep -q 1; then
  sudo -u postgres createdb -O "$DB_USER" "$DB_NAME"
fi
# Migrations 0040/0041 create these too; pre-creating as superuser avoids permission surprises.
sudo -u postgres psql -q -d "$DB_NAME" -c 'create extension if not exists unaccent; create extension if not exists pg_trgm;'

log "Photos directory + nginx"
sudo install -d -o "$USER" -g "$USER" -m 755 /var/lib/food-table /var/lib/food-table/media
sudo apt-get install -y -q nginx

log "Tailscale"
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh

log "Repo at $APP_DIR"
if [ ! -d "$APP_DIR/.git" ]; then
  git clone "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -r requirements.txt

if [ ! -f .env ]; then
  cp deploy/pi/env.example .env
  chmod 600 .env
  log ".env created from deploy/pi/env.example — fill it in, then re-run this script."
  [ -n "${NEW_DATABASE_URL:-}" ] && echo "Use this DATABASE_URL (shown once): $NEW_DATABASE_URL"
  exit 0
fi
[ -n "${NEW_DATABASE_URL:-}" ] && { echo; echo "New DB role created. Put this in .env: DATABASE_URL=$NEW_DATABASE_URL"; }

log "Static files + migrations"
venv/bin/python manage.py collectstatic --noinput
venv/bin/python manage.py migrate --noinput

log "pm2 processes"
command -v pm2 >/dev/null || { echo "pm2 not found (it runs royal-raid; install with: sudo npm i -g pm2)"; exit 1; }
pm2 startOrReload deploy/pi/ecosystem.config.js
pm2 save

log "nginx site"
sudo install -m 644 deploy/pi/nginx.conf /etc/nginx/sites-available/food-table
sudo ln -sf ../sites-available/food-table /etc/nginx/sites-enabled/food-table
sudo rm -f /etc/nginx/sites-enabled/default   # would listen on port 80 for the whole LAN
sudo nginx -t
sudo systemctl reload-or-restart nginx

log "Deploy on push"
[ -d "$HOME/food-table.git" ] || git init -q --bare -b main "$HOME/food-table.git"
ln -sf "$APP_DIR/deploy/pi/post-receive" "$HOME/food-table.git/hooks/post-receive"

log "Done. Check: pm2 status; curl -sI http://127.0.0.1:8080/"
echo "Public access: sudo tailscale up --hostname=food-table && sudo tailscale funnel --bg 8080"
