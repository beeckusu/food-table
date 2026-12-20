#!/usr/bin/env bash
# Deploy the latest origin/main on the Pi. Run from your PC with:
#   ssh -i ~/.ssh/id_ed25519_raspberrypi beeckusu@raspberrypi.local "bash ~/food-table/deploy/pi/deploy.sh"
set -euo pipefail
cd "$(dirname "$0")/../.."

git fetch origin
git pull --ff-only origin main
venv/bin/pip install -q -r requirements.txt
venv/bin/python manage.py collectstatic --noinput

# Snapshot before migrating so a bad migration is recoverable.
mkdir -p -m 700 ~/food-table-predeploy
(umask 077; pg_dump -Fc --no-owner --no-acl -d "$(grep ^DATABASE_URL= .env | cut -d= -f2-)" \
  -f ~/food-table-predeploy/"$(date -u +%Y%m%d_%H%M%S)".dump)
ls -1t ~/food-table-predeploy/*.dump | tail -n +11 | xargs -r rm --
venv/bin/python manage.py migrate --noinput

pm2 startOrReload deploy/pi/ecosystem.config.js
pm2 save
pm2 status
